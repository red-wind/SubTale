"""Direction, hardware and manual choices must agree in setup and in the worker."""
from pathlib import Path
from unittest.mock import patch
import json, sys, tempfile, unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import modelhub as hub
import engine
import portable


class Recommendations(unittest.TestCase):
    def setUp(self):
        self.hw=hub.hardware('GPU, 8.9, 12288')
        self.all={'hy18','qw4','hy7','index9'}
        self.cfg={'translation':'auto','language':'auto','profile':'quality','languages':{}}

    def pick(self,src,target='zh',**settings):
        return hub.route(self.hw,dict(self.cfg,**settings),src,self.all,target)

    def test_same_source_can_use_two_models(self):
        self.assertEqual(self.pick('en','zh'),'index9')
        self.assertEqual(self.pick('en','zh-Hant'),'index9')
        self.assertEqual(self.pick('en','ja'),'hy7')
        self.assertEqual(self.pick('ja','zh'),'hy7')
        self.assertEqual(self.pick('ko','zh'),'index9')
        self.assertEqual(self.pick('zh','en'),'hy7')
        self.assertEqual(self.pick('zh','ja'),'index9')
        self.assertEqual(self.pick('und'),'hy7')

    def test_device_and_explicit_tiers(self):
        self.assertEqual(self.pick('en',profile='light'),'hy18')
        self.assertEqual(self.pick('en',profile='balanced'),'qw4')
        self.assertEqual(self.pick('en',profile='auto',device='cpu'),'hy18')
        self.assertEqual(hub.route(hub.hardware('GPU, 8.9, 8192'),{},'en',self.all,'zh'),'hy7')
        self.assertEqual(hub.route(self.hw,self.cfg,'en',{'hy7'},'zh'),'hy7')
        self.assertEqual(hub.route(self.hw,{},'en',{'qw4'},'zh'),'qw4')

    def test_manual_pair_then_source_and_fixed(self):
        rules={'en':'hy18','en>zh':'qw4'}
        self.assertEqual(self.pick('en',languages=rules),'qw4')
        self.assertEqual(self.pick('en','ko',languages=rules),'hy18')
        self.assertEqual(self.pick('en',languages=rules,translation='hy7'),'hy7')
        with self.assertRaises(ValueError):hub.route(self.hw,{'languages':rules},'en',{'hy7'},'zh')

    def test_plan_handles_multiple_tracks_and_shared_weights(self):
        known=dict(self.cfg,language='en')
        self.assertEqual(hub.plan(known,self.hw,['zh','zh-Hant'],self.all),['large-v2','index9'])
        self.assertEqual(hub.plan(known,self.hw,['zh','ja'],self.all),['large-v2','index9','hy7'])
        self.assertEqual(hub.plan(known,self.hw,['zh'],{'hy7'}),['large-v2','hy7'])
        cfg=dict(known,languages={'en>zh':'qw4','ko':'hy18'})
        self.assertEqual(hub.plan(cfg,self.hw,['zh'],self.all),['large-v2','qw4'])
        self.assertEqual(hub.plan(dict(cfg,profile='light'),self.hw,['zh'],self.all),['base','qw4'])

    def test_preparation_matches_automatic_direction(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(hub,'ready',return_value=True),patch.object(portable,'pending',return_value=[]):
            preview=portable.inspect(Path(tmp),self.cfg,self.hw,False,True,['zh'])
            self.assertEqual(set(preview['keys']),{'index9','hy7'})
            fixed=portable.inspect(Path(tmp),dict(self.cfg,language='en'),self.hw,False,True,['zh'])
            self.assertEqual(fixed['keys'],['index9'])

    def test_policy_can_be_edited_and_rejects_invalid_ids(self):
        data=json.loads((hub.APP/'recommendations.json').read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'recommendations.json'
            data['profiles']['quality']['directions']['en>zh']=['qw4','hy7']
            path.write_text(json.dumps(data),encoding='utf-8')
            with patch.object(hub,'policy',return_value=hub.read_policy(path)):
                self.assertEqual(self.pick('en'),'qw4')
            data['profiles']['quality']['directions']['en>zh']=['small']
            path.write_text(json.dumps(data),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'en>zh'):hub.read_policy(path)

    def test_index_sources_and_auto_use(self):
        rec=hub.catalog()['index9']
        self.assertFalse(rec.get('external_only'))
        addresses=hub.urls(rec,rec['files'][0],{'source':'auto'},hub.sources())
        self.assertTrue(any(url.startswith('https://modelscope.cn/') for url in addresses))
        self.assertTrue(any(url.startswith('https://huggingface.co/') for url in addresses))
        self.assertEqual(hub.route(self.hw,{},'zh',{'index9'},'en'),'index9')
        cfg=hub.import_choices(dict(self.cfg),{'index9':str(Path('test.gguf').resolve())},self.hw)
        self.assertEqual(cfg['translation'],'auto')
        self.assertEqual(hub.route(self.hw,cfg,'ja',self.all,'zh'),'hy7')

    def test_linking_a_folder_keeps_language_choices(self):
        for files in (['hy7','index9'],['hy7']):
            cfg=dict(self.cfg,languages={'en>zh':'qw4'})
            hub.import_choices(cfg,{k:str(Path(k+'.gguf').resolve()) for k in files},self.hw)
            self.assertEqual(cfg['translation'],'auto')
            self.assertEqual(hub.route(self.hw,cfg,'en',self.all,'zh'),'qw4')
        cfg=hub.import_choices(dict(self.cfg),{'hy7':'a','index9':'b'},self.hw)
        self.assertEqual(hub.route(self.hw,cfg,'en',self.all,'zh'),'index9')
        self.assertEqual(hub.route(self.hw,cfg,'ja',self.all,'zh'),'hy7')

    def test_bad_override_is_reported_when_used_not_on_import(self):
        import subprocess,os
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'recommendations.json').write_text('{')
            result=subprocess.run([sys.executable,'-B','-c','import portable'],cwd=hub.APP,
                                  env=dict(os.environ,SUBTALE_DATA=tmp),capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_pair_round_trip_and_same_language_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp)/'data'
            cfg=dict(self.cfg,languages={'en':'hy7','en>zh':'qw4'})
            hub.save_preferences(Path(tmp),data,cfg)
            saved=hub.settings(data)
            self.assertEqual(saved['profile'],'quality')
            self.assertEqual(hub.route(self.hw,saved,'en',self.all,'zh'),'qw4')
            self.assertEqual(hub.route(self.hw,saved,'en',self.all,'ja'),'hy7')
            self.assertEqual(hub.route(self.hw,saved,'ko',self.all,'zh'),'index9')

    def test_bundled_rules_need_no_external_files(self):
        for mb in (0,3072,6144,8192,12288):
            device=hub.hardware(f'GPU, 8.9, {mb}')
            for tier in ('auto','light','balanced','quality'):
                for target in hub.TARGET_LANGUAGES:
                    cfg={'profile':tier}
                    speech,*keys=hub.plan(cfg,device,[target])
                    self.assertEqual(len(keys),1)
                    self.assertTrue(all(hub.catalog()[k].get('repo') for k in [speech,*keys]))
                    for lang in ('und','en','ko','ja','zh'):
                        self.assertIn(hub.route(device,cfg,lang,set(keys),target),keys)

    def test_old_preferences_are_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'models.json'
            p.write_text('{"translation":"hy7","languages":{"ja":"qw4"}}')
            cfg=hub.settings(p.parent)
            self.assertEqual(cfg['profile'],'auto')
            self.assertEqual(hub.route(self.hw,cfg,'ja',self.all,'zh'),'hy7')
            self.assertEqual(cfg['languages'],{'ja':'qw4'})
