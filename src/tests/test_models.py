"""Model selection, downloader and fault-tolerant activation contracts."""
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import hashlib,sys,json,importlib.util
APP=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(APP))
DATA=b'GGUF'+b'0123456789'*800

@contextmanager
def test_site():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path.startswith('/bad/'):
                self.send_response(200);self.end_headers();self.wfile.write(b'!'*len(DATA));return
            if self.path.startswith('/unavailable/'):
                self.send_error(503);return
            offset=int(self.headers.get('Range','bytes=0-')[6:-1])
            if self.path.startswith('/resume/') and offset!=91:
                self.send_error(400);return
            self.send_response(206 if offset else 200)
            if offset:self.send_header('Content-Range',f'bytes {offset}-{len(DATA)-1}/{len(DATA)}')
            self.send_header('Content-Length',str(len(DATA)-offset))
            self.end_headers()
            self.wfile.write(DATA[offset:])
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as s:
        t=Thread(target=s.serve_forever,daemon=True);t.start()
        try:yield 'http://127.0.0.1:'+str(s.server_port)
        finally:s.shutdown();t.join()

class Models(TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('modelhub'),'模型管理功能尚未提供')
        import modelhub
        self.m=modelhub
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.rec={'name':'a.gguf','size':len(DATA),'sha256':hashlib.sha256(DATA).hexdigest()}

    @contextmanager
    def local_models(self):
        m=self.m
        data=self.root/'data'
        cfg=m.settings(data)
        speech=dict(self.rec,name='model.bin')
        models={'base':dict(m.catalog()['base'],files=[speech]),
                'hy18':dict(m.catalog()['hy18'],files=[self.rec])}
        folder=self.root/'models/whisper/base'
        folder.mkdir(parents=True)
        (folder/'model.bin').write_bytes(DATA)
        external=self.root/'shared.gguf'
        external.write_bytes(DATA)
        cfg.update(external={'hy18':str(external)},speech='base',translation='hy18')
        events=[]
        with patch.dict(m.catalog(),models),patch.object(m,'ROOT',self.root),patch.object(m,'DATA',data), \
             patch.object(m,'hardware',return_value=m.hardware('')),patch.object(m,'emit',side_effect=lambda **e:events.append(e)):
            yield cfg,events

    def test_save_reuses_local_and_linked_model_checks_across_workers(self):
        m=self.m
        import portable
        with self.local_models() as (cfg,events),patch.object(portable,'ASSETS',[]):
            m.apply(cfg,False,['zh'])
            m._linked_digest.cache_clear()
            events.clear()
            cfg=m.settings(self.root/'data')
            cfg['language']='en'
            with patch.object(hashlib,'file_digest',wraps=hashlib.file_digest) as read,patch.object(m,'urlopen',side_effect=AssertionError):
                m.apply(cfg,False,['ja'])
                self.assertEqual(read.call_count,0,'unchanged weights were read again')
            self.assertEqual(m.settings(self.root/'data')['language'],'en')
            self.assertFalse(any('message' in e for e in events))
            self.assertEqual(portable.inspect(self.root,cfg,m.hardware(),True,True,['ja'])['keys'],[])

    def test_local_save_checks_changed_weights_without_download_or_overwrite(self):
        m=self.m
        with self.local_models() as (cfg,events):
            m.apply(cfg,False,['zh'])
            path=self.root/'models/whisper/base/model.bin'
            path.unlink()
            path.write_bytes(b'!'*len(DATA))
            cfg['language']='en'
            with patch.object(m,'fetch',side_effect=AssertionError):
                with self.assertRaises(ValueError):m.apply(cfg,False,['zh'],local_only=True)
                path.unlink()
                with self.assertRaises(ValueError):m.apply(cfg,False,['zh'],local_only=True)
            self.assertEqual(m.settings(self.root/'data')['language'],'auto')
            self.assertFalse(any(e.get('downloading') for e in events))

    def test_reopening_a_nested_library_does_not_reread_verified_models(self):
        m=self.m
        with self.local_models() as (cfg,events):
            folder=self.root/'models/imported'
            folder.mkdir()
            path=folder/'renamed.gguf'
            Path(cfg['external'].pop('hy18')).rename(path)
            m.apply(cfg,False,['zh'],local_only=True)
            m._linked_digest.cache_clear()
            m._loose_models.cache_clear()
            with patch.object(hashlib,'file_digest',wraps=hashlib.file_digest) as read:
                m.status(cfg)
                m.apply(cfg,False,['zh'],local_only=True)
                self.assertEqual(read.call_count,0)
            path.write_bytes(b'?'*len(DATA))
            with self.assertRaises(ValueError):m.apply(cfg,False,['zh'],local_only=True)

    def test_only_download_skips_the_model_that_is_already_verified(self):
        m=self.m
        with self.local_models() as (cfg,events),test_site() as base:
            m.apply(cfg,False,['zh'])
            m._linked_digest.cache_clear()
            path=self.root/'models/whisper/base/model.bin'
            path.unlink()
            events.clear()
            with patch.object(m,'urls',return_value=[base+'/good/model.bin']):
                m.apply(cfg,True,['zh'])
            self.assertEqual(path.read_bytes(),DATA)
            self.assertFalse(any('Hy-MT2' in e.get('message','') for e in events))

    def test_manual_verification_reads_files_without_downloading_or_applying(self):
        m=self.m
        with self.local_models() as (cfg,events):
            m.apply(cfg,False,['zh'])
            m._linked_digest.cache_clear()
            events.clear()
            cfg['language']='en'
            with patch.object(hashlib,'file_digest',wraps=hashlib.file_digest) as read,patch.object(m,'fetch',side_effect=AssertionError):
                m.apply(cfg,True,['zh'],local_only=True)
                self.assertEqual(read.call_count,2)
            self.assertTrue(any('message' in e for e in events))
            self.assertFalse(any(e.get('downloading') for e in events))
            self.assertEqual(m.settings(self.root/'data')['language'],'auto')

    def test_only_real_transfer_reports_download_progress(self):
        m=self.m
        with self.local_models() as (cfg,events),test_site() as base:
            path=self.root/'models/whisper/base/model.bin'
            path.unlink()
            with patch.object(m,'urls',return_value=[base+'/good/model.bin']):
                m.apply(cfg,False,['zh'])
            self.assertEqual(path.read_bytes(),DATA)
            downloads=[e for e in events if e.get('downloading')]
            self.assertTrue(downloads)
            self.assertTrue(all('127.0.0.1' in e['message'] for e in downloads))
            self.assertEqual(downloads[-1]['done'],len(DATA))

    def test_gpu_profiles(self):
        for mb,cc,want in [(3072,6.1,('base','hy18',False)),(6144,6.1,('small','qw4',False)),(6144,8.6,('small','qw4',True)),(12282,8.9,('large-v2','hy7',True)),(0,0,('base','hy18',False))]:
            p=self.m.hardware(f'example, {cc}, {mb}')
            self.assertEqual((p['speech'],p['translation'],p['cuda']),want)

    def test_each_file_uses_own_language_or_explicit_override(self):
        m=self.m
        for name,words,forced,audio,want in [
          ('film.srt','昨日は楽しかったですね。','auto',None,'ja'),
          ('film.srt','안녕하세요 반갑습니다','auto',None,'ko'),
          ('film.ja.srt','OK!','auto',None,'ja'),
          ('film.srt','How are you today?','auto',None,'en'),
          ('film.zh.srt','OK!','ko',None,'ko'),
          ('film.mkv','OK!','auto','es','es'),
          ('film.srt','...','auto',None,'und'),
          ('film.srt','她今天很开心。','auto',None,'zh')]:
            self.assertEqual(m.detect_language(Path(name),[('1','',words)],forced,audio),want)

    def test_route_is_constrained_to_installed_and_manual_setting_wins(self):
        m=self.m;p=m.hardware('RTX 4070, 8.9, 12282')
        all={'hy18','qw4','hy7'}
        self.assertEqual(m.route(p,{},'en',all),'hy7')
        self.assertEqual(m.route(p,{},'ja',all),'hy7')
        self.assertEqual(m.route(p,{},'ko',{'hy7'}),'hy7')
        self.assertEqual(m.route(p,{'languages':{'en':'hy18'}},'en',all),'hy18')
        self.assertEqual(m.route(p,{'translation':'hy7','languages':{'ja':'hy18'}},'ja',all),'hy7')
        self.assertEqual(m.route(m.hardware('GTX 1060, 6.1, 3072'),{},'ja',all),'hy18')
        with self.assertRaises(ValueError):m.route(p,{'translation':'hy7'},'en',{'qw4'})

    def test_download_fallback_bad_checksum_then_good_and_valid_offline(self):
        dest=self.root/'a.gguf'
        with test_site() as base:
            self.m.fetch(self.rec,dest,[base+'/unavailable/a',base+'/bad/a',base+'/good/a'])
        self.assertEqual(dest.read_bytes(),DATA)
        self.m.fetch(self.rec,dest,[])
        self.assertFalse(dest.with_name('a.gguf.part').exists())

    def test_resume_from_exact_partial(self):
        dest=self.root/'a.gguf'
        (self.root/'a.gguf.part').write_bytes(DATA[:91])
        with test_site() as base:self.m.fetch(self.rec,dest,[base+'/resume/a'])
        self.assertEqual(dest.read_bytes(),DATA)

    def test_incorrect_digest_never_published(self):
        dest=self.root/'a.gguf'
        with test_site() as base,self.assertRaises(ValueError):
            self.m.fetch(self.rec,dest,[base+'/bad/a'])
        self.assertFalse(dest.exists())

    def test_servers_from_editable_config(self):
        m=self.m;cat=m.catalog()
        self.assertGreaterEqual(len(cat),6)
        record=cat['hy18']
        urls=m.urls(record,record['files'][0],{'source':'auto'},m.sources())
        self.assertTrue(any('modelscope.cn' in t for t in urls))
        self.assertTrue(any('huggingface.co' in t for t in urls))
        custom=m.urls(record,record['files'][0],{'source':'custom','custom':'https://test.example/mirror'},m.sources())
        self.assertEqual(custom,['https://test.example/mirror/tencent/Hy-MT2-1.8B-GGUF/resolve/'+record['revision']+'/Hy-MT2-1.8B-Q4_K_M.gguf'])
        with self.assertRaises(ValueError): m.urls(record,record['files'][0],{'source':'custom','custom':'file:///bad'},m.sources())

    def test_model_filenames_do_not_collide_and_legacy_is_reused(self):
        m=self.m; cat=m.catalog()
        path=lambda k:m.location(self.root,cat[k],cat[k]['files'][0])
        self.assertNotEqual(path('base'),path('small'))
        self.assertEqual(path('large-v2').parent,self.root/'models/whisper/large-v2')
        (self.root/'whisper').mkdir()
        (self.root/'whisper/model.bin').touch()
        (self.root/'translate').mkdir()
        (self.root/'translate/HY-MT2-7B-Abliterated-Q4_K_M.gguf').touch()
        self.assertEqual(path('large-v2').parent,self.root/'whisper')
        self.assertEqual(path('hy7'),self.root/'translate/HY-MT2-7B-Abliterated-Q4_K_M.gguf')
        for key in cat:
            self.assertTrue(path(key).is_relative_to(self.root))
            for f in cat[key]['files']:
                self.assertRegex(f['sha256'],r'^[0-9a-f]{64}$')

    def test_activation_requires_complete_model_and_preserves_previous(self):
        m=self.m
        data=self.root/'data';data.mkdir()
        before={'translation':'hy7','speech':'large-v2'}
        (data/'models.json').write_text(json.dumps(before))
        with self.assertRaises(ValueError):m.activate(self.root,data,{'translation':'hy18','speech':'base'})
        self.assertEqual(json.loads((data/'models.json').read_text()),before)

    def test_installer_plan_respects_low_memory_and_per_language_pins(self):
        p=self.m.hardware('1060, 6.1, 3072')
        self.assertEqual(self.m.plan({},p),['base','hy18'])
        self.assertEqual(self.m.plan({'speech':'small','languages':{'ja':'qw4','ko':'qw4','en':'hy18'}},p),['small','hy18','qw4'])
        with self.assertRaises(ValueError):self.m.plan({'translation':'../../hack'},p)
        self.assertEqual(self.m.plan({'translation':'qw4','languages':{'ja':'hy7'}},p),['base','qw4'])

    def test_real_cli_status_has_all_sizes_and_editable_sources(self):
        import subprocess
        r=subprocess.run([sys.executable,'-B','-X','utf8',APP/'modelhub.py','status'],capture_output=True,encoding='utf8')
        self.assertEqual(r.returncode,0,r.stdout)
        state=json.loads(r.stdout)
        downloadable={k for k,m in self.m.catalog().items() if not m.get('external_only')}
        self.assertEqual({r['id'] for r in state['models'] if not r['external']},downloadable)
        self.assertIn('index9',downloadable)
        self.assertTrue(all(m['hint'] for m in state['models'] if not m['external']))
        self.assertEqual(state['schemes']['quality']['preferred']['en>zh'],'index9')
        self.assertTrue(all(row['size']>100000000 for row in state['models']))
        self.assertTrue({'auto','global','cn','custom'} <= {x['id'] for x in state['sources']})

    def test_matching_companion_finds_japanese_never_guesses_ambiguous(self):
        from modelhub import companion
        s=self.root/'片名.srt'
        first=self.root/'片名.ja.srt';first.touch()
        self.assertEqual(companion(s,'auto'),first)
        (self.root/'片名.en.srt').touch()
        self.assertIsNone(companion(s,'auto'))
        self.assertEqual(companion(s,'ja'),first)
        self.assertIsNone(companion(s,'ko'))

    def test_language_suffixes_round_trip_for_supported_languages(self):
        import engine
        for lang in self.m.LANGUAGES:
            original=engine.output_path(self.root/'Film.mp4','en',lang)
            self.assertEqual(engine.output_path(original,'zh').name,'Film.srt')

    def test_modelscope_only_uses_verified_repository_aliases(self):
        m=self.m
        row=m.catalog()['hy18']
        urls=m.urls(row,row['files'][0],{'source':'cn'},m.sources())
        self.assertIn('Tencent-Hunyuan',urls[0])
        self.assertFalse(any('huggingface.co/' in url for url in urls))
        row=m.catalog()['hy7']
        with self.assertRaises(ValueError):m.urls(row,row['files'][0],{'source':'ms'},m.sources())
        self.assertTrue(m.urls(row,row['files'][0],{'source':'cn'},m.sources())[0].startswith('https://hf-mirror.com/'))

    def test_speech_model_worker_and_device_flags(self):
        import engine
        m=self.m
        old=m.hardware('GTX 1060, 6.1, 6144')
        self.assertEqual(engine.backends(old,{},'qw4'),('vulkan','cpu'))
        self.assertEqual(engine.backends(old,{},'hy7'),('cpu',))
        self.assertEqual(engine.backends(old,{'device':'cpu'},'qw4'),('cpu',))
        low=m.hardware('GTX 1060, 6.1, 3072')
        self.assertEqual(engine.backends(low,{},'hy18'),('vulkan','cpu'))
        self.assertEqual(engine.backends(m.hardware(''),{},'hy18'),('cpu',))

    def test_build_delivers_choice_and_sources(self):
        import zipfile
        with zipfile.ZipFile(APP.parents[1]/'dist/SubTale-win-x64.zip') as z:
            for name in ['app/catalog.json','model-sources.json','app/modelhub.py','app/portable.py','Guide.txt','app/i18n.py']:
                self.assertIn('SubTale/'+name,z.namelist())

    def test_released_srt_schema_rejects_untranslated_non_latin_text(self):
        import story
        for phrase in ['これはどういうことですか。','오늘은 집에 갑니다.','Приятно познакомиться.']:
            source=[('1','00:00:01,000 --> 00:00:03,000',phrase)]
            repaired,report=story.repair(source,source,lambda index,issue:'请核对。')
            self.assertEqual(report.fixed,[1])
            self.assertEqual(repaired[0][2],'请核对。')

if __name__=='__main__':main()
