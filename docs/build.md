# Build SubTale on Windows

[Home](../README.md) · [简体中文](build.zh-CN.md)

Use a 64-bit Windows desktop with PowerShell, .NET Framework 4.8 and Python 3.14. This build uses the C# compiler in `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319`. Run these commands from the repository root in the order shown. The tests open the archive produced by the build.

```powershell
python -B -X utf8 .\src\build.py --fetch-runtime
python -B -X utf8 -m unittest discover -s .\src\tests
```

The first command verifies the embedded Python 3.14.5 archive, compiles the WPF application and runs the window checks. For an offline build, save the [Windows x64 embedded archive](https://www.python.org/ftp/python/3.14.5/python-3.14.5-embed-amd64.zip) as `work/python.zip` and omit `--fetch-runtime`. No speech or translation models are needed for either command.

In `dist`, verify `SubTale-win-x64.zip` against `SubTale-win-x64.zip.sha256`. Extract into a new folder and open `SubTale.exe`. Test the unpacked folder before adding any models.

## Check the language and model controls

The Windows app keeps native keyboard and window behavior. These checks draw on Apple’s Human Interface Guidelines.

- [Settings](https://developer.apple.com/design/human-interface-guidelines/settings). Change the target language from the queue. Open Languages & models for the source, both translations and quality. Folder and download preferences stay in settings.
- [Pop-up buttons](https://developer.apple.com/design/human-interface-guidelines/pop-up-buttons) and [segmented controls](https://developer.apple.com/design/human-interface-guidelines/segmented-controls). Each closed picker shows a value and a visible label. The four presets have equal widths. Reset is a separate action.
- [Feedback](https://developer.apple.com/design/human-interface-guidelines/feedback). Check that model suggestions and download size follow the draft. After saving, check the queue, General settings and filename preview. Discarding edits should leave all three unchanged.
- [Layout](https://developer.apple.com/design/human-interface-guidelines/layout). Check every language option in the smallest window in all five interface languages. Names should fit and the language choices should remain accessible with Advanced collapsed.

`src/tests/UxFlow.cs` runs these checks in isolation. Pass the unpacked app folder, a new test directory that does not yet exist, and a screenshot directory. The last two paths can be identical.

## Tune model selection

`src/app/catalog.json` lists model names, files, checksums, repositories and video memory requirements. `src/app/recommendations.json` sets the speech model, translator order and video memory threshold in MiB for each preset.

To try a change, copy the unpacked app’s `app/recommendations.json` to `data/recommendations.json`. Edit the full copy and reopen Models. Delete the copy to restore the defaults. Updates preserve your copy and do not merge in new defaults.

For example, set `"en>zh"` under `profiles.quality.directions` to `["hy7", "index9"]` to prefer Hy-MT2 7B for English to Simplified Chinese at Best quality. Other pairs follow the preset’s `translation` order unless listed separately. Automatic selection considers `optional` models only when present and within the memory budget. A fixed translator takes priority over a language pair, followed by a source language preference.

## Where to make changes

- The window layout is in `src/*.xaml`. The C# code in `src` handles the queue, settings and updates.
- `src/app/recognize.py` handles transcription. `engine.py` runs the subtitle jobs, and `story.py` manages names and checks translations.
- `src/tests` contains the Python tests and separate Windows integration checks. The queue test needs a prepared copy, local models and a Chinese video clip supplied through `SUBTALE_TEST_CLIP`.

The standard build ships without an online update feed. Keep signing keys, user data and model files out of the repository.
