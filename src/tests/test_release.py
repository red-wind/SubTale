from pathlib import Path
import unittest, sys, os, subprocess, tempfile, hashlib, json, zipfile, importlib.util
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
class Package(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base=Path(t.name)/'安装 测试'
        self.base.mkdir()

    def test_package(self):
        f=ROOT.parent/'dist'/'SubTale-win-x64.zip'
        self.assertTrue(f.exists(),'没有用户安装包')
        with zipfile.ZipFile(f) as z:
            self.assertIsNone(z.testzip())
            for notice in ('LICENSE','THIRD_PARTY.md'):
                self.assertEqual(z.read('SubTale/'+notice),(ROOT.parent/notice).read_bytes())
            for name in ['app/portable.py','SubTale.exe','app/UpdateHost.exe','python/python.exe','python/LICENSE.txt','app/engine.py','app/deploy.py','app/story.py','app/assets.json','app/proof.py','app/breaks.py']:
                self.assertIn('SubTale/'+name,z.namelist())
            for n in z.namelist():
                self.assertTrue(n.startswith('SubTale/'))
                self.assertFalse(n.endswith(('.gguf','.log','.srt','.sqlite3','.pyc','.whl','ffmpeg.exe','llama-server.exe','model.bin')))
                if n.endswith(('.py','.cmd','.json','.txt')):
                    self.assertNotIn(b':\\Users\\',z.read(n))
        expected=f.with_suffix('.zip.sha256').read_text(encoding='ascii').split()
        self.assertEqual(expected,[hashlib.sha256(f.read_bytes()).hexdigest(),f.name])

    def test_upgrader_includes_every_shipped_python_module(self):
        managed=(ROOT/'UpdateCore.cs').read_text(encoding='utf8').split('string[] Managed={',1)[1].split('};',1)[0]
        with zipfile.ZipFile(ROOT.parent/'dist'/'SubTale-win-x64.zip') as z:
            for name in z.namelist():
                if name.startswith('SubTale/app/') and name.endswith('.py'):
                    self.assertIn('"'+name[len('SubTale/'):]+'"',managed)
    def test_new_install_uses_subtale_and_preserves_legacy_shortcuts(self):
        import deploy
        self.assertEqual(deploy.launcher(self.base).name,'SubTale.exe')
        (self.base/'SubKit.exe').touch()
        (self.base/'.subkit').write_text('subkit-user-01',encoding='ascii')
        self.assertEqual(deploy.launcher(self.base).name,'SubKit.exe')
        (self.base/'SubTale.exe').touch()
        self.assertEqual(deploy.launcher(self.base).name,'SubTale.exe')

    def test_setup_offers_existing_install_before_new_location(self):
        import deploy
        local=self.base
        self.assertEqual(deploy.default_folder(local),local/'SubTale')
        legacy=local/'SubKit'
        legacy.mkdir()
        (legacy/'SubKit.exe').touch()
        self.assertEqual(deploy.default_folder(local),local/'SubTale')
        (legacy/'.subkit').write_text('subkit-user-01',encoding='ascii')
        self.assertEqual(deploy.default_folder(local),legacy)
        current=local/'SubTale'
        current.mkdir()
        (current/'.subkit').write_text('subkit-user-01',encoding='ascii')
        (current/'SubTale.exe').touch()
        self.assertEqual(deploy.default_folder(local),current)

    def test_corrupt_file_never_used_offline(self):
        self.assertIsNotNone(importlib.util.find_spec('deploy'))
        import deploy
        file=self.base/'a.zip'
        file.write_bytes(b'junk')
        info={'name':'a.zip','size':4,'sha256':hashlib.sha256(b'good').hexdigest(),'url':'https://example.invalid/test'}
        with self.assertRaises(ValueError): deploy.obtain(info,self.base,False)
        file.write_bytes(b'good')
        self.assertEqual(deploy.obtain(info,self.base,False),file)

    def test_zip_traversal_and_install_into_other_folder_blocked(self):
        self.assertIsNotNone(importlib.util.find_spec('deploy'))
        import deploy
        f=self.base/'unsafe.zip'
        with zipfile.ZipFile(f,'w') as z:z.writestr('../unexpected.txt','bad')
        with self.assertRaises(ValueError): deploy.unpack(f,self.base/'dest')
        self.assertFalse((self.base/'unexpected.txt').exists())
        with self.assertRaises(ValueError):deploy.check_root(self.base)
        self.assertTrue(f.is_file())

    def test_setup_rejects_nested_installer_location_or_overwriting_staging(self):
        import deploy
        with self.assertRaises(ValueError):
            deploy.check_root(ROOT/'python'/'SubTale')
        with self.assertRaises(ValueError):
            deploy.check_root(ROOT/'app'/'SubTale')

    def test_empty_offline_cache(self):
        run=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'app'/'deploy.py'),'--offline','--no-links','--target',str(self.base/'安装目录'),'--cache',str(self.base/'empty')],capture_output=True,encoding='utf8')
        self.assertNotEqual(run.returncode,0)
        self.assertIn('离线',run.stdout)
        self.assertFalse((self.base/'安装目录'/'SubTale.exe').exists())

