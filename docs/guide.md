# SubTale for Windows

[Home](../README.md) · [简体中文](guide.zh-CN.md)

## Take SubTale to another computer

Extract the whole archive and open **SubTale.exe**. Add files to see which components your task needs. Choose **Download** to prepare them or select **Start**. You can pause downloads and resume later. Reviewing text and line breaks works without models.

Keep models in the application folder to move them with the app. For example, put a complete speech model under `models/whisper/large-v2` and a supported GGUF file under `models/translation`. For a shared folder, use **Settings → Models → Change folder**. Files in the previous location stay there. To link one model from another program, use **Model library & custom models**. Use **Save without downloading** to defer any missing model until a task needs it.

Quit SubTale before copying the whole folder. A different GPU may require additional components. Check linked paths on the other computer. Desktop and Send to shortcuts are optional under **Settings → General**.

## English subtitles with the original Chinese underneath

Drop in a Chinese film, turn on **Transcribe** and **Translate**, then choose **English**. Under **Settings → General → Subtitle layout**, set **Original dialogue** to **Original last**. Go back to the queue and select **Start**.

You’ll see the English translation above the Chinese dialogue.

```srt
1
00:00:01,000 --> 00:00:03,000
The last train is about to leave.
末班车快开了。
```

For an English film with Chinese subtitles, switch the target to Simplified or Traditional Chinese. Choose **Translation only** to hide the original.

## Translate an SRT you already have

Drop a UTF-8 SRT, VTT or ASS file into an empty queue and turn on **Translate** only. The original numbers and timestamps stay in place. SubTale looks at filename tags such as `.en` and `.ja` when identifying the language. If a file is tagged incorrectly, open **Languages & models**, set **Source language** and select **Save changes**. After this batch, switch back to automatic detection and save again.

## Keep the same name across seasons

In the main window, turn on **Translate** and choose the target language. Select the episodes and open **Series & names**. If the seasons live in separate folders, group the files under one collection. Pick the title, enter the original name and preferred spelling, then choose **Save name**.

For example, if a character is called “Xiao Ming” in one episode and “Xiaoming” in the next, enter the spelling you prefer. It will apply to future translations. Choose **Proofread** to update episodes you have already saved.

## Adding files while a batch runs

Drop more files or folders into the queue while SubTale is transcribing or translating. They go to the end of the queue and use the current settings. For example, if the group size is five and the last two episodes are already in progress, dropping in three more starts a new group once the first two have been saved.

With **Transcribe** only and **Add language code** selected, SubTale checks the spoken language before deciding the filename. Two videos with the same title can produce `Harbor.en.srt` and `Harbor.ja.srt` in the same folder. If both use the same language, rename one video first to avoid a conflict.

## Line breaks and timing

**Smart breaks** is on by default under **Settings → General**. During transcription, SubTale uses word timings, pauses and punctuation to split long stretches of speech. When wrapping existing subtitles, it keeps cue numbers and times intact. Short Chinese sentences usually fit on one line. Longer ones can break at punctuation or a new clause. Your player may also wrap text to fit the window.

To join a short Chinese sentence that already breaks at a comma, open **Proofread → Line breaks**. Check the previews, choose **Apply to selected**, then **Save copies**. The original file stays intact.

## Choosing an audio track

If you hear a dub or a commentary track, open **Settings → General → Audio and transcription** and change the track number. Track 1 is the first audio stream. The choice applies to the whole batch. If transcription fails, select **Check files** at the bottom of the same page.

## Proofread a season

Drop the SRT files into an empty queue or wait for a batch to finish, then choose Proofread above the file list. Select a few episodes first to limit the scope. Choose the title and select Flagged to check brief or overlapping lines and inconsistent names. Select Line breaks to preview new breaks in green, then choose Apply to selected.

For a character with two spellings, pick a pair under Name variants or enter both spellings next to Find and choose Preview. A pinned name takes priority. Otherwise SubTale suggests the spelling found in more episode records. Select matches with Ctrl or Shift, or select the current page of up to 250 lines. Bulk edits skip lines you already changed in this session. Save a preferred spelling under Series & names for future episodes.

