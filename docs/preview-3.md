# SubTale 1.1 Preview 3 · Windows x64

Unpack the complete archive in a new folder and open `SubTale.exe`. This version adds program modules. Use the full archive when moving from an earlier preview. To reuse local models, link the existing folder in Settings → Models. Keep models, history and personal settings out of shared archives.

## Workflow

- Drop media or subtitles and choose **Try a sample** to preview a few lines without saving. Full translations have more dialogue for context.
- Existing outputs are skipped. For a single video, use **Translate existing** to translate the matching subtitle and check the new filename before starting.
- SubTale selects audio automatically and prefers existing text with a matching language and sufficient coverage. Selecting a track number forces transcription.
- To fix drift, keep the video and subtitle file in the same folder with the same base name. Select **Repair subtitles** and drag the subtitle file into the queue. Turn on **Align to audio**, then select **Start**. SubTale skips uncertain matches.
- Translation uses scene context and series names. Proofreading flags some potential errors in amounts, negation and speaker roles. Short phrases can still be misread.
- Restore an interrupted queue when you reopen the app. Completed transcripts and groups of translated cues can be reused. An interrupted transcription starts over for that file.
- Settings include SRT, VTT and ASS, optional rechecking of unclear speech, speaker labels and folder watching. Only new media in the selected folder is processed while the app is open. Speaker numbers reset in each file. Short or overlapping lines may be missed. Complex styling can be lost during conversion.

## Checking timing

From the repository root, set `SUBTALE_TEST_FFMPEG` to an existing FFmpeg executable and run `python -B -X utf8 -m unittest discover -s src/tests -p test_audio_clock.py`. The test places pulses at 2, 19, 62, 627, 1211 and 1479 seconds. It removes three groups of audio packets without closing the timestamp gaps. The last uncorrected pulse arrives about 22 seconds early. All six aligned pulses should be within 20 ms of their planned times.

Run `src/tests/compare_asr.py` with `--desktop --exact`, `--app`, `--batch` and `--media` to compare default desktop transcription against the batch tool. Allow temporary space for a copy of the media and extracted audio. This checks agreement between implementations. Recognition boundaries can still differ from the actual speech.

[User guide](guide.md)
