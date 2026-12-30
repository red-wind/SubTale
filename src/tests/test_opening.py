import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import engine
import recognize


class Opening(unittest.TestCase):
    original = [('1', '00:01:08,500 --> 00:01:10,500', 'Very.'),
                ('2', '00:02:12,000 --> 00:02:13,500', 'Thank you.')]
    speech = [(42.976, 44.1), (44.4, 45.5), (66.9, 68.2), (68.7, 69.6)]
    retry = [('1', '00:00:00,540 --> 00:00:02,020', 'Good morning.'),
             ('2', '00:00:02,200 --> 00:00:03,500', 'Sleep well?'),
             ('3', '00:00:10,000 --> 00:00:13,000', 'Noise in the gap.'),
             ('4', '00:00:24,600 --> 00:00:26,140', 'How hungry are you?'),
             ('5', '00:00:26,500 --> 00:00:27,000', 'Very.')]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def process(self, intervals, retry, count=1):
        wavs = [self.folder / f'audio-{i}.wav' for i in range(count)]
        for wav in wavs:
            with wave.open(str(wav), 'wb') as f:
                f.setparams((1, 2, 16000, 0, 'NONE', ''))
                f.writeframes(bytes(16000 * 2 * 70))
        def worker(cmd, log, on_line=None):
            if cmd[0] == 'xxl':
                for wav in wavs:
                    engine.save(log.parent / wav.with_suffix('.srt').name, self.original, False)
                return
            files = json.loads(next(Path(a) for a in cmd if str(a).endswith('.json')).read_bytes())
            if retry is None:
                self.fail('Opening with no clear dialogue was sent to Whisper')
            if not retry:
                raise RuntimeError('Worker failed')
            self.assertEqual(len(files), count)
            for path in files:
                with wave.open(path, 'rb') as stream:
                    self.assertEqual(stream.getnframes(), 424384)
                engine.save(Path(path).with_suffix('.srt'), retry, False)
        progress = Mock(prefs={}, smart=True)
        with patch.object(engine.compat, 'compatible_engine', return_value=('xxl', 'models')), \
             patch.object(recognize, 'speech_intervals', return_value=intervals), \
             patch.object(engine, 'run', side_effect=worker):
            engine.try_compatible(wavs, self.folder, 'en', lambda line: None, progress,
                                  self.folder, 'large-v2', True)
        return [engine.read_srt(wav.with_suffix('.srt')) for wav in wavs]

    def test_batch_inserts_only_supported_dialogue_before_the_first_existing_cue(self):
        out = self.process(self.speech, self.retry, count=2)
        for rows in out:
            self.assertEqual(rows[:3], [
                ('1', '00:00:42,516 --> 00:00:43,996', 'Good morning.'),
                ('2', '00:00:44,176 --> 00:00:45,476', 'Sleep well?'),
                ('3', '00:01:06,576 --> 00:01:08,116', 'How hungry are you?')])
            self.assertEqual(rows[3:], [('4', *self.original[0][1:]), ('5', *self.original[1][1:])])

    def test_silence_and_one_brief_sound_do_not_trigger_a_retry(self):
        self.assertEqual(self.process([(5, 5.5), (68.45, 69.7)], None), [self.original])

    def test_failed_retry_keeps_original_cues(self):
        self.assertEqual(self.process(self.speech, []), [self.original])

    def test_repeated_text_alone_is_not_a_conversation(self):
        repeated = [(n, when, 'Thanks for watching.') for n, when, _ in self.retry]
        self.assertEqual(self.process(self.speech, repeated), [self.original])