Select a cue and choose Listen. If there is no unique matching file, use Link media. You can edit the start and end times. For a clip up to 30 seconds, choose Transcribe again, check the transcript, then use it or translate it into the first target language. For multilingual subtitles, select the line to replace in the lower box first. Choose Apply edit to keep the change.

Undo steps back through edits in this session. Save copies writes Harbor.reviewed.srt beside the original. Further copies get a number. The original and earlier exports stay intact. Unsaved edits and undo history are discarded when you leave the page.

## Find the files worth checking

Open **Settings → History** and pick the time of the job.

![History showing a short display time for cues 34 and 78 in episode two](../images/history.png)

In this example, the first two episodes have been saved. Check cues 34 and 78 in the second episode. The third already has a subtitle file. The fourth is missing. Put the fourth video back in its original folder, choose **Keep failed files only**, then **Start**.

Choose **Repair subtitles** and add the subtitle file. To adjust drifting subtitles, put the matching video beside it and enable **Align to audio**. A reliable match produces a new copy. Uncertain matches are skipped. Leave the option off to keep the existing times. To retry a translation, include a source file with matching cue numbers and times.

## Choose a model by language pair

Open **Languages & models** from the queue to choose the source language and up to two target languages. The suggested models and download size update with your choices. Save to update the queue and **Settings → General**. To swap the two translations, choose the second language as your first.

Start with **Automatic**. Use **Fast** for previews, **Balanced** for everyday viewing and **Best quality** for dialogue. Each output track gets its own model choice.

In **Settings → Models → Advanced**, choose English, Simplified Chinese and a model. This choice affects only that pair. Use **All targets** to set a default for English. A specific pair takes priority. Picking a fixed translator overrides all language rules.

The library shows file size, suggested video memory and installation status. To make Index-Translate 9B available for automatic selection, choose **Download only** or link your local file and leave translation on **Preset**. Check **History → View log** for the models used.

## Models and updates

- Open **Settings → Models → Model library & custom models** to link a single GGUF chat model or a complete Faster Whisper folder. Relink the files if you move them.
- Try the Fast preset if you run short of graphics memory. For a queue of long films, reducing **Files per group** to one or two saves temporary disk space.
- To update a portable copy, close the app, back up `data` and `model-sources.json`, then extract the new archive over the old one. Keep `models`, `data` and `runtime`. When moving from an installer release, extract into a new folder and link the old models first.

For troubleshooting, open **History → View log**. Share only the lines around the error. Remove names, filenames, paths and network addresses first.

## Preview a few lines

Select a file and choose Try a sample. The preview uses up to 12 cues from the first 45 seconds of dialogue and writes no subtitle file. A full translation has more context and can use different wording.

## Existing subtitles and audio

SubTale looks for matching subtitles beside the film and then checks embedded text tracks. It checks the language and coverage. It transcribes audio when the track language is unknown, you pick a track number or you turn on speaker labels. Transcribe checks for speech components before processing. Drop just the subtitle file into an empty queue to skip that setup. If a single video is skipped because the subtitle already exists, choose Translate existing and check the new filename before starting.

Choose SRT, VTT or ASS in Settings → General. SRT is the default. Converting between formats preserves dialogue and timing where possible. ASS uses hundredths of a second. Animation, karaoke and some inline formatting can be lost. Image subtitles require separate recognition.

Open Audio and transcription to pick a track or recheck unclear speech. Speaker labels require a separate download of about 27 MB. Numbers start over for each film. Short or overlapping lines and background music can lead to missing or incorrect labels.

## Resuming and watching

Drafts stay on this device. Reopen SubTale, choose Restore queue, check the files and settings, then select Start. Existing outputs are skipped. Changes to files or settings can restart processing. Finished drafts are cleared. The next run removes drafts older than seven days.

Clear the queue and turn on Transcribe. Go to Settings → General → Watch folder. SubTale processes only new media in that folder after it can read the file and its size and modification time have stayed unchanged for at least 15 seconds. Originals stay in place. Subfolders are excluded. Watching stops when you exit, add files manually or a job fails.

Speaker labels use WeSpeaker ResNet34-LM, converted to ONNX by Alkd and licensed under CC BY 4.0. The model is downloaded separately and used unchanged.
https://huggingface.co/Alkd/speaker-embedding-onnx
https://creativecommons.org/licenses/by/4.0/
