# 在 Windows 上构建 SubTale

[返回首页](../README.zh-CN.md) · [English](build.md)

在 64 位 Windows 桌面环境中准备好 PowerShell、.NET Framework 4.8 和 Python 3.14。构建脚本调用 `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319` 里的 C# 编译器。在项目根目录依次执行下面两条命令。测试会读取第一步生成的安装包。

```powershell
python -B -X utf8 .\src\build.py --fetch-runtime
python -B -X utf8 -m unittest discover -s .\src\tests
```

第一条命令会校验内置的 Python 3.14.5 压缩包，编译 WPF 程序，再检查窗口能否正常显示。离线构建时，可以先把 [Windows x64 嵌入版 Python](https://www.python.org/ftp/python/3.14.5/python-3.14.5-embed-amd64.zip) 存为 `work/python.zip`，运行命令时去掉 `--fetch-runtime`。这两步都不需要下载语音和翻译模型。

构建完成后，在 `dist` 目录核对 `SubTale-win-x64.zip` 和 `SubTale-win-x64.zip.sha256`。解压到新文件夹，先在未配置模型时打开 `SubTale.exe` 测试。

## 语言与模型页的交互检查

Windows 版沿用键盘和窗口的本机操作习惯。以下几项参考 Apple 人机界面指南。

- [设置](https://developer.apple.com/design/human-interface-guidelines/settings)。在队列就能切换译文语言。点“语言与模型”能直接调整原片语言、两种译文和处理质量。模型目录和下载站点留在设置中。
- [弹出式选择器](https://developer.apple.com/design/human-interface-guidelines/pop-up-buttons)和[分段控件](https://developer.apple.com/design/human-interface-guidelines/segmented-controls)。语言框有常驻标签，收起时显示当前值。四个档位等宽，恢复推荐单独放置。
- [反馈](https://developer.apple.com/design/human-interface-guidelines/feedback)。在模型页选好语言就能看到推荐和下载量。保存后核对主界面、通用设置和文件名预览。放弃改动时三处都应保持原样。
- [布局](https://developer.apple.com/design/human-interface-guidelines/layout)。在最小窗口下检查五种界面的所有语言选项。长名称应完整显示。高级设置折叠时仍能调整翻译方向。

`src/tests/UxFlow.cs` 用独立目录运行这些操作。测试需要解压后的程序、一个尚未创建的测试目录和截图目录。截图可以保存在同一个测试目录。

## 调整模型推荐

`src/app/catalog.json` 记录模型名称、文件、校验值、下载仓库和显存要求。`src/app/recommendations.json` 控制各档的听写模型、翻译顺序和自动选择的显存门槛。显存以 MiB 为单位。

调试时，复制解压目录的 `app/recommendations.json` 到 `data/recommendations.json`。修改这份完整副本后，重新打开模型管理。删掉副本即可恢复内置推荐。升级会保留副本，新版内置规则不会自动合并进去。

例如，将 `profiles.quality.directions` 里的 `"en>zh"` 改成 `["hy7", "index9"]`，即可在最佳质量档优先用 Hy-MT2 7B 翻译英语对白。没有单独指定的方向沿用该档的 `translation` 顺序。标有 `optional` 的模型只在已就绪且显存足够时自动选用。手动固定的全局模型优先，其次是单个方向和原片语言偏好。

## 代码在哪儿

- 窗口布局在 `src` 下的 XAML 文件里。同目录的 C# 代码负责队列、设置和更新。
- `src/app/recognize.py` 负责听写，`engine.py` 调度字幕任务，`story.py` 管理译名和检查译文。
- `src/tests` 里有 Python 测试和单独运行的 Windows 集成测试。要跑批量处理测试，需要准备好程序和模型，并把环境变量 `SUBTALE_TEST_CLIP` 指向一段中文视频。

默认构建没有配置在线更新地址。签名密钥、用户数据和模型文件都应留在本机。
