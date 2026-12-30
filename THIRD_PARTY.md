# Third-party components · 第三方组件

The SubTale source is available under [GPL-3.0-only](LICENSE). The Windows ZIP includes the [Python embedded distribution](https://www.python.org/downloads/windows/). Its license and notices are in `python/LICENSE.txt`.

SubTale 源码采用 [GPL-3.0-only](LICENSE)。Windows 压缩包内的 [Python 嵌入版](https://www.python.org/downloads/windows/)附有独立的许可和声明，见 `python/LICENSE.txt`。

## Separate downloads · 单独下载的文件

The app downloads the components needed for the selected task. The source tree lists their URLs and checksums in `src/app/assets.json` and `src/app/catalog.json`. Check the upstream terms before sharing a folder that contains model weights or runtime files.

软件会根据所选任务下载组件。源码中的 `src/app/assets.json` 和 `src/app/catalog.json` 列出了下载地址和校验值。模型权重和运行组件各有许可。分发用过的程序目录前，请先核对相应条款。

- Audio and speech · 音频和听写　[FFmpeg](https://ffmpeg.org/legal.html) · [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [CTranslate2](https://github.com/OpenNMT/CTranslate2) · [Silero VAD](https://github.com/snakers4/silero-vad)
- Translation and acceleration · 翻译和加速　[llama.cpp](https://github.com/ggml-org/llama.cpp) · [CUDA](https://docs.nvidia.com/cuda/eula/index.html)
- Model information · 模型说明　See the links at the end of Guide.txt or 使用说明.txt in the Windows ZIP. Windows 压缩包内两份使用说明的末尾列出了模型来源。
