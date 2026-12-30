import io,os,sys,unittest,tempfile,zipfile,json,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine,deploy,modelhub,story
from compare_asr import metrics, acceptable

class NewFlow(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d=Path(temp.name)
    def test_compare_rejects_early_speech_loss_and_padded_captions(self):
        rows=[(str(n),f'00:00:{n:02},000 --> 00:00:{n:02},600',f'Line {n}') for n in range(1,40)]
        self.assertFalse(acceptable(metrics(rows,rows[30:])))
        self.assertFalse(acceptable(metrics(rows,[('1','00:00:01,000 --> 00:00:39,600',' '.join(r[2] for r in rows))])))
        self.assertTrue(acceptable(metrics(rows,rows),True))
    def test_mixed_languages_select_only_confident_english(self):
        paths=[self.d/(str(i)+'.wav') for i in range(5)]
        for path,probe in zip(paths,['["en",0.92]','["ja",0.99]','["en",0.1]','{']):
            path.with_suffix('.probe').write_text(probe)
        self.assertEqual(engine.compat.english_inputs(paths,'auto'),paths[:1])
        self.assertEqual(engine.compat.english_inputs(paths,'en'),paths)
        self.assertFalse(engine.compat.english_inputs(paths,'ja'))
        self.assertIsNone(engine.compat.compatible_engine('large-v2',{},False))
        self.assertIsNone(engine.compat.compatible_engine('base',{},True))
        self.assertIsNone(engine.compat.compatible_engine('large-v2',{'external':{'large-v2':'a'}},True))
        with patch.dict(os.environ,SUBTALE_ASR='internal'):
            self.assertIsNone(engine.compat.compatible_engine('large-v2',{},True))
    def test_legacy_options_set_english_and_do_not_run_a_shell(self):
        wav=self.d/'A & B.wav'
        args=engine.compat.command('engine.exe','model',[wav],self.d)
        self.assertEqual((self.d/'english.txt').read_text(encoding='utf8').strip(),str(wav))
        self.assertIn('--standard',args)
        for key,want in [('--model','large-v2'),('--language','en'),('--vad_filter','True'),
                         ('--vad_threshold','0.55'),('--word_timestamps','True')]:
            self.assertEqual(args[args.index(key)+1],want)
    def test_regression_rejects_full_count_but_missing_tenth_of_dialogue(self):
        rows=[(str(n),f'00:00:{n:02},000 --> 00:00:{n:02},600',str(n)) for n in range(1,41)]
        same_count=rows[:10]+rows[:4]+rows[14:]
        self.assertFalse(acceptable(metrics(rows,same_count)))
    def test_detector_update_preserves_installed_whisper(self):
        marker=self.d/'lib/faster_whisper/transcribe.py'
        marker.parent.mkdir(parents=True)
        marker.write_text('current')
        wheel=self.d/'detector.whl'
        with zipfile.ZipFile(wheel,'w') as f:
            f.writestr('faster_whisper/transcribe.py','old')
            f.writestr('faster_whisper/vad.py','detector')
            f.writestr('faster_whisper/assets/silero_vad.onnx',b'weights')
            f.writestr('faster_whisper-0.10.1.dist-info/LICENSE','license')
        deploy.install_detector(wheel,self.d/'lib')
        self.assertEqual(marker.read_text(),'current')
        self.assertEqual((self.d/'lib/subkit_vad.py').read_text(),'detector')
        self.assertEqual((marker.parent/'assets/silero_vad.onnx').read_bytes(),b'weights')
    def test_naming_modes_keep_title_and_source(self):
        for src,mode,lang,bare,tag in [
            ('News.2024.mp4','zh','en','News.2024.srt','News.2024.zh.srt'),
            ('News.2024.mkv','en','ja','News.2024.srt','News.2024.ja.srt'),
            ('News.chi.srt','to-en','zh','News.srt','News.en.srt'),
            ('News.zh-Hant.srt','to-ko','zh','News.srt','News.ko.srt'),
            ('News.en.srt','zh','en','News.srt','News.zh.srt'),
            ('News.srt','zh','en','News.zh.srt','News.zh.srt'),
            ('News.srt','to-ja','zh','News.ja.srt','News.ja.srt'),
            ('News.en.srt','to-en','en','News.srt','News.en.srt'),
            ('News.mkv','en','../ja','News.srt','News.und.srt')]:
            with self.subTest(src=src):
                self.assertEqual(engine.output_path(self.d/src,mode,lang,'title'),self.d/bare)
                self.assertEqual(engine.output_path(self.d/src,mode,lang,'language'),self.d/tag)
        self.assertEqual(modelhub.detect_language(self.d/'News.chi.srt',[]),'zh')
        with patch.dict(os.environ,SUBTALE_UI='en'):
            for style in ['title','language']:
                self.assertEqual(engine.output_path(self.d/'News.zh.srt','fix','en',style).name,'News.zh.fixed.srt')
    def test_saved_job_respects_naming_and_cannot_overwrite_source(self):
        src=self.d/'车站.srt'
        src.write_text('1\n00:00:00,500 --> 00:00:03,000\n下一站见。\n',encoding='utf8')
        before=src.read_bytes()
        job=self.d/'job.json'
        job.write_text(json.dumps(dict(files=[str(src)],mode='zh',naming='title',memory=False)))
        def invoke():
            proc=subprocess.run([sys.executable,'-B','-X','utf8',str(Path(engine.__file__)),'--job',job],
                 capture_output=True,encoding='utf8',env=dict(os.environ,SUBTALE_DATA=str(self.d/'data')))
            self.assertEqual(proc.returncode,0,proc.stdout)
            return json.loads(proc.stdout.splitlines()[-1])
        self.assertEqual(invoke()['ok'],1)
        self.assertTrue((self.d/'车站.zh.srt').exists())
        self.assertEqual(invoke()['skip'],1)
        self.assertEqual(src.read_bytes(),before)
    def test_invalid_style_never_creates_a_path(self):
        with self.assertRaises(ValueError):engine.output_path(self.d/'a.mp4','zh','en','../local')
if __name__=='__main__':unittest.main()
