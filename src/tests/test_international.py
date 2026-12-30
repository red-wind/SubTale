import sys, json, unittest, hashlib, io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import modelhub as m, engine, story

def cue(n,line):
    return (str(n),f'00:00:0{n},000 --> 00:00:0{n},950',line)

class International(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.hw=m.hardware("RTX 4070, 8.9, 12282")

    def test_target_not_transcription(self):
        for f in ['Film.mp4','Film.zh-CN.srt','Film.cht.srt','Film.srt','Film.中文.srt','Film.ja.srt']:
            self.assertEqual(engine.output_path(Path(f),'to-en').name,'Film.en.srt')
        self.assertEqual(engine.output_path(Path('Film.mkv'),'en','zh').name,'Film.zh.srt')
        self.assertEqual(engine.output_path(Path('Film.mkv'),'zh').name,'Film.srt')

    def test_english_prompt_and_retry(self):
        calls=[]
        def response(request,timeout):
            calls.append(json.loads(request.data))
            content='Wait for me.' if len(calls)==2 else '[{"id":1,"translation":"Wait for me."}]'
            return io.BytesIO(json.dumps({'choices':[{'message':{'content':content}}]}).encode())
        with patch.object(engine,'urlopen',side_effect=response):
            for retry in (False,True):
                self.assertEqual(engine.translate_batch('http://test',['等等我！'],{},retry=retry,target='en'),['Wait for me.'])
        for request in calls:
            self.assertIn('English',request['messages'][0]['content'])
            self.assertNotIn('简体中文',request['messages'][0]['content'])

    def test_english_review_is_source_aware(self):
        src=[cue(1,'李明，快回来！'),cue(2,'告诉队长，车站见。'),cue(3,'走吧。')]
        out=[cue(1,'Li Ming, come back!'),cue(2,'告诉队长，车站见。'),cue(3,'Go.')]
        fixed,review=story.repair(out,src,lambda i,issue:"Tell the captain I'll see him at the station.",target='en')
        self.assertEqual(review.fixed,[2])
        self.assertEqual(fixed[0],out[0])
        self.assertEqual([x[:2] for x in fixed],[x[:2] for x in src])
        self.assertEqual(review.warnings,['第 2 条读速偏快'])
        with self.assertRaises(ValueError):
            engine.save(self.root/'Invalid.srt',out,False,check_translation=True,target='en')
        for bad in ["Translator's note: hello",'Here is the translation: Hello','[{"id":1}]','<think>']:
            with self.assertRaises(ValueError):engine.validate_dialogue(bad)

    def test_english_companion(self):
        en=self.root/'Film.en.srt'
        zh=self.root/'Film.zh-CN.srt'
        zh.touch();en.touch()
        self.assertEqual(m.companion(en,'auto','en'),zh)
        (self.root/'Film.ja.srt').touch()
        self.assertIsNone(m.companion(en,'auto','en'))
        self.assertEqual(m.companion(en,'zh','en'),zh)

    def test_short_name_cannot_borrow_a_later_sentence(self):
        src=[cue(1,'小明,'),cue(2,'你怎麼還在這裡,'),cue(3,'最後一班火車馬上開了。'),cue(4,'我得找護照。'),cue(5,'你先上車,我在下一站等你。')]
        out=[cue(1,"Xiao Ming, get in the car first, I'll wait for you at the next stop."),cue(2,"Why are you still here?"),
             cue(3,"The last train is leaving."),cue(4,"I need my passport."),cue(5,"You get in the car first, I'll wait for you at the next stop.")]
        calls=[]
        self.assertTrue(story.borrowed(0,out[0][2],src,out,'en'))
        self.assertFalse(story.borrowed(4,out[4][2],src,out,'en'))
        self.assertFalse(story.borrowed(0,out[0][2],[src[0]]*5,out,'en'))
        def retry(i,issue):
            calls.append(i)
            return 'Xiao Ming,'
        result,report=story.repair(out,src,retry,target='en')
        self.assertEqual(calls,[0])
        self.assertEqual(report.fixed,[1])
        self.assertEqual(result[0],cue(1,'Xiao Ming,'))
        self.assertEqual(result[1:],out[1:])
        self.assertFalse(story.problem(0,'What are you doing?',[cue(1,'干嘛？')],[],{},'en'))
        self.assertFalse(story.problem(0,'I’m so sorry.',[cue(1,'抱歉。')],[],{},'en'))

    def test_suspected_overflow_retries_without_other_dialogue(self):
        src=[cue(1,'队长！'),cue(2,'马上出发。')]
        out=[cue(1,'Captain, everyone get your gear and leave for the station right away!'),cue(2,'Leave now.')]
        def response(request,timeout):
            prompt=json.loads(request.data)['messages'][0]['content']
            self.assertIn("队长",prompt)
            self.assertNotIn("马上出发",prompt)
            return io.BytesIO(json.dumps({'choices':[{'message':{'content':'Captain!'}}]}).encode())
        from unittest.mock import Mock
        with patch.object(engine,'urlopen',side_effect=response):
            fixed,report=engine.repair_rows(out,src,lambda:'http://test',Mock(),{},'en')
        self.assertEqual(fixed[0],cue(1,'Captain!'))
        self.assertEqual(report.fixed,[1])

    def test_small_model_uses_compact_english_scene_request(self):
        from unittest.mock import Mock
        rows=[cue(1,'我们下站见。'),cue(2,'记得带上护照。')]
        with patch.object(engine,'analysis_request',return_value={'scene':'Station'}) as request:
            engine.analyze_subtitles('http://test',rows,Mock(),'en','hy18')
            self.assertEqual(request.call_args.args[2],[x[2] for x in rows])
            engine.analyze_subtitles('http://test',rows,Mock(),'en','qw4')
            self.assertEqual(request.call_args.args[2]['cues'][0]['id'],'1')

    def test_short_source_zh_retry(self):
        src=[cue(1,'Alex!'),cue(2,'Meet me at the station.')]
        out=[cue(1,'亚历克斯！你马上去火车站等我，快点出发！'),cue(2,'在车站等我。')]
        fixed,report=story.repair(out,src,lambda i,issue:'亚历克斯！')
        self.assertEqual(report.fixed,[1])
        self.assertEqual(fixed[1],out[1])

    def test_memory_is_target_specific(self):
        self.assertEqual(story.confirmed_terms(['李明，你好。'],['Li Ming, hello.'],{},'en'),{'李明':'Li Ming'})
        self.assertFalse(story.confirmed_terms(['等下，别走。'],['Hold On, wait.'],{},'en'))
        mem=story.Memory(self.root)
        src=['李明，等等！']
        a=story.episode(self.root/'Show S01E01.zh.srt','en')
        b=story.episode(self.root/'Show S01E02.mp4','en')
        mem.commit(a,src,['Li Ming, wait!'],{'terms':'李明=Li Ming\n李飞=Li Fei','scene':'Li Ming leaves.'})
        self.assertEqual(mem.guide(b,src)['terms'],{'李明':'Li Ming'})
        self.assertFalse(mem.guide(story.episode(self.root/'Show S01E02.mp4','zh'),src))

    def test_external_renamed_gguf_and_speech_no_writes(self):
        other=self.root/'third party'/'cache'
        other.mkdir(parents=True)
        model=other/'renamed.gguf';model.write_bytes(b'GGUF-demo')
        def record(name,data):
            return dict(name=name,size=len(data),sha256=hashlib.sha256(data).hexdigest())
        gg=dict(m.catalog()['hy7'],files=[record('orig.gguf',model.read_bytes())])
        speech=dict(m.catalog()['base'],files=[record('model.bin',b'B'),record('config.json',b'{}')])
        (other/'model.bin').write_bytes(b'B')
        with patch.object(m,'catalog',return_value={'hy7':gg,'base':speech}):
            self.assertEqual(m.discover(other),{'hy7':str(model)})
            (other/'config.json').write_bytes(b'{}')
            prefs={'external':m.discover(other),'speech':'base','translation':'hy7'}
            self.assertEqual(m.speech_model(self.root,self.hw,prefs),(other,'base'))
            for k in ['base','hy7']:m.ensure(self.root,k,prefs,online=False)
            m.activate(self.root,self.root/'data',prefs,self.hw)
            self.assertEqual(m.location(self.root,gg,gg['files'][0],prefs),model)
            saved=m.settings(self.root/'data')
            self.assertTrue(m.ready(self.root,gg,saved))
            before=model.stat().st_mtime_ns
            model.write_bytes(b'GGUF-baad')
            import os
            os.utime(model,ns=(before,before+2000000000))
            self.assertFalse(m.ready(self.root,gg,saved))
            self.assertEqual(m.discover(other),{'base':str(other)})
            with self.assertRaises(ValueError),patch.object(m,'fetch',side_effect=AssertionError):
                m.ensure(self.root,'hy7',prefs)
            self.assertEqual(model.read_bytes(),b'GGUF-baad')
            self.assertEqual(len(list(other.iterdir())),3)
            model.unlink()
            self.assertFalse(m.ready(self.root,gg,saved))
            with self.assertRaisesRegex(ValueError,'重新关联'):m.route(self.hw,saved,'zh',{'hy18'})
            with self.assertRaises(ValueError):m.ensure(self.root,'hy7',saved)
            self.assertFalse(model.exists())

    def test_external_install_never_rehashes_unchanged_weights_during_one_import(self):
        model=self.root/'a.gguf'
        model.write_bytes(b'GGUF-demo')
        item=dict(m.catalog()['hy7'],files=[dict(name='a.gguf',size=9,sha256=hashlib.sha256(model.read_bytes()).hexdigest())])
        with patch.object(m,'catalog',return_value={'hy7':item}),patch.object(hashlib,'file_digest',wraps=hashlib.file_digest) as digest:
            linked={'external':m.discover(model)}
            self.assertIn('hy7',linked['external'])
            m.ensure(self.root,'hy7',linked)
            self.assertEqual(digest.call_count,1)

    def test_english_status_and_collision_handling(self):
        import subprocess,os
        env=dict(os.environ,SUBTALE_UI='en',SUBTALE_DATA=str(self.root/'private'))
        def call(*args):
            r=subprocess.run([sys.executable,'-B','-X','utf8',*args],env=env,capture_output=True,encoding='utf8',timeout=15)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            return [json.loads(l) for l in r.stdout.splitlines()]
        state=call(m.APP/'modelhub.py','status')[0]
        self.assertIn('Automatic',state['sources'][0]['name'])
        self.assertIn('Japanese',[x['name'] for x in state['languages']])
        src=self.root/'A.zh.srt';dest=self.root/'A.en.srt'
        src.write_text('original')
        dest.write_text('keep')
        events=call(m.APP/'engine.py','--mode','to-en',src)
        self.assertEqual(events[-1]['skip'],1)
        self.assertIn('Skipped 1',events[-1]['summary'])
        self.assertEqual(dest.read_text(),'keep')
        self.assertEqual(src.read_text(),'original')

    def test_source_order_follows_ui_and_explicit_choice(self):
        item=m.catalog()['hy18']
        def urls(**p):return m.urls(item,item['files'][0],p,m.sources())
        self.assertTrue(urls(ui='en')[0].startswith('https://huggingface.co/'))
        self.assertTrue(urls(ui='zh')[0].startswith('https://modelscope.cn/'))
        self.assertNotIn('huggingface.co',' '.join(urls(ui='en',source='cn')))
        self.assertNotIn('modelscope.cn',' '.join(urls(ui='zh',source='global')))

    def test_check_only_unambiguous_readability_issues(self):
        issues=story.timing_issues([cue(1,'这是非常长的一句话根本来不及看完。'),cue(2,'OK')],target='zh')
        self.assertTrue(any('读速' in s for s in issues))
        self.assertFalse(any('2 条' in s for s in issues))

if __name__=='__main__':unittest.main()
