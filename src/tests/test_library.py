"""Per-model controls, pinned selection and faithful subtitle review."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import modelhub as m
import story

class Library(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.hw=m.hardware('GPU, 8.9, 12282')
        self.p=m.settings(self.root)
        self.gg=self.root/'我的 翻译.gguf'
        self.gg.write_bytes(b'GGUF'+b'x'*256)
        self.ct=self.root/'My CT2'
        self.ct.mkdir()
        for name in ('model.bin','tokenizer.json','config.json','vocabulary.txt'):
            (self.ct/name).write_bytes(b'ct2')
    def link(self,path):
        with patch.object(m,'probe_local') as probe:
            m.link(self.p,path,self.hw)
            probe.assert_called_once()
    def test_custom_models_survive_reload_and_cannot_override_catalog(self):
        self.link(self.gg)
        self.link(self.ct)
        a,b=m.plan(self.p,self.hw)
        m.activate(self.root,self.root,self.p,self.hw)
        saved=m.settings(self.root)
        self.assertEqual(m.speech_model(self.root,self.hw,saved),(self.ct,a))
        self.assertEqual(m.route(self.hw,saved,'ja',{'qw4',b}),b)
        self.assertEqual(m.inventory(saved)[b]['title'],self.gg.stem)
        self.assertNotIn(b,m.catalog())
        self.assertTrue(m.ready(self.root,m.inventory(saved)[b],saved))
        saved['local_models']['hy7']=saved['local_models'][b]
        with self.assertRaises(ValueError):m.plan(saved,self.hw)
    def test_same_size_modified_file_fails_no_network(self):
        self.link(self.gg)
        b=self.p['translation']
        self.gg.write_bytes(b'GGUF'+b'z'*256)
        with patch.object(m,'fetch',side_effect=AssertionError):
            with self.assertRaises(ValueError):m.ensure(self.root,b,self.p)
            with self.assertRaises(ValueError):m.verify_one(self.root,b,self.p)
        self.assertEqual(self.gg.read_bytes()[-1:],b'z')
    def test_detach_one_clears_only_its_assignments(self):
        self.link(self.gg)
        self.link(self.ct)
        a,b=m.plan(self.p,self.hw)
        self.p['languages']={'de':b,'ja':'qw4'}
        m.detach(self.p,b)
        self.assertEqual(self.p['languages'],{'ja':'qw4'})
        self.assertEqual(self.p['translation'],'auto')
        self.assertEqual(self.p['speech'],a)
        self.assertEqual(set(self.p['external']),{a})
        self.assertNotIn(b,m.inventory(self.p))
        self.assertTrue(self.gg.exists())
    def test_no_silent_execution_or_registration(self):
        bad=self.root/'bad.gguf'
        bad.write_bytes(b'not gguf')
        with patch.object(m,'probe_local',side_effect=AssertionError):
            for path in (bad,self.root,self.ct/'model.bin'):
                with self.assertRaises(ValueError):m.link(self.p,path,self.hw)
        with patch.object(m,'probe_local',side_effect=ValueError('invalid')):
            with self.assertRaises(ValueError):m.link(self.p,self.gg,self.hw)
        self.assertFalse(self.p['external'])
        self.assertFalse(self.p.get('local_models'))
    def test_pinned_no_fallback_and_explicit_routes(self):
        for code in ('en','zh','ja','ko','fr','und'):
            self.assertEqual(m.route(self.hw,self.p,code,{'hy7','qw4'}),'hy7')
        self.p['languages']={'ja':'qw4'}
        self.assertEqual(m.route(self.hw,self.p,'ja',{'hy7','qw4'}),'qw4')
        self.p['translation']='hy7'
        with self.assertRaises(ValueError):m.route(self.hw,self.p,'ja',{'qw4'})
    def test_readonly_verification_cannot_trigger_download(self):
        with patch.object(m,'fetch',side_effect=AssertionError):
            with self.assertRaises(ValueError):m.verify_one(self.root,'hy7',self.p)
    def test_unstated_death_and_softened_swearing(self):
        for source,bad,good in [('She drove away.','我开车走了。','她开车走了。'),
                                 ('He shot two people.','他开枪打死了两个人。','他开枪打中了两个人。'),
                                 ("Don't fucking touch me.",'别碰我。','别他妈碰我。')]:
            self.assertTrue(story.problem(0,bad,[('1','',source)],[],{}))
            self.assertFalse(story.problem(0,good,[('1','',source)],[],{}))
        for s,t in [('He hit me.','我被他打了。'),('He is my dad.','我爸就是他。'),
                    ('He shot and killed him.','他开枪打死了他。'),('He shot him dead.','他枪杀了他。'),
                    ('They were fucking.','他们在做爱。'),("Don't touch me.",'别碰我。')]:
            self.assertFalse(story.problem(0,t,[('1','',s)],[],{}))