t='00:00:01,000 --> 00:00:03,000'
class EngineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('engine'),'需要独立处理引擎')
        import engine
        self.engine=engine

    def test_block_bad_structures(self):
        for line in ['看看他那表现。”}, {','看那个。”}]]{}（注：最后一条实际缺失）',chr(96)*3+'json','（修正后）','   ','他来了。\n\n另一条','<think>1</think>']:
            with self.assertRaises(ValueError):self.engine.validate_dialogue(line)

    def run_cmd(self,files,mode='fix'):
        env=dict(os.environ,SUBTALE_DATA=str(self.base/'data'))
        request=self.base/'job.json'
        request.write_text(json.dumps(dict(mode=mode,files=list(map(str,files)),memory=True)),encoding='utf8')
        run=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'app'/'engine.py'),'--job',str(request)],env=env,capture_output=True,encoding='utf8',timeout=12)
        self.assertFalse(run.stderr,run.stderr)
        return run,[json.loads(line) for line in run.stdout.splitlines()]

    def test_offline_repair_safe_and_idempotent(self):
        p=self.base/'电影 & news.srt'
        body=f'1\n{t}\n看看他那表现。”}}, {{\n'
        p.write_text(body,encoding='utf8')
        run,rows=self.run_cmd([p])
        self.assertEqual(run.returncode,0,run.stdout)
        fixed=self.base/'电影 & news.修复.srt'
        self.assertEqual(p.read_text(encoding='utf8'),body)
        self.assertEqual(fixed.read_text(encoding='utf8'),f'1\n{t}\n看看他那表现。\n')
        self.assertTrue(any(x.get('result')=='ok' for x in rows))
        fixed.write_text('keep')
        run,rows=self.run_cmd([p])
        self.assertTrue(any(x.get('result')=='skip' for x in rows))
        self.assertEqual(fixed.read_text(),'keep')

    def test_broken_srt_does_not_abort_later_items(self):
        bad=self.base/'bad.srt'
        bad.write_text('1\ninvalid\ntest')
        other=self.base/'other.srt'
        other.write_text(f'1\n{t}\n你好。\n',encoding='utf8')
        run,rows=self.run_cmd([bad,other])
        self.assertEqual(run.returncode,1)
        self.assertFalse((self.base/'bad.修复.srt').exists())
        self.assertTrue((self.base/'other.修复.srt').exists())
        self.assertEqual([i['result'] for i in rows if i.get('result')],['error','ok'])

    def test_existing_subtitles_not_overwritten(self):
        source=self.base/'Movie.en.srt'
        source.write_text(f'1\n{t}\nGo away!\n')
        out=self.base/'Movie.srt'
        out.write_text('do not touch')
        run,rows=self.run_cmd([source],'zh')
        self.assertEqual(run.returncode,0)
        self.assertEqual(out.read_text(),'do not touch')
        self.assertEqual(source.read_text(),f'1\n{t}\nGo away!\n')

    def test_invalid_timing(self):
        for bad in ['00:70:01,200 --> 00:00:03,200','00:00:03,000 --> 00:00:01,000']:
            with self.assertRaises(ValueError):self.engine.parse_srt('1\n'+bad+'\nGood morning.')

    def test_non_english_language_never_mislabelled(self):
        movie=self.base/'A.2024.mp4'
        self.assertEqual(self.engine.output_path(movie,'en','ja').name,'A.2024.ja.srt')
        self.assertEqual(self.engine.output_path(movie,'en','de').name,'A.2024.de.srt')
        self.assertEqual(self.engine.output_path(movie,'en','en').name,'A.2024.en.srt')
        self.assertEqual(self.engine.output_path(movie,'en','../unsafe').name,'A.2024.und.srt')

    def test_duplicate_english_cue_bad_timing(self):
        with self.assertRaises(ValueError):
            self.engine.parse_srt(f'1\n{t}\nA\n\n1\n{t}\nB')
if __name__=='__main__':unittest.main()
