"""Regression cases for scoped retries, cue identity and elapsed-time estimates."""
import io, json, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine as e

class TranslationSpeed(unittest.TestCase):
    def replies(self,*values):
        responses=iter(values)
        def reply(req,timeout):
            item=next(responses,None)
            if item is None:raise AssertionError('Repeated already accepted cues')
            status,text=item if isinstance(item,tuple) else ('stop',item)
            return io.BytesIO(json.dumps({'choices':[dict(message={'content':text},finish_reason=status)]}).encode())
        return patch.object(e,'urlopen',reply)

    def test_one_artifact_does_not_repeat_neighbours(self):
        result=[]
        with self.replies('{"1":"等等。","2":"走。”}, {","3":"保重。"}','快跑！'):
            e.translate_range('http://local',['Wait.','Run!','Take care.'],result,0,3,lambda _:None)
        self.assertEqual(result,['等等。','快跑！','保重。'])

    def test_bad_plain_retry_keeps_the_other_cues(self):
        result=[]
        with self.replies('{"1":"远处。","2":"}","3":"保重。"}','（译者注：内容缺失）','快跑！'):
            e.translate_range('http://local',['Far away.','Run!','Take care.'],result,0,3,lambda _:None)
        self.assertEqual(result,['远处。','快跑！','保重。'])

    def test_plain_retry_cannot_leak_a_numbered_json_field(self):
        out=[]
        with self.replies('{"1":"...","2":"保重。"}','走。","2":"保重。','走吧。'):
            e.translate_range('http://local',['Go.','Take care.'],out,0,2,lambda _:None)
        self.assertEqual(out,['走吧。','保重。'])
        for line in ('"1":"好吧。"','好吧。","2":"下一句。','好吧。\n"2":"下一句。"'):
            with self.assertRaises(ValueError):e.clean_translation('OK.',line,'zh')
            self.assertTrue(e.story.META.search(line))
        self.assertEqual(e.clean_translation('Press "2".','按"2"。','zh'),'按"2"。')
        e.validate_dialogue('他说"5"："我就选这个。"')

    def test_common_name_translations_do_not_require_an_english_acronym(self):
        for name in ('Kentucky Fried Chicken','K.F.C.'):
            self.assertEqual(e.clean_translation(name,'肯德基','zh'),'肯德基')

    def test_persistent_bad_reply_is_never_published(self):
        out=[]
        with self.replies('{"1":"...","2":"保重。"}','（译者注：内容缺失）','}'),self.assertRaises(RuntimeError):
            e.translate_range('http://local',['Go.','Take care.'],out,0,2,lambda _:None)
        self.assertFalse(out)

    def test_recovery_does_not_count_restored_lines_as_new_work(self):
        from unittest.mock import Mock
        now=[10.]
        events=[]
        rows=[(str(i),'00:00:00,000 --> 00:00:01,000','Go.') for i in range(24)]
        def work(url,original,out,start,end,*args):
            now[0]+=8
            out.extend(['走。']*(end-start))
        with patch.object(e,'send',lambda **ev:events.append(ev['translation'])),patch.object(e.time,'monotonic',lambda:now[0]),patch.object(e,'translate_range',work):
            p=e.Progress(1)
            p.start(1,'test','zh')
            p.resume=Mock()
            p.resume.read.side_effect=[['走。']*8,([(0,24,{})],{})]
            p.log=lambda *a,**kw:None
            e.translate(rows,None,p)
        self.assertIsNone(next(u for u in events if u['fraction']==1/3)['remaining'])
        self.assertEqual(next(u for u in events if u['fraction']==2/3)['remaining'],8)

    def test_no_guess_from_initialization_when_draft_has_no_new_lines(self):
        self.assertIn('--:--',e.Stage(started=1,fraction=.5).line('Translation',41))

    def test_language_layers_are_included_in_remaining_work(self):
        updates=[]
        with patch.object(e,'send',lambda **ev:updates.append(ev['translation'])):
            p=e.Progress(1)
            p.start(1,'test','zh')
            p.tracks=2
            p.update('Translation','batch',.5,4)
        self.assertEqual(updates[-1]['fraction'],.25)
        self.assertEqual(updates[-1]['remaining'],12)

    def test_truncated_tail_preserves_complete_numbered_values(self):
        result=[]
        with self.replies(('length','{"1":"等等。","2":"快跑！","3":"保'),'保重。'):
            e.translate_range('http://local',['Wait.','Run!','Take care.'],result,0,3,lambda _:None)
        self.assertEqual(result,['等等。','快跑！','保重。'])

    def test_repeated_text_repaired_at_its_own_position(self):
        result=[]
        with self.replies('{"1":"我在火车站等你。","2":"我在火车站等你。","3":"别忘了。"}','晚安。'):
            e.translate_range('http://local',['Meet me at the station.','Good night.','Remember.'],result,0,3,lambda _:None)
        self.assertEqual(result,['我在火车站等你。','晚安。','别忘了。'])

    def test_ambiguous_or_incomplete_mapping_never_passes(self):
        for text in ['{"1":"甲","1":"乙","2":"丙"}','{"1":"甲","3":"乙"}','{"2":"乙","1":"甲"}',
                     '{"1":"甲","2":"..."}','{"1":"甲","2":"{注}"}','{"1":"甲","2":null}']:
            with self.subTest(text=text),self.replies(text),self.assertRaises(ValueError):
                e.translate_batch('http://local',['Hello.','Goodbye.'],{})

    def test_valid_numbered_cues_do_not_lose_escapes(self):
        with self.replies(json.dumps({'1':'他说 "好"。','2':'回来吧。'})):
            self.assertEqual(e.translate_batch('http://local',['He said yes.','Come home.'],{}),['他说 "好"。','回来吧。'])

    def test_elapsed_keeps_setup_while_eta_excludes_it(self):
        now=[1.]
        updates=[]
        def scene(*args):
            now[0]+=39
            return [(0,16,{})],{}
        def work(url,original,out,start,end,*args):
            out.extend(['走。']*(end-start))
            now[0]+=4
        rows=[(str(i),'00:00:00,000 --> 00:00:01,000','Go.') for i in range(16)]
        with patch.object(e,'send',lambda **ev:updates.append(ev['translation'])),patch.object(e.time,'monotonic',lambda:now[0]),patch.object(e,'analyze_subtitles',scene),patch.object(e,'translate_range',work):
            p=e.Progress(1)
            p.start(1,'test','zh')
            p.update('Translation','loading')
            e.translate(rows,None,p)
        half=next(u for u in updates if u['fraction']==.5)
        self.assertEqual(half['elapsed'],43)
        self.assertEqual(half.get('remaining'),4)
