import unittest, os, sys, tempfile
from pathlib import Path
from contextlib import contextmanager
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import importlib.util

def cue(n,line):
    return (str(n), f"00:00:{2*n:02d},000 --> 00:00:{2*n+1:02d},600",line)

class StoryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.assertIsNotNone(importlib.util.find_spec('story'), '缺少跨集索引与字幕修复功能')
        import story
        self.s=story

    def test_retry_instructions_stay_out_of_history_when_repair_fails(self):
        from unittest.mock import patch
        attempted=[]
        def retry(i,reason):
            attempted.append(reason)
            return ''
        with patch.dict(os.environ,SUBTALE_UI='zh'):
            _,review=self.s.repair([cue(1,'我打了他。')],[cue(1,'She hit him.')],retry)
        self.assertEqual(len(attempted),1)
        self.assertTrue(any('1' in w and '人称' in w for w in review.warnings))
        self.assertNotIn(attempted[0],review.warnings[0])

    def test_sort_by_episode_with_season_and_extensions(self):
        x=self.s.episode
        a=x(self.base/'信号.S01E03.1080p.en.srt')
        b=x(self.base/'信号 S01E10 预告.mkv')
        self.assertEqual(a.key,b.key)
        self.assertLess(a.index,b.index)
        self.assertEqual(x(self.base/'Firehouse Episode 1 Thanksgiving Part 1.en.srt').key,
                         x(self.base/'Firehouse EP02.mkv').key)
        self.assertEqual(x(self.base/'信号 第2集.mp4').key,x(self.base/'信号 第十一集.mkv').key)
        self.assertEqual(x(self.base/'South Road 01.mkv').key,x(self.base/'South Road 02.en.srt').key)
        self.assertIsNone(x(self.base/'Movie.2024.mp4'))
        self.assertIsNone(x(self.base/'Home.mp4'))
        self.assertIsNone(x(self.base/'01.mp4'))
        files=[self.base/n for n in ('信号 EP10.mkv','City Ep1.mkv','信号 EP02.mkv')]
        self.assertEqual([f.name for f in self.s.ordered(files)],['信号 EP02.mkv','City Ep1.mkv','信号 EP10.mkv'])

    def test_memory_survives_restart_and_is_bounded_to_past_matching_show(self):
        x=self.s.episode
        a=x(self.base/'North S01E02.en.srt')
        mem=self.s.Memory(self.base)
        src=['Jordan, call dispatch.','The crew is ready.']
        out=['乔丹，呼叫调度。','队员们准备好了。']
        profile={'scene':'消防员乔丹联系调度。','terms':'Jordan=乔丹\nAli=阿里\ncrew=飞船\ncall=呼叫'}
        mem.commit(a,src,out,profile)
        del mem
        mem=self.s.Memory(self.base)
        for title in ('North S01E01','North S01E02','South S01E03','North','sub/North S01E03'):
            self.assertFalse(mem.guide(x(self.base/(title+'.mp4')),['Jordan, wait!']))
        good=mem.guide(x(self.base/'North S01E03.mp4'),['Jordan, wait!'])
        self.assertEqual(good['terms'],{'Jordan':'乔丹'})
        self.assertIn('调度',str(good))
        self.assertNotIn('Ali',str(good))
        self.assertFalse(mem.guide(x(self.base/'North S01E03.mp4'),['Wait for Jordana.']))
        mem.clear()
        self.assertFalse(mem.guide(x(self.base/'North S01E03.mp4'),src))

    def test_evidence_when_model_does_not_return_glossary(self):
        source=['Jordan, are you on duty?', 'I work with Jordan.','Emma, call the station!', 'Jake,','Okay, this is it.']
        lines=['乔丹，你值班吗？','我和乔丹一起工作。','艾玛，呼叫消防站！','杰克。','好了，就这样。']
        pairs=self.s.confirmed_terms(source,lines,{'scene':'消防员乔丹今天值班。'})
        self.assertEqual(pairs,{'Jordan':'乔丹','Emma':'艾玛','Jake':'杰克'})
        self.assertFalse(self.s.confirmed_terms(['Jake, wait!','Jake, please!'],['杰克，等等！','杰科，别！'],{}))

    def test_repairs_only_bad_lines_with_source_and_keeps_timestamps(self):
        orig=[cue(1,'Come here!'),cue(2,'Go away now, please!'),cue(3,'This is for you.'),cue(4,'All good.')]
        zh=[cue(1,'过来！'),cue(2,'Go away now, please!'),cue(3,'给你的。”}]]{}）（注：缺失）[{'),cue(4,'都好。')]
        def fix(i,why):
            if i==0 or i==3: raise AssertionError('健康条目不应重译')
            return {1:'请马上走！',2:'这是给你的。'}[i]
        new,report=self.s.repair(zh,orig,fix)
        self.assertEqual(new,[cue(1,'过来！'),cue(2,'请马上走！'),cue(3,'这是给你的。'),cue(4,'都好。')])
        self.assertEqual(report.fixed,[2,3])
        self.assertEqual(zh[1][2],'Go away now, please!')

    def test_detects_unrelated_repeated_translation_without_changing_repeated_source(self):
        original=[cue(1,'Take the train home.'),cue(2,'Take the train home.'),cue(3,'Detectives solved a case.')]
        zh=[cue(i,'坐火车回家吧。') for i in (1,2,3)]
        new,report=self.s.repair(zh,original,lambda i,why:'警探们破案了。')
        self.assertEqual(report.fixed,[3])
        self.assertEqual(new[1][2],'坐火车回家吧。')

    def test_without_matching_original_cleans_safe_tail_and_marks_uncertain(self):
        bad=[cue(1,'看看他那表现。”}, {'),cue(2,'他喊道：“小心！”'),cue(3,'（注：模型修正）')]
        new,r=self.s.repair(bad,None,None)
        self.assertEqual(new[0][2],'看看他那表现。')
        self.assertEqual(new[1],bad[1])
        self.assertTrue(any('3' in warning for warning in r.warnings))
        with self.assertRaises(ValueError):
            self.s.repair(bad,[cue(1,'Hello')],None)
        shifted=bad.copy()
        shifted[0]=('1','00:00:00,000 --> 00:00:00,800','A')
        with self.assertRaises(ValueError):
            self.s.repair(bad,shifted,None)

    def test_flags_short_or_overlapping_cues_but_never_guesses_timing(self):
        rows=[cue(1,'出发吧。'),('2','00:00:03,500 --> 00:00:03,600','屋顶是蓝色的。')]
        new,r=self.s.repair(rows,None,None)
        self.assertEqual(new,rows)
        self.assertTrue(any('重叠' in s for s in r.warnings))
        self.assertTrue(any('过短' in s for s in r.warnings))

    def test_checks_glossary_only_on_source_terms_and_rejects_bad_repair(self):
        orig=[cue(1,'Jordan, hello!'),cue(2,'Okay.')]
        zh=[cue(1,'约旦，你好！'),cue(2,'好。')]
        new,r=self.s.repair(zh,orig,lambda i,why:'乔丹，你好！',{'Jordan':'乔丹'})
        self.assertEqual(new[0][2],'乔丹，你好！')
        new,r=self.s.repair(zh,orig,lambda i,why:'{"error":""}',{'Jordan':'乔丹'})
        self.assertEqual(new,zh)
        self.assertTrue(r.warnings)

    def test_repair_flags_invented_sports_match_and_keeps_real_match(self):
        orig=[cue(1,"It's over."),cue(2,"My scholarship, the draft, everything."),cue(3,"My football career is over!")]
        zh=[cue(1,"比赛结束了。"),cue(2,"我的奖学金、选秀机会、所有的一切。"),cue(3,"我的足球生涯结束了！")]
        new,r=self.s.repair(zh,orig,lambda i,why:"全完了。")
        self.assertEqual(new[0][2],"全完了。")
        self.assertEqual(r.fixed,[1])
        real=[cue(1,"It's over."),cue(2,"They won the game.")]
        new,r=self.s.repair(zh[:2],real,lambda i,why:"不该替换")
        self.assertEqual(new[0],zh[0])

if __name__=='__main__': unittest.main()
