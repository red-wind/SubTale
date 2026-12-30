"""Contracts at the GUI job boundary. Use fake media readers only at the external engine boundary."""
import contextlib, io, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine as e

class Jobs(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.events=[]
        self.calls=[]
        self.lines=[('5','00:00:00,000 --> 00:00:03,000','Please come home.'),
                    ('8','00:00:04,000 --> 00:00:07,000','Your tea is ready.')]
        self.src=self.root/'A.en.srt'
        e.save(self.src,self.lines,False)
        self.inputs=[]
        def patcher(obj,name,val):
            p=patch.object(obj,name,val)
            p.start()
            self.addCleanup(p.stop)
        patcher(e,'DATA',self.root/'data')
        patcher(e,'send',lambda **kw:self.events.append(kw))
        hardware=e.hub.hardware('RTX,8.9,12282')
        patcher(e.hub,'hardware',lambda:hardware)
        patcher(e.hub,'ready',lambda *args:True)
        patcher(e,'align_audio',lambda s,w:w.write_bytes(b'test'))
        patcher(e,'recognize_batch',self.asr)
        patcher(e,'translator',self.server)
        patcher(e,'translate',self.translate)
        self.active=False
        self.broken=False
    @contextlib.contextmanager
    def server(self,*args):
        self.active=True
        self.calls.append('load')
        try:yield 'local'
        finally:self.active=False
    def asr(self,wavs,work,language,report,progress):
        self.assertFalse(self.active,'translator still holds the GPU during ASR')
        self.calls.append('asr'+str(len(wavs)))
        for wav in wavs:
            report('Starting to process: '+wav.stem)
            report('27% | 27/100')
            e.save(wav.with_suffix('.srt'),self.lines,False)
            wav.with_suffix('.lang').write_text('en')
    def translate(self,rows,url,progress,name,guide,lang,key,target):
        self.calls.append(name+' '+target)
        self.inputs.append(rows[0][2])
        progress.update('Translation','sample',.5)
        if self.broken and target=='ja':raise ValueError('translation error')
        vals={'zh':['请回家。','茶好了。'],'ja':['帰ってきて。','お茶が入りました。']}
        return [(n,t,vals[target][i]) for i,(n,t,_) in enumerate(rows)]
    def job(self,files,**kw):
        job=self.root/'gui.json'
        job.write_text(json.dumps(dict(files=list(map(str,files)),mode='zh',memory=False,naming='language',**kw)),encoding='utf8')
        with patch.object(sys,'argv',['engine.py','--job',str(job)]):return e.main()
    def test_each_output_loads_its_own_recommended_model(self):
        started=[]
        @contextlib.contextmanager
        def observe(work,progress,key):
            started.append(key)
            yield key
        def translate(rows,url,progress,name,guide,lang,key,target):
            self.assertEqual(url,key)
            return self.translate(rows,url,progress,name,guide,lang,key,target)
        with patch.object(e,'translator',observe),patch.object(e,'translate',translate):
            self.assertEqual(self.job([self.src],extra='ja'),0)
        self.assertEqual(started,['index9','hy7'])
        rows=e.read_srt(self.root/'A.zh+ja.srt')
        self.assertEqual([t for _,t,_ in rows],[t for _,t,_ in self.lines])
        self.assertEqual(rows[0][2],'请回家。\n帰ってきて。')

    def test_interrupt_in_second_movie_keeps_first_transcript(self):
        clips=self.videos(2)
        def stop(wavs,work,language,report,progress):
            self.asr(wavs[:1],work,language,report,progress)
            report('Starting to process: '+wavs[1].stem)
            raise KeyboardInterrupt()
        with patch.object(e,'recognize_batch',stop),self.assertRaises(KeyboardInterrupt):
            self.job(clips,options={'resume':True})
        self.assertEqual(len(list((e.DATA/'resume').glob('*-speech.json'))),1)
        self.calls.clear()
        self.assertEqual(self.job(clips,options={'resume':True}),0)
        self.assertEqual(self.calls[0],'asr1')
        self.assertFalse(list((e.DATA/'resume').glob('*.json')))
        for clip in clips:self.assertTrue(clip.with_suffix('.zh.srt').exists())
    def test_resume_waits_for_the_final_opening_instead_of_caching_raw_xxl(self):
        clip=self.videos(1)[0]
        reply=('1','00:01:08,500 --> 00:01:10,500','Very.')
        def late(wavs,work,language,report,progress):
            wav=wavs[0]
            report('Starting to process: '+wav.stem)
            (work/'xxl').mkdir()
            e.save(work/'xxl'/wav.with_suffix('.srt').name,[reply],False)
            report('100% | done')
            e.save(wav.with_suffix('.srt'),[('1','00:00:42,516 --> 00:00:43,796','Morning.'),
                                         ('2',*reply[1:])],False)
            wav.with_suffix('.lang').write_text('en')
        with patch.object(e,'recognize_batch',late),patch.object(e,'translate',side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.job([clip],options={'resume':True})
        self.assertEqual(self.job([clip],options={'resume':True}),0)
        rows=e.read_srt(clip.with_suffix('.zh.srt'))
        self.assertEqual([t for _,t,_ in rows],['00:00:42,516 --> 00:00:43,796',reply[1]])

    def test_movie_original_with_same_name_is_preserved(self):
        clip=self.videos(1)[0]
        src=clip.with_suffix('.srt')
        e.save(src,self.lines,False)
        old=src.read_bytes()
        opts=dict(auto_audio=True,use_tracks=True)
        self.assertEqual(e.run_job([str(clip)],'zh',False,naming='title',options=opts),0)
        self.assertEqual(src.read_bytes(),old)
        self.assertEqual([x['result'] for x in self.events if 'result' in x],['skip'])
        self.assertEqual(e.run_job([str(src)],'zh',False,naming='title',options=opts),0)
        self.assertEqual(src.read_bytes(),old)
        self.assertTrue(clip.with_suffix('.zh.srt').exists())
    def videos(self,count):
        files=[self.root/('Movie '+str(i)+'.mp4') for i in range(count)]
        for p in files:p.touch()
        return files
    def test_bounded_groups_finish_before_the_next_extraction(self):
        files=self.videos(5)
        self.assertEqual(self.job(files,batch_size=2),0)
        self.assertEqual(self.calls,['asr2','load','Movie 0 zh','Movie 1 zh','asr2','load','Movie 2 zh','Movie 3 zh','asr1','load','Movie 4 zh'])
        self.assertEqual([x['done'] for x in self.events if 'result' in x],[1,2,3,4,5])
        self.assertEqual(self.events[-1]['ok'],5)
    def test_default_chunk_five_and_results_keep_queue_indices(self):
        self.assertEqual(self.job(self.videos(6)),0)
        self.assertEqual(self.calls[0],'asr5')
        self.assertEqual([x.get('queue_index') for x in self.events if 'result' in x],list(range(6)))
    def live(self,files,size,replies):
        job=self.root/'live.json'
        job.write_text(json.dumps(dict(files=list(map(str,files)),mode='zh',memory=False,naming='language',
                                       batch_size=size,live=True)),encoding='utf8')
        stream=io.StringIO(''.join(json.dumps(list(map(str,paths)))+'\n' for paths in replies))
        with patch.object(sys,'argv',['engine.py','--job',str(job)]),patch.object(sys,'stdin',stream):
            return e.main()
    def test_appended_transcripts_resolve_the_suffix_after_language_detection(self):
        clip=self.videos(1)[0]
        second=clip.with_suffix('.mkv')
        second.touch()
        def detect(wavs,*args):
            self.asr(wavs,*args)
            if self.calls.count('asr1')==2:wavs[0].with_suffix('.lang').write_text('ja')
        stream=io.StringIO(json.dumps([str(second)])+'\n[]\n')
        with patch.object(sys,'stdin',stream),patch.object(e,'recognize_batch',detect):
            self.assertEqual(e.run_job([clip],'en',False,naming='language',live=True),0)
        self.assertEqual([r['result'] for r in self.events if 'result' in r],['ok','ok'])
        for lang in ('en','ja'):self.assertTrue(clip.with_suffix('.'+lang+'.srt').is_file())

    def test_failed_transcription_does_not_reserve_an_english_filename(self):
        missing=self.root/'Clip.mp4'
        other=missing.with_suffix('.mkv')
        other.touch()
        self.assertEqual(e.run_job([missing,other],'en',False,naming='language'),1)
        self.assertEqual([r['result'] for r in self.events if 'result' in r],['error','ok'])
        self.assertTrue(other.with_suffix('.en.srt').is_file())

    def test_append_at_last_partial_group_is_a_new_group(self):
        clips=self.videos(4)
        self.assertEqual(self.live(clips[:1],2,[clips[1:],[],[]]),0)
        self.assertEqual(self.calls,['asr1','load','Movie 0 zh','asr2','load','Movie 1 zh','Movie 2 zh','asr1','load','Movie 3 zh'])
        results=[(r['queue_index'],r['done'],r['total']) for r in self.events if 'result' in r]
        self.assertEqual(results,[(0,1,1),(1,2,4),(2,3,4),(3,4,4)])
        self.assertEqual(self.events[-1]['ok'],4)
        self.assertTrue(all(p.with_suffix('.zh.srt').exists() for p in clips))
    def test_append_fills_future_groups_but_never_reopens_completed_ones(self):
        clips=self.videos(5)
        self.live(clips[:3],2,[[clips[3]],[clips[4]],[]])
        self.assertEqual([s for s in self.calls if s.startswith('asr')],['asr2','asr2','asr1'])
        self.assertEqual([r['queue_index'] for r in self.events if 'result' in r],list(range(5)))
    def test_subtitle_queue_keeps_translator_warm_and_skips_aliases(self):
        second=self.root/'第二集.en.srt'
        e.save(second,self.lines,False)
        self.live([self.src],5,[[self.src,second],[]])
        self.assertTrue((self.root/'第二集.zh.srt').is_file())
        self.assertEqual(self.calls.count('load'),1)
        self.assertEqual([r['queue_index'] for r in self.events if 'result' in r],[0,1,2])
        self.assertEqual(self.events[-1]['skip'],1)
    def test_late_output_conflict_does_not_overwrite_completed_file(self):
        clips=self.videos(1)
        other=clips[0].with_suffix('.mkv')
        other.touch()
        self.live(clips,5,[[other],[]])
        self.assertEqual([r['result'] for r in self.events if 'result' in r],['ok','skip'])
        self.assertEqual(self.calls,['asr1','load','Movie 0 zh'])
    def test_queue_state_survives_duplicate_names_and_group_offsets(self):
        files=[self.root/d/'same.mp4' for d in ('a','b')]
        for f in files:f.parent.mkdir();f.touch()
        self.assertEqual(self.job(files,batch_size=1),0)
        for i in range(2):
            steps=[x for x in self.events if x.get('queue_index')==i]
            self.assertTrue(any(x.get('phase')=='asr' and x['asr']['fraction']==.27 for x in steps))
            self.assertTrue(any(x.get('phase')=='extracted' for x in steps))
            self.assertTrue(any(x.get('phase')=='translate' and x['translation']['fraction']==.5 for x in steps))
            self.assertEqual(steps[-1]['result'],'ok')
    def test_merged_languages_reuse_original_and_preserve_ids(self):
        self.assertEqual(self.job([self.src],original='last',extra='ja'),0)
        self.assertEqual(self.inputs,['Please come home.','Please come home.'])
        dest=self.root/'A.zh+ja+orig.srt'
        self.assertTrue(dest.is_file())
        got=e.read_srt(dest)
        self.assertEqual([r[:2] for r in got],[r[:2] for r in self.lines])
        self.assertEqual(got[0][2],'请回家。\n帰ってきて。\nPlease come home.')
        self.assertEqual(e.read_srt(self.src),self.lines)
        self.assertEqual(self.events[-1]['ok'],1)
    def test_bilingual_source_first_does_not_repeat_matching_source_language(self):
        self.assertEqual(self.job([self.src],original='first',extra='en'),0)
        dest=self.root/'A.orig+zh+en.srt'
        self.assertTrue(dest.is_file())
        self.assertEqual(e.read_srt(dest)[0][2],'Please come home.\n请回家。')
        self.assertEqual(self.inputs,['Please come home.'])
    def test_second_translation_failure_never_publishes_half_a_file(self):
        self.broken=True
        self.assertEqual(self.job([self.src],original='last',extra='ja'),1)
        self.assertEqual(list(self.root.glob('*.srt')),[self.src])
    def test_ordering_checks_the_parent_once_not_every_network_file(self):
        # One resolved directory is enough to sort a TV season without opening 10000 files.
        memory=e.story.Memory(self.root/'ordered')
        files=[self.root/('North S01E%02d.mp4'%i) for i in range(16,0,-1)]
        resolver=Path.resolve
        resolved=[]
        def resolve(path,*args,**kw):
            resolved.append(path)
            return resolver(path,*args,**kw)
        with patch.object(Path,'resolve',resolve):
            self.assertEqual(memory.ordered(files,'zh'),list(reversed(files)))
        self.assertLessEqual(len(resolved),1)
    def test_output_mismatch_never_shifts_second_language_to_a_different_cue(self):
        with self.assertRaises(ValueError):
            e.merge_tracks(self.lines,[self.lines,self.lines[::-1]])
    def test_default_preserves_monolingual_output_and_group_totals(self):
        files=self.videos(6)
        self.assertEqual(self.job(files),0)
        self.assertEqual(e.read_srt(self.root/'Movie 5.zh.srt')[0][2],'请回家。')
        self.assertEqual([x['total'] for x in self.events if 'result' in x],[6]*6)
    def test_srt_only_keeps_translator_loaded_across_groups(self):
        b=self.root/'B.en.srt'
        e.save(b,self.lines,False)
        self.assertEqual(self.job([self.src,b],batch_size=1),0)
        self.assertEqual(self.calls.count('load'),1)
    def test_no_cross_group_overwrite(self):
        a=self.root/'A.mp4';a.touch()
        self.assertEqual(self.job([a,self.src],batch_size=1),1)
        self.assertEqual(self.events[-1]['error'],2)
        self.assertFalse((self.root/'A.zh.srt').exists())
    def test_reject_bad_options_before_any_writes(self):
        for options in [dict(batch_size=0),dict(batch_size=-1),dict(batch_size=True),dict(original='bad'),dict(extra='x')]:
            with self.assertRaises(ValueError):self.job([self.src],**options)
    def test_large_list_never_creates_more_than_one_group_of_wav_files(self):
        seen=[]
        def align(src,wav):
            wav.write_bytes(b'wave')
            seen.append(len(list(wav.parent.glob('*.wav'))))
        with patch.object(e,'align_audio',align):
            self.assertEqual(self.job(self.videos(11),batch_size=3),0)
        self.assertEqual(max(seen),3)
