"""Regression fixtures use invented dialogue, never users' files."""
import unittest,sys,tempfile,contextlib,json
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine as e, story, modelhub as h

def row(k,text,start=None):
    sec=(k-1)*4 if start is None else start
    return (str(k),f'00:{sec//60:02}:{sec%60:02},000 --> 00:{(sec+3)//60:02}:{(sec+3)%60:02},000',text)

class EngineChecks(unittest.TestCase):
    def test_majority(self):
        rows=[row(1,'片头')]+[row(k,'Where is the train?') for k in range(2,32)]
        for n in ('Show.srt','Show.zh.srt','Show.en.srt'):
            self.assertEqual(h.detect_language(Path(n),rows),'en')
        self.assertEqual(h.detect_language(Path('Show.en.srt'),[row(i,'我还有事情要办。') for i in range(1,8)]),'zh')
    def test_facts(self):
        for a,b,t in [('他丢了十五万，不是五十万。','He lost fifteen thousand, not five hundred thousand.','en'),
                      ("He didn't call.",'他打电话了。','zh'),('He only paid fifteen dollars.','他只付了五十美元。','zh'),
                      ('She lent me her car.','我借给她一辆车。','zh'),('明日のシフト、代わってもらえませんか。','明天的班能让我替您上吗？','zh')]:
            self.assertTrue(story.problem(0,b,[row(1,a)],[],{},t),a)
        for a,b,t in [('不是十五万，是五十万。','Not 150,000, but 500,000.','en'),("Don't leave.",'别走。','zh'),('It was twenty minutes ago.','那是二十分钟前。','zh'),("I'm not sure.",'我不确定。','zh')]:
            self.assertFalse(story.problem(0,b,[row(1,a)],[],{},t),a)
    def test_retry_numeric_input(self):
        import accuracy
        self.assertEqual(accuracy.explicit_amounts('丢的是十五万，不是五十万。'),'丢的是150000，不是500000。')
        for phrase in ('万一有事怎么办','千万别去','他有三五万','这边有三十多万','花了十几万','不到两万五','十万火急','十一点五万','有一两万。','千万不要来'):
            self.assertEqual(accuracy.explicit_amounts(phrase),phrase)
    def test_scenes(self):
        a=[row(1,'A fire engine.'),row(2,"It's in the bay."),row(3,'The harbor.',76)]
        self.assertEqual(list(e.analysis_blocks(a)),[(0,2),(2,3)])
    def test_names(self):
        self.assertEqual(story.confirmed_terms(['Captain Mercer, dispatch called.'],['梅瑟队长，来电话了。'],{}).get('Mercer'),'梅瑟')
        self.assertNotIn('Mercer',story.confirmed_terms(['Captain Mercer.','Captain Mercer.'],['默瑟队长。','梅瑟队长。'],{}))
    def test_resume(self):
        from checkpoint import Resume
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'in.mp4'
            p.write_bytes(b'video')
            state=Resume(Path(d),p,{'track':1})
            scene={'names':1}
            state.write('zh',scene,['甲','乙'])
            again=Resume(Path(d),p,{'track':1})
            self.assertEqual(again.read('zh',scene),['甲','乙'])
            self.assertIsNone(again.read('zh',{'names':2}))
            self.assertIsNone(Resume(Path(d),p,{'track':2}).read('zh',scene))
            p.write_bytes(b'changed!!')
            self.assertIsNone(Resume(Path(d),p,{'track':1}).read('zh',scene))
            again.clear()
            self.assertIsNone(again.read('zh',scene))
    def test_formats(self):
        import subtitles
        with tempfile.TemporaryDirectory() as d:
            for ext in ('ass','vtt','srt'):
                p=Path(d)/('x.'+ext)
                rows=[row(1,'Hello, world!\n你好'),row(2,'第二句')]
                e.save(p,rows,False)
                self.assertEqual(e.read_srt(p),rows)
                with self.assertRaises(FileExistsError):e.save(p,rows,False)
            self.assertIn('下午好',subtitles.parse('WEBVTT\n\nalpha\n01:02.300 --> 01:04.500 align:start\n下午好\n','.vtt')[0][2])
    def test_audio(self):
        import sources
        streams=[dict(number=1,language='en',title='Commentary',default=True),dict(number=2,language='ja',title='',default=False)]
        self.assertEqual(sources.audio_choice(streams,'ja'),2)
        self.assertEqual(sources.audio_choice(streams,'auto'),2)
        self.assertFalse(sources.coverage([row(1,'Sign')],5400))
        self.assertTrue(sources.coverage([row(i,'A sentence') for i in range(1,60)],240))
    def test_filename_uses_final_format(self):
        for ext in ('ass','vtt','srt'):
            src=Path('Film.'+ext)
            self.assertEqual(e.output_path(src,'zh',naming='title',fmt=ext),Path('Film.zh.'+ext))
            self.assertEqual(e.output_path(Path('Film.srt'),'zh',naming='title',fmt='vtt'),Path('Film.vtt'))
    def test_track_choice(self):
        import sources
        streams=[dict(number=1,language='und',title='',default=True)]
        prefs={'language':'auto'}
        progress=Mock(audio_track=99)
        with patch.object(sources,'inspect',return_value=(60,streams,[])):
            with self.assertRaises(ValueError):
                sources.select(Path('Film.mkv'),None,e,{'use_tracks':True},prefs,'zh',progress)
            progress.audio_track=1
            with patch.object(Path,'is_file',return_value=True),patch.object(e,'read_srt',side_effect=AssertionError):
                self.assertEqual(sources.select(Path('Film.mkv'),None,e,{'use_tracks':True,'auto_audio':True},prefs,'zh',progress),(1,None))
    def test_interrupted_translation(self):
        import checkpoint
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'Show.en.srt'
            f.write_text('synthetic',encoding='utf8')
            progress=Mock()
            entries=[row(k,'Line '+str(k)) for k in range(1,13)]
            progress.resume=checkpoint.Resume(Path(d),f,{'track':1})
            def simulate(url,original,translated,start,end,*args):
                if start:raise KeyboardInterrupt()
                translated.extend(['继续']*(end-start))
            with patch.object(e,'analyze_subtitles',return_value=([(0,12,{})],{})),patch.object(e,'translate_range',simulate),self.assertRaises(KeyboardInterrupt):
                e.translate(entries,None,progress)
            progress.resume=checkpoint.Resume(Path(d),f,{'track':1})
            def after(url,original,translated,start,end,*args):
                self.assertEqual((start,end),(8,12))
                translated.extend(['完成']*(end-start))
            with patch.object(e,'analyze_subtitles',side_effect=AssertionError),patch.object(e,'translate_range',after):
                result=e.translate(entries,None,progress)
            self.assertEqual([t for _,_,t in result],['继续']*8+['完成']*4)
    def test_language_tag_is_a_hint(self):
        rows=[row(i,t) for i,t in enumerate(('Vous avez tout le temps.','Nous sommes dans le jardin.','Je ne veux pas vous voir.'),1)]
        self.assertEqual(h.detect_language(Path('Film.en.srt'),rows),'fr')
        self.assertEqual(h.detect_language(Path('Film.en.srt'),rows,'en'),'en')
    def test_idioms(self):
        import accuracy
        self.assertEqual(accuracy.quantities('$100-200'),[100,200])
        self.assertEqual(accuracy.quantities('三万一千'),[31000])
        self.assertTrue(accuracy.fact_risk('不是十五万，是五十万。','Not 500,000, but 150,000.','en'))
        self.assertTrue(accuracy.fact_risk('He paid fifteen dollars, not fifty dollars.','他付了五十美元，不是十五美元。','zh'))
        self.assertFalse(accuracy.fact_risk('不是十五万，是五十万。','500,000, not 150,000.','en'))
        for t in ['千万别去','万一有事怎么办','两万五','他有三五万','十万火急']:
            self.assertFalse(accuracy.quantities(t),t)
        with patch.object(e,'translate_batch',side_effect=AssertionError):
            out,_=e.repair_rows([row(1,'Never go.')],[row(1,'千万别去')],lambda:None,Mock(),{},'en')
        self.assertEqual(out[0][2],'Never go.')
    def test_preserve_styles(self):
        import subtitles
        self.assertEqual(subtitles.ass_text('x < 30 and > 10 {units}'),'x < 30 and > 10 {units}')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'Title.vtt'
            text='WEBVTT\n\nNOTE comments\n\nSTYLE\n::cue { color: red }\n\nintro\n00:01.000 --> 00:02.000 align:start\n<v Jane>Hello</v>\n\nend\n00:03.000 --> 00:04.000\n<c.b>Bye</c>\n'
            p.write_text(text,encoding='utf8')
            rows=e.read_srt(p)
            rows[0]=(*rows[0][:2],'New line')
            self.assertEqual(subtitles.render(rows,'.vtt',p),text.replace('Hello','New line'))
    def test_align(self):
        import sources
        a=[row(i,'Dialogue number '+str(i),i*5) for i in range(1,13)]
        b=[row(i,'Dialogue number '+str(i),i*5+8) for i in range(1,13)]
        self.assertEqual(sources.synchronize(a,b),b)
        with self.assertRaises(ValueError):sources.synchronize(a,[row(1,'unrelated')])
