# SubTale

[简体中文](README.zh-CN.md) · [User guide](docs/guide.md) · [Changelog](CHANGELOG.md) · [Build from source](docs/build.md)

Create subtitles from video or audio, or translate SRT, VTT and ASS files. Drop in `Harbor.mkv`, pick a language and click **Start**. SubTale saves `Harbor.srt` next to the video.

**[Download SubTale 1.1.1 for Windows x64](https://github.com/red-wind/SubTale/releases/download/v1.1.1/SubTale-win-x64.zip)** · [SHA-256](https://github.com/red-wind/SubTale/releases/download/v1.1.1/SubTale-win-x64.zip.sha256) · [Release notes](https://github.com/red-wind/SubTale/releases/tag/v1.1.1)

![SubTale on Windows with the Transcribe and Translate switches enabled](images/main.png)

## Windows 10 and 11 · 64-bit

Extract the entire ZIP to a folder you can write to and open **SubTale.exe**. Drop in a file and select **Start**. If anything is missing, SubTale shows the download size first. If you already have subtitles, drop them into an empty queue to skip the speech model.

Already have models? Choose **Use local models** or put complete Whisper folders in `models/whisper` and compatible GGUF files in `models/translation`. Change the download folder under **Settings → Models**. Allow about 15 GB for Best quality, plus 5.78 GB if you add Index-Translate 9B.

## Transcribe or translate?

| What you have | What you want | Switches |
| --- | --- | --- |
| Video or audio | Subtitles in the spoken language | **Transcribe** only |
| Video or audio | Translated subtitles | **Transcribe** and **Translate** |
| SRT, VTT or ASS | A translation with the original timing | **Translate** only |

Select a file and choose **Try a sample** to check a few lines before starting. The preview leaves your files untouched.

SubTale picks an audio track and checks for matching subtitles beside the video or in an embedded text track. To transcribe a specific track, choose its number under **Settings → General → Audio and transcription**. Text burned into the picture and image-based subtitles require a separate OCR tool.

Choose English, Simplified Chinese, Traditional Chinese, Japanese or Korean. For bilingual subtitles, open **Settings → General → Subtitle layout** and place the original above or below the translation. You can also add a second translation.

## When subtitles drift

Put `Harbor.mkv` and `Harbor.srt` in the same folder. Select **Repair subtitles** and drag `Harbor.srt` into the queue. Turn on **Align to audio**, then select **Start**. SubTale saves a separate copy if it can match the dialogue reliably.

## Proofreading

After a batch finishes, select **Proofread** above the file list. To review existing subtitles, drop the subtitle files into an empty queue first, then select **Proofread**.

Compare names across episodes, replay a line or adjust its timing. Select **Line breaks** to preview the new layout. Choose **Save copies** to save `Harbor.reviewed.srt` beside the original.

## Working through a season

You can drop more files into the queue while a batch is running. SubTale finishes the current group first. The default is five files per group. Change it under **Settings → General**.

If a name has several possible spellings, set the one you prefer under **Series & names** before translating the next episode.

SubTale skips files that already have matching subtitles. To keep another version, turn on **Add language code** under **Subtitle filenames**. For example, an English translation of `Harbor.mkv` becomes `Harbor.en.srt`.

If a batch stops halfway, reopen SubTale and choose **Restore queue**. Check the files and settings, then select **Start**.

Transcription and translation run on your computer. Logs may contain filenames and paths. Check for private details before posting a screenshot.

## License

SubTale's original code is licensed under the [GNU General Public License, version 3 only](LICENSE) (GPL-3.0-only). See [Third-party components](THIRD_PARTY.md) for Python, runtime downloads and model weights.

When reporting a bug, include the app version and the steps to reproduce it. For a timing issue, keep the timestamps and replace the dialogue with a few made-up lines. Remove private paths from logs before sharing them.
