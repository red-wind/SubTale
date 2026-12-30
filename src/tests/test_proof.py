"""Regression cases for speech cuts and the local proofreading session."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine as e
import breaks
import proof

A='00:00:01,100 --> 00:00:03,200'
B='00:00:03,500 --> 00:00:03,720'

class Review(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir=Path(tmp.name)
        p=patch.object(e,'DATA',self.dir/'data')
        p.start()
        self.addCleanup(p.stop)
        self.files=[self.dir/k for k in ['North S01E01.srt','North S01E02.srt','Other S01E01.srt']]
        m=e.story.Memory(e.DATA)
        for f,word in zip(self.files,['山姆','萨姆','山姆']):
            e.save(f,[('5',A,word+'，你好！'),('8',B,'Go!')],False)
            m.commit(m.resolve(f,'zh'),['Sam, hi.'],[word+'，你好！'],{'terms':'Sam='+word})
        m.pin(m.resolve(self.files[0],'zh'),'Sam','塞姆')
        self.s=proof.Session()
        self.state=self.s.handle(dict(op='open',files=[dict(path=str(p)) for p in self.files],target='zh'))
    def do(self,op,**kw):
        return self.s.handle(dict(op=op,**kw))
    def test_conflicts_timing_and_scope(self):
        self.assertEqual(len(self.state['groups']),2)
        self.assertEqual(len(self.state['rows']),4)
        self.assertEqual({(x['old'],x['new']) for x in self.state['suggestions']},{('山姆','塞姆'),('萨姆','塞姆')})
        self.assertTrue(all(r['note'] for r in self.do('query',view='issues')['rows']))
        self.assertEqual(len(self.do('query',group=1)['rows']),2)
        self.assertFalse(self.do('query',group=1)['suggestions'])
    def test_selection_undo_export_collision_and_edited_line_protection(self):
        first=self.files[0]
        original=first.read_bytes()
        match=self.do('query',old='山姆',new='塞姆')['rows'][0]
        self.assertEqual(match['draft'],'塞姆，你好！')
        changed=self.do('replace',ids=[match['id']])
        self.assertEqual(changed['count'],1)
        self.assertEqual(self.do('undo')['count'],0)
        self.do('edit',id=match['id'],text='山姆，我改过。',start='00:00:01,100',end='00:00:03,200')
        self.assertFalse(self.do('query',old='山姆',new='唐')['rows'][0]['draft'])
        old=first.with_suffix('.reviewed.srt')
        old.write_bytes(b'unchanged')
        res=self.do('export')
        self.assertEqual(len(res['written']),1)
        self.assertFalse(res['dirty'])
        self.assertEqual(e.read_srt(Path(res['written'][0])),[('5',A,'山姆，我改过。'),('8',B,'Go!')])
        self.assertEqual(old.read_bytes(),b'unchanged')
        self.assertEqual(first.read_bytes(),original)
        self.assertFalse(self.files[2].with_suffix('.reviewed.srt').exists())
    def test_external_change_and_invalid_line(self):
        key=self.state['rows'][0]['id']
        def change(text,end):
            return self.do('edit',id=key,text=text,start='00:00:01,100',end=end)
        for text,end in [('hello','00:00:04,000'),('hi','00:00:00,005'),('hi\n\nno','00:00:02,200'),('no”}, {','00:00:02,000')]:
            with self.assertRaises(ValueError):change(text,end)
        change('ok','00:00:02,200')
        self.files[0].write_bytes(b'changed elsewhere')
        with self.assertRaises(ValueError):self.do('export')
        self.assertFalse(list(self.dir.glob('*.reviewed*.srt')))
    def test_text_boundaries_and_markup(self):
        self.assertEqual(proof.substitute('<i>Ann</i> met Anna. ANN','Ann','Eve'),'<i>Eve</i> met Anna. Eve')
        self.assertEqual(proof.substitute('<font color="Ann">Anna</font>','Ann','Jo'),'<font color="Ann">Anna</font>')
        self.assertEqual(proof.substitute('A.B or A+B','A+B','Z'),'A.B or Z')
    def test_media_pairing_and_short_clip(self):
        f=self.dir/'Talk.en+orig.srt'
        e.save(f,[('3',A,'Hello\n你好')],False)
        movie=self.dir/'Talk.mp4'
        movie.touch()
        self.assertEqual(proof.pair(f),movie)
        with patch.object(e,'ffmpeg',return_value='ffmpeg'),patch.object(e,'run',side_effect=lambda args,log:args[-1].write_bytes(b'X'*200)) as run:
            proof.extract(movie,self.dir/'out.wav',900,3450,2)
            args=run.call_args.args[0]
            self.assertEqual(args[args.index('-map')+1],'0:a:1')
            self.assertAlmostEqual(float(args[args.index('-ss')+1]),.9)
            self.assertAlmostEqual(float(args[args.index('-t')+1]),2.55)
        (self.dir/'Talk.mov').touch()
        self.assertIsNone(proof.pair(f))
    def test_clip_results_stay_suggestions(self):
        source=self.files[0].with_suffix('.mp4')
        source.touch()
        s=proof.Session()
        r=s.handle(dict(op='open',files=[dict(path=str(source),output=str(self.files[0]))],target='zh'))
        cue=r['rows'][0]
        with patch.object(proof,'extract'),patch.object(proof,'listen',return_value=('Sam, hello.','en')):
            r=s.handle(dict(op='listen',id=cue['id'],start=cue['start'],end=cue['end']))
        self.assertEqual(r['heard'],'Sam, hello.')
        self.assertFalse(s.handle(dict(op='query'))['dirty'])
    def test_missing_or_invalid_does_not_hide_valid_files(self):
        self.files[0].write_bytes(b'corrupt')
        s=proof.Session()
        r=s.handle(dict(op='open',files=[dict(path=str(p)) for p in self.files],target='zh'))
        self.assertEqual(len(r['rows']),2)
        self.assertTrue(r['warning'])
    def test_wrap_preview_on_imported_subtitles_is_reversible(self):
        line='The first part of our show ends here, and now the questions begin.'
        f=self.dir/'Show.srt'
        e.save(f,[('8',A,line)],False)
        session=proof.Session()
        session.handle(dict(op='open',files=[dict(path=str(f),notes={'8':'Review translation'})],target='en'))
        row=session.handle(dict(op='query',view='wrap'))['rows'][0]
        self.assertIn('Review translation',row['note'])
        self.assertIn('\n',row['draft'])
        session.handle(dict(op='replace',ids=[row['id']]))
        r=session.handle(dict(op='query',view='changed'))['rows'][0]
        self.assertEqual(r['time'],A)
        self.assertEqual(r['text'],row['draft'])
        session.handle(dict(op='undo'))
        self.assertFalse(session.changes)
        self.assertEqual(e.read_srt(f),[('8',A,line)])

    def test_review_joins_a_short_wrapped_clause_only_on_request(self):
        text='因为这件事，\n我错过了去市里比赛的机会。'
        path=self.dir/'Club.srt'
        keep=['- 等一下，\n- 你在说什么？','今天，\nJust today.', '<i>等一下，\n你在说什么？</i>',
              '快来。\n时间到了。','小王：等一下，\n小李：干什么？']
        e.save(path,[(str(i),A,line) for i,line in enumerate([text]+keep,1)],False)
        session=proof.Session()
        session.handle(dict(op='open',files=[dict(path=str(path))],target='zh'))
        proposals=session.handle(dict(op='query',view='wrap'))['rows']
        self.assertEqual([r['draft'] for r in proposals],[text.replace('\n','')])
        self.assertEqual(breaks.wrap_caption(text),text)
        self.assertEqual(e.read_srt(path)[0],('1',A,text))
        session=proof.Session()
        session.handle(dict(op='open',files=[dict(path=str(path),tracks=['zh','orig'])],target='zh'))
        self.assertEqual(session.handle(dict(op='query',view='wrap'))['total'],0)

    def test_reading_speed_counts_wrapped_text_and_separates_languages(self):
        span='00:00:50,070 --> 00:00:51,570'
        text='因为这件事，\n我错过了去市里参加比赛的机会。'
        pair='明天早上见。\nSee you in the morning.'
        self.assertFalse(e.story.reads_too_fast('今早我们一起去图书馆。\n今早我們一起去圖書館。',1500,('zh','zh-Hant')))
        for line,issues in [(text,1),(pair,0)]:
            path=self.dir/('Club'+str(issues)+'.srt')
            rows=[('1',span,line)]
            e.save(path,rows,False)
            session=proof.Session()
            session.handle(dict(op='open',files=[dict(path=str(path))],target='zh'))
            self.assertEqual(session.handle(dict(op='query',view='issues'))['total'],issues)
            self.assertEqual(len(e.story.timing_issues(rows,'zh')),issues)

    def test_mixed_tracks_only_edit_the_selected_translation(self):
        p=self.dir/'Talk.en+orig.srt'
        e.save(p,[('5',A,'Ann is here.\nAnn 来了。'),('6',B,'Ann')],False)
        s=proof.Session()
        state=s.handle(dict(op='open',files=[dict(path=str(p))],target='en'))
        self.assertEqual(state['rows'][0]['source'],'Ann 来了。')
        state=s.handle(dict(op='query',old='Ann',new='Anne'))
        self.assertEqual(len(state['rows']),1)
        self.assertEqual(state['rows'][0]['draft'],'Anne is here.\nAnn 来了。')
        self.assertEqual(s.handle(dict(op='query',old='来了',new='去过'))['total'],0)

    def test_srt_repair_layout_is_default_and_optional(self):
        f=self.dir/'Report.en.srt'
        line='After a long day at the station, we finally caught the last train.'
        e.save(f,[('18',A,line)],False)
        with patch.dict(os.environ,SUBTALE_UI='en'),patch.object(e,'send'):
            with patch.object(e.hub,'hardware',return_value={'speech':'base','translation':'hy18','mb':0}):
                self.assertEqual(e.run_job([f],'fix',False),0)
                out=self.dir/'Report.en.fixed.srt'
                self.assertEqual(e.read_srt(out),[('18',A,breaks.wrap_caption(line))])
                out.rename(self.dir/'smart.srt')
                self.assertEqual(e.run_job([f],'fix',False,captions='classic'),0)
                self.assertEqual(e.read_srt(out),[('18',A,line)])
        self.assertEqual(e.read_srt(f),[('18',A,line)])

    def test_manual_collection_isolation_and_scope(self):
        mem=e.story.Memory(e.DATA)
        mem.assign(self.files[:2],'Two episodes')
        mem.assign([self.files[-1]],'Other film')
        s=proof.Session()
        r=s.handle(dict(op='open',files=[dict(path=str(f)) for f in self.files],target='en'))
        self.assertEqual((len(r['groups']),r['total']),(2,4))
        self.assertFalse(r['suggestions'])
        key=r['rows'][0]['id']
        s.handle(dict(op='query',group=1))
        with self.assertRaises(ValueError):
            s.handle(dict(op='edit',id=key,text='oops',start='00:00:01,200',end='00:00:01,800'))

    def test_options_checked_before_output(self):
        for opts in (dict(audio_track=0),dict(audio_track=True),dict(captions='other')):
            with self.assertRaises(ValueError):e.run_job(self.files,'fix',False,**opts)
        self.assertFalse(list(self.dir.glob('*.修复.srt')))

class Speech(unittest.TestCase):
    def words(self,text,step=.31):
        return [SimpleNamespace(word=' '+s,start=i*step,end=i*step+step*.9) for i,s in enumerate(text.split())]
    def test_no_break_after_title_or_number(self):
        words=self.words('Dr. Brown paid $2.50 today. We left after lunch.')
        cuts=breaks.speech_groups(words)
        self.assertEqual([g[-1].word.strip() for g in cuts],['today.','lunch.'])
    def test_short_clause_pause_does_not_orphan_the_subject(self):
        words=[SimpleNamespace(word='最后一班火车,',start=4.32,end=5.88),
               SimpleNamespace(word='马上就要开了。',start=6.50,end=8.02)]
        self.assertEqual(breaks.speech_groups(words),[words])

    def test_pauses_length_and_content_conservation(self):
        words=self.words('This is an introduction, and we need to show how this works on a long recording with a few different examples and then we wrap up.')
        for w in words[6:]:w.start+=1.2;w.end+=1.2
        cuts=breaks.speech_groups(words)
        self.assertEqual([w for g in cuts for w in g],words)
        self.assertEqual(cuts[0][-1],words[5])
        self.assertTrue(all(g[-1].end-g[0].start<=6 for g in cuts))
    def test_xxl_metadata_requires_same_transcript_and_clock(self):
        segments={'segments':[{'words':[{'start':1.1,'end':1.9,'word':'Hi.'},{'start':2.1,'end':3.2,'word':' Hello.'}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'a.json'
            rows=[('1',A,'Hi. Hello.')]
            path.write_text(json.dumps(segments))
            from recognize import stamp
            split=breaks.xxl_rows(path,rows,stamp)
            self.assertEqual([s[2] for s in split],['Hi.','Hello.'])
            segments['segments'][0]['words'][0]['start']=0.1
            path.write_text(json.dumps(segments))
            self.assertIs(breaks.xxl_rows(path,rows,stamp),rows)
            path.write_text('{"segments":[]}')
            self.assertIs(breaks.xxl_rows(path,rows,stamp),rows)
            path.write_text('broken')
            self.assertIs(breaks.xxl_rows(path,rows,stamp),rows)

    def test_short_chinese_sentences_keep_words_and_short_lead_ins_together(self):
        for text in ('因为这件事，我错过了去市里参加比赛的机会。','那个来自美国的消防队长今天会来我们这里。',
                     '我在北京大学医学院的同事们都觉得不可思议。','我一直都知道你才是这个世界上最爱我的人。'):
            self.assertEqual(breaks.wrap_caption(text),text)
        text='我们还没找到丢失的行李，所以决定多留一天继续找。'
        self.assertEqual(breaks.wrap_caption(text),text.replace('，','，\n'))

    def test_smart_wrapping_respects_words_and_other_tracks(self):
        text='The first part of our show ends here, and now the questions begin.'
        wrapped=breaks.wrap_caption(text)
        self.assertIn('\n',wrapped)
        self.assertEqual(wrapped.replace('\n',' '),text)
        self.assertTrue(all(len(line)<=42 for line in wrapped.splitlines()))
        self.assertEqual(breaks.wrap_caption(text+'\n你好。'),text+'\n你好。')
        self.assertEqual(breaks.wrap_caption('<b>'+text+'</b>'),'<b>'+text+'</b>')
        zh='今天我们来讨论怎么处理录播视频，然后一起看看时间轴。'
        self.assertEqual(breaks.wrap_caption(zh).replace('\n',''),zh)
        self.assertIn('\n',breaks.wrap_caption(zh))
