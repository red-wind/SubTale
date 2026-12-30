import unittest,sys,json,os,io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import story,engine,modelhub as hub,i18n

def cue(t):return ('1','00:00:01,000 --> 00:00:04,000',t)

class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.a=self.root/'North S01E01.en.srt'
        self.b=self.root/'North S01E02.en.srt'
        self.c=self.root/'East S01E02.en.srt'
        self.mem=story.Memory(self.root)
    def test_scopes_retain_legacy_history_and_manual_name_beats_memory(self):
        m=self.mem
        m.commit(story.episode(self.a),['Sam, run!'],['萨姆，快跑。'],{'terms':'Sam=萨姆','scene':'萨姆在逃跑。'})
        auto=m.resolve(self.b,'zh')
        self.assertEqual(auto.key,story.episode(self.b).key)
        self.assertEqual(m.guide(auto,['Sam, stop!'])['terms'],{'Sam':'萨姆'})
        m.pin(auto,'Sam','山姆')
        m=story.Memory(self.root)
        self.assertEqual(m.guide(auto,['Sam, stop!'])['terms'],{'Sam':'山姆'})
        self.assertEqual(m.guide(auto,['Sam, stop!'],False)['terms'],{'Sam':'山姆'})
        self.assertFalse(m.guide(auto,['Samantha, stop!']))
        self.assertFalse(m.guide(m.resolve(self.c,'zh'),['Sam, stop!']))
        self.assertFalse(m.guide(m.resolve(self.b,'ja'),['Sam, stop!']))
        self.assertFalse(m.guide(m.resolve(self.root/'other'/self.b.name,'zh'),['Sam, stop!']))
        m.unpin(auto,'Sam')
        self.assertEqual(m.guide(auto,['Sam, stop!'])['terms'],{'Sam':'萨姆'})
    def test_custom_collection_survives_restart_and_can_be_unlinked(self):
        f=self.root/'A movie.mp4';g=self.root/'More'/'The sequel.mkv'
        m=self.mem
        self.assertNotEqual(m.resolve(f,'zh').key,m.resolve(g,'zh').key)
        m.assign([f,g],'Double feature')
        one,two=m.resolve(f,'zh'),m.resolve(g,'zh')
        self.assertEqual(one.key,two.key)
        self.assertLess(one.index,two.index)
        self.assertEqual(m.ordered([g,self.c,f],'zh'),[f,self.c,g])
        m.pin(one,'Robin','罗宾')
        m=story.Memory(self.root)
        self.assertEqual(m.guide(m.resolve(g,'zh'),['Robin, look!'])['pinned'],{'Robin':'罗宾'})
        self.assertFalse(m.guide(m.resolve(g,'en'),['Robin, look!']))
        m.assign([g],'')
        self.assertNotEqual(m.resolve(g,'zh').key,one.key)
        self.assertFalse(m.guide(m.resolve(g,'zh'),['Robin, look!']))
        m.clear()
        self.assertTrue(m.guide(m.resolve(f,'zh'),['Robin, look!']))
    def test_untrusted_names_and_clear_scope(self):
        m=self.mem;a=m.resolve(self.a,'zh');c=m.resolve(self.c,'zh')
        for bad in ['','\n','Sam\nF','{id}', '-->','x'*100]:
            with self.assertRaises(ValueError):m.pin(a,bad,'亚历克斯')
        m.commit(story.episode(self.a),['Sam, run!'],['萨姆，快跑。'],{'terms':'Sam=萨姆'})
        m.pin(c,'Sam','三木')
        m.clear(a)
        self.assertFalse(m.guide(m.resolve(self.b,'zh'),['Sam']))
        self.assertTrue(m.guide(c,['Sam']))
    def test_output_names_and_locales(self):
        for code in ['ja','ko','zh-Hant','en']:
            for name in ['Film.mp4','Film.zh.srt','Film.de.srt','Film.srt']:
                self.assertEqual(engine.output_path(self.root/name,'to-'+code).name,'Film.'+code+'.srt')
        for code in ['ja','ko','zh-Hant']:
            with patch.dict(os.environ,SUBTALE_UI=code):
                self.assertEqual(i18n.language(),code)
                self.assertNotEqual(i18n.localized('等待中'),'Waiting')
        self.assertEqual(i18n.traditional('电影和字幕'),'電影和字幕')
    def test_new_targets_do_not_fall_back_to_chinese_in_retry(self):
        for code,name,result in [('ja','Japanese','駅で待ってる。'),('ko','Korean','역에서 기다릴게요.')]:
            for retry in (False,True):
                def response(req,timeout):
                    prompt=json.loads(req.data)['messages'][0]['content']
                    self.assertIn(name,prompt)
                    self.assertNotIn('简体中文',prompt)
                    val=result if retry else json.dumps([dict(id=1,translation=result)])
                    return io.BytesIO(json.dumps({'choices':[{'message':{'content':val}}]}).encode())
                with patch.object(engine,'urlopen',side_effect=response):
                    self.assertEqual(engine.translate_batch('http://test',['我在车站等你。'],{},retry=retry,target=code),[result])
            self.assertTrue(story.problem(0,'I will wait for you.',[cue('我在车站等你。')],[],{},code))
            self.assertFalse(story.problem(0,result,[cue('我在车站等你。')],[],{},code))
    def test_manual_glossary_applies_even_if_model_ignores_it(self):
        self.assertEqual(story.problem(0,'萨姆，走吧。',[cue('Sam, go.')],[],{'Sam':'山姆'},'zh')!='',True)
        with patch.object(engine,'translate_batch',return_value=['山姆，走吧。']) as f:
            out,_=engine.repair_rows([cue('萨姆，走吧。')],[cue('Sam, go.')],lambda:'http://test',Mock(),{'terms':{'Sam':'山姆'},'pinned':{'Sam':'山姆'}})
            self.assertIn('山姆',out[0][2])
            self.assertIn('山姆',str(f.call_args))
    def test_localized_controls_and_runtime(self):
        for code,action,done in [('zh-Hant','擷取並翻譯','完成'),('ja','文字起こしと翻訳','完了'),('ko','음성 인식 후 번역','완료')]:
            with patch.dict(os.environ,SUBTALE_UI=code):
                self.assertEqual(i18n.ui('提取并翻译','Transcribe and translate'),action)
                self.assertEqual(i18n.localized('完成'),done)
                self.assertNotIn('Reviewing',i18n.ui('复核第 {0} 条','Reviewing cue {0}').format(12))
        for code in ['ja','ko']:
            self.assertFalse(set(i18n.MESSAGES.values())-i18n.translations(code).keys())
    def test_traditional_prompt_and_does_not_rewrite_source(self):
        for retry in (False,True):
            def response(req,timeout):
                prompt=json.loads(req.data)['messages'][0]['content']
                self.assertIn('繁體中文',prompt)
                self.assertIn('简体中文的电影',prompt)
                val='繁體版' if retry else json.dumps([dict(id=1,translation='繁體版')])
                return io.BytesIO(json.dumps({'choices':[{'message':{'content':val}}]}).encode())
            with patch.object(engine,'urlopen',side_effect=response):
                self.assertEqual(engine.translate_batch('http://test',['简体中文的电影'],{},retry=retry,target='zh-Hant'),['繁體版'])
    def test_pins_preserve_unrelated_context(self):
        m=self.mem
        m.commit(m.resolve(self.a,'zh'),['Sam, run!'],['萨姆，快跑。'],{'terms':'Sam=萨姆','scene':'萨姆在逃跑。'})
        scope=m.resolve(self.b,'zh')
        m.pin(scope,'Lee','李')
        self.assertEqual(m.guide(scope,['Sam, where is Lee?'])['previous_episodes'],['萨姆在逃跑。'])
    def test_device_thresholds(self):
        for value,kind in [(3072,'light'),(6144,'balanced'),(12282,'quality')]:
            hw=hub.hardware('Example, 6.1, '+str(value))
            self.assertEqual(hw['profile'],kind)
        self.assertEqual(hub.hardware('broken')['profile'],'light')
if __name__=='__main__':unittest.main()
