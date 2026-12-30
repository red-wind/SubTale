"""Check word timings against short speech intervals inside an ASR segment."""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import recognize


def words(*timings):
    return [SimpleNamespace(start=a, end=b, word=' '+text) for a, b, text in timings]


class Pauses(unittest.TestCase):
    def test_short_turns_use_only_free_time_without_moving_the_reply(self):
        cues=[(1,1.06,'Oh.'),(1.44,2.04,'What?'),(3.6,3.7,'No.')]
        raw=recognize.format_srt(cues,3.8,False)
        self.assertIn('00:00:01,000 --> 00:00:01,060',raw)
        smart=recognize.format_srt(cues,3.8,True)
        self.assertIn('00:00:01,000 --> 00:00:01,360',smart)
        self.assertIn('00:00:01,440 --> 00:00:02,340',smart)
        self.assertIn('00:00:03,600 --> 00:00:03,800',smart)

    def test_no_space_between_speakers_keeps_the_existing_cut(self):
        cues=[(1,1.25,'Go!'),(1.27,3,'I will.')]
        self.assertEqual(recognize.format_srt(cues,3,True),recognize.format_srt(cues,3,False))

    def test_initial_prompt_contains_no_dialogue_for_whisper_to_repeat(self):
        model=Mock()
        model.transcribe.return_value=([],SimpleNamespace(language='en'))
        timing=SimpleNamespace(restore_speech_timestamps=lambda segments,*args:segments)
        with patch.dict(sys.modules, {'faster_whisper.transcribe':timing}), \
             patch.object(recognize,'speech_audio',return_value=([],[{}],1)):
            recognize.transcribe(model,Path('example.wav'),'en',False)
        prompt=model.transcribe.call_args.kwargs.get('initial_prompt') or ''
        self.assertFalse(any(c.isalpha() for c in prompt))

    def groups(self, tokens, speech):
        with patch.object(recognize, 'speech_intervals', return_value=speech):
            return recognize.smart_groups(Path('sample.wav'), tokens)

    def test_utterances_can_share_a_whisper_segment_without_punctuation(self):
        tokens=words((1,1.4,'Everything'), (1.4,1.75,'okay'), (1.75,2.59,'you'),
                     (2.59,3.05,'sure'), (3.05,4.39,'yes'), (4.39,4.85,'absolutely'))
        cuts=self.groups(tokens, [(1,1.83), (2.54,3.12), (4.22,4.92)])
        self.assertEqual([[w.word.strip() for w in g] for g in cuts],
                         [['Everything','okay'], ['you','sure'], ['yes','absolutely']])
        self.assertGreaterEqual(cuts[-1][0].start, 4.0)
        self.assertEqual([g[-1].end for g in cuts], [1.75,3.05,4.85])

    def test_long_pause_inside_two_stretched_words(self):
        tokens=words((1.37,3.55,'Good'), (3.55,5.93,'Wait'), (5.93,6.15,'here.'),
                     (6.23,6.5,'See'),(6.5,7.1,'you.'))
        cuts=self.groups(tokens, [(3.31,3.67), (5.75,7.2)])
        self.assertEqual([len(g) for g in cuts],[1,2,2])
        self.assertGreater(cuts[0][0].start, 3.0)
        self.assertGreater(cuts[1][0].start - cuts[0][-1].end, 1.8)

    def test_slow_syllable_and_incomplete_evidence_do_not_create_turns(self):
        for intervals in ([], [(1,3.8)], [(1,2.1),(2.39,3.8)], [(2.91,3.8)]):
            tokens=words((1,1.5,'Very'),(1.5,3.15,'slow'),(3.15,3.8,'train.'))
            self.assertEqual(self.groups(tokens,intervals),[tokens])
            self.assertEqual(tokens[1].start,1.5)

    def test_regular_pace_needs_no_audio_pass(self):
        tokens=words((1,1.25,'One'),(1.25,1.68,'moment.'))
        with patch.object(recognize,'speech_intervals') as detect:
            self.assertEqual(recognize.smart_groups(Path('unused.wav'),tokens),[tokens])
        detect.assert_not_called()

    def test_conflicting_word_times_do_not_create_a_negative_duration(self):
        tokens=words((1,2.21,'Hello'),(2,2.81,'again'))
        self.groups(tokens,[(1.2,2.0),(2.76,3.0)])
        self.assertEqual(tokens[-1].start,2)

    def test_new_pauses_replace_the_previous_length_cut(self):
        tokens=words((1,1.6,'Everything'),(1.6,2,'okay'),(2,3.36,'yes'),(3.36,3.8,'fine'),
                     (3.8,4.78,'she'),(4.78,5,'has'),(5,5.25,'me'),(5.25,5.8,'repainting'),
                     (5.8,6.1,'the'),(6.1,6.48,'whole'),(6.48,6.9,'kitchen'),(6.9,7.4,'today'))
        cuts=self.groups(tokens,[(1.2,2.07),(3.17,3.88),(4.63,7.43)])
        self.assertEqual([len(g) for g in cuts],[2,2,8])
