"""Exercise the real FFmpeg filter. No media, speech models or network required."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile, unittest, wave
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import engine

FFMPEG=os.environ.get('SUBTALE_TEST_FFMPEG') or shutil.which('ffmpeg')

@unittest.skipUnless(FFMPEG,'Set SUBTALE_TEST_FFMPEG to an existing local FFmpeg executable')
class ClockTest(unittest.TestCase):
    def test_sparse_audio_with_missing_packets(self):
        # Three timestamp gaps accumulate to ~22 s at the last marker, 24:39.
        marks=[2,19,62,627,1211,1479]
        beeps='+'.join('between(t,%s,%s)'%(t,t+.4) for t in marks)
        gaps='+'.join('between(t,%s,%s)'%pair for pair in [(35,39),(330,338),(780,790)])
        def pulses(path):
            with wave.open(str(path),'rb') as f:
                times=[];on=False
                while frame:=f.readframes(160):
                    active=any(frame)
                    if active and not on:times.append((f.tell()-len(frame)//2)/16000)
                    on=active
                return times
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            mkv=base/'gaps.mkv'
            def ff(*args):
                subprocess.run([FFMPEG,'-hide_banner','-nostdin','-v','error',*args],check=True,timeout=90)
            ff('-f','lavfi','-i',f"aevalsrc='0.7*({beeps})':s=16000:d=1500",'-af',f"aselect='not({gaps})'",'-c:a','pcm_s16le',mkv)
            raw=base/'raw.wav'
            ff('-i',mkv,'-map','0:a:0','-c:a','pcm_s16le',raw)
            aligned=base/'aligned.wav'
            with patch.object(engine,'ffmpeg',return_value=FFMPEG):
                engine.align_audio(mkv,aligned)
            a,b=pulses(raw),pulses(aligned)
            self.assertEqual((len(a),len(b)),(len(marks),len(marks)))
            self.assertAlmostEqual(a[0],marks[0],delta=.02)
            self.assertAlmostEqual(marks[-1]-a[-1],22,delta=.18)
            for actual,expected in zip(b,marks):
                self.assertAlmostEqual(actual,expected,delta=.02)
            print('Clock markers / seconds:',marks,'uncorrected:',a,'aligned:',b)
