# Changelog

[Home](README.md) · [简体中文](CHANGELOG.zh-CN.md)

## [1.1.1](https://github.com/red-wind/SubTale/releases/tag/v1.1.1)

- Publish the source under GPL-3.0-only. The Windows ZIP includes the license and third-party notices.
- When Faster-Whisper-XXL misses English dialogue at the start of a video, SubTale checks the gap and transcribes it separately. Later subtitles keep their timing.
- Saving model settings skips files already verified and unchanged. Download progress appears only during a transfer. Choose **Verify files** to run a fresh check.
- Open Languages & models from the queue to choose the source and up to two translation languages. Model suggestions and download size update as you choose.
- Choosing the second translation as the first now swaps their order. Returning to the queue through General now shows the current models.
- Choose Fast, Balanced or Best quality in Models, or let SubTale choose based on available models and video memory.
- Set a translator for a specific language pair. When you request two translations, SubTale selects a model for each.
- Link Index-Translate 9B from another folder or download it from the model library.

## 1.1.0

- Add files or folders during transcription or translation. The current group finishes first.
- When transcribing with language codes in filenames, videos with the same title can now produce separate subtitles for different languages.
- When stray numbering appears in a translation, SubTale tries to retranslate just the affected lines first. The time estimate uses newly translated lines.
- Short Chinese sentences stay together more often. In **Proofread → Line breaks**, you can preview joining a short sentence that was split at a comma.
- Reading speed now accounts for both lines of a wrapped sentence. Labeled bilingual subtitles are checked separately in **Proofread**.

## 1.1 Preview 3

- Try a short sample before starting a batch. Restore unfinished work after closing the app.
- Open and save SRT, VTT and ASS files. Existing subtitles can be aligned to matching audio and saved as a copy.
- Choose audio automatically and reuse matching text tracks. You can also recheck unclear speech or label speakers by number.
- Check names across episodes and flag possible changes to amounts, negation and who did what.
- Watch one folder for new recordings while SubTale is open. Original files stay in place.

## 1.1 Preview 2

- Extract the ZIP and run `SubTale.exe`. Model settings and episode names are available immediately.
- Downloads follow the selected steps. Pause and resume from the main window. A folder of compatible models can be reused across copies.
- Desktop and Send to shortcuts are optional. To move the app, close it and copy the whole folder.

## 1.1 Preview 1

- Smart breaks use word timings for speech and keep existing SRT timestamps intact.
- Proofread groups episodes by title. Review name variants, replay a clip, transcribe or translate it again, and undo edits before saving copies.
- General settings include audio track selection and a local setup check. Long paths no longer interrupt the filename preview.

## 0.8.2

- New installations use `SubTale.exe`. When you upgrade an earlier installation, the old shortcuts still work.
- The Windows build script can fetch and verify the embedded Python runtime. It writes the installer and its SHA-256 checksum to `dist`.

## 0.8.1

- **History** shows one result per file. Pick a date and time to open an earlier job.
- Cues with the same issue appear together. If two lines flash by too quickly, you’ll see both cue numbers in one place.
- A successful retry counts as a saved file. **View log** shows the individual attempts and error messages.
- You can still open logs from earlier versions. The original files stay intact.

## 0.8.0

- Files are saved in groups of five by default. Choose a group size from 1 to 100.
- Each queue entry shows its progress. Fixed an issue that left files on mapped drives marked as waiting.
- One SRT can contain the original dialogue and up to two translations.
- Run `Upgrade.cmd` from a newer installer to update the app and keep your models and settings.
