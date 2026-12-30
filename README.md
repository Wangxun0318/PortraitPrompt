# PortraitPrompt · XunSense 视觉提示词

Build structured image prompts in English or Chinese. Choose a subject, set the composition and lighting, then copy the prompt into your preferred image generator. Runs offline without an API key.

[中文使用说明](#中文使用说明) · [English guide](#english-guide)

## 中文使用说明

### 快速开始

下载并解压 [项目 ZIP](https://github.com/Wangxun0318/PortraitPrompt/archive/refs/heads/main.zip)，双击 `portrait_prompt.html` 即可使用。独立网页版无需安装 Python，自定义词条保存在当前浏览器中，清除浏览器数据可能导致词条丢失。

1. 在人物、动物、物品和风景中选择一个主体。右侧只生成当前主体的提示词。
2. 选择画风、构图与镜头参数。10 个摄影预设只调整构图和镜头色彩，保留主体设置。
3. 不需要的字段可选“不指定”。可以手动添加词条，切换语言时没有对应译文的词条会回到“不指定”。
4. 复制提示词到生图平台，或导出 JSON 保存本次选择和提示词。当前版本仅支持导出方案。

### 使用本地词库文件

如需把自定义词库保存在磁盘上，在项目目录中运行以下命令。需要 Python 3.8 或更高版本，仅使用标准库。

```sh
python3 portrait_prompt.py --port 8766
```

Windows 可使用 `py -3 portrait_prompt.py --port 8766`。macOS 也可双击 `Start-XunSense.command`。浏览器会自动打开，端口占用时请以终端输出为准。按 Ctrl+C 停止服务。

本地服务默认只监听本机，自定义词条写入 `custom_vocab.json`。独立网页版与本地服务的词库分别保存。工具只生成文字，图片生成需在所选平台完成。

## English guide

Download and extract the [ZIP](https://github.com/Wangxun0318/PortraitPrompt/archive/refs/heads/main.zip), open `portrait_prompt.html` in your browser, and switch to English. The standalone page stores custom vocabulary in your browser.

- Pick a person, animal, object, or landscape. Only the active subject appears in the prompt.
- Select a style or try one of ten presets for composition, camera, and color. Presets preserve your subject.
- Leave unwanted fields unspecified. Custom entries without a translation reset to unspecified when you switch languages.
- Copy the prompt into an image generator or export your selections and prompt as JSON. Import is not supported.

For file-based custom vocabulary, run `python3 portrait_prompt.py --port 8766` with Python 3.8+ or use `py -3` in place of `python3` on Windows. No packages are required. The local server stores custom entries in `custom_vocab.json` separately from the standalone page. Press Ctrl+C to stop it.

### Development

The Python script contains the built-in vocabulary and page template. After editing it, regenerate the standalone page with

```sh
python3 portrait_prompt.py --export portrait_prompt.html
```
