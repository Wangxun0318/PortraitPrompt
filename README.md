# PortraitPrompt 3.3 · XunSense 视觉提示词

Build structured image prompts in English or Chinese. Choose a subject, set the composition and lighting, then copy the prompt into your preferred image generator. Runs offline without an API key.

[在线使用 · Try it online](https://wangxun0318.github.io/PortraitPrompt/) · [中文使用说明](#中文使用说明) · [English guide](#english-guide)

## 中文使用说明

### 快速开始

下载并解压 [项目 ZIP](https://github.com/Wangxun0318/PortraitPrompt/archive/refs/heads/main.zip)，双击 `portrait_prompt.html` 即可使用。独立网页版无需安装 Python，自定义词条保存在当前浏览器中，清除浏览器数据可能导致词条丢失。

1. 在人物、动物、物品和风景中选择一个主体。只生成当前主体的提示词。
2. 选择画风、构图与镜头参数。10 个摄影预设只调整构图和镜头色彩，保留主体设置。
3. 不需要的字段可选“不指定”。可以手动添加词条，切换语言时没有对应译文的词条会回到“不指定”。
4. 复制提示词到生图平台，或导出 JSON 保存本次选择和提示词。当前版本仅支持导出方案。

### 3.3 使用技巧

- **输出** 可跟随界面，或固定为中文、英文。可以用中文选项生成英文提示词。缺少目标语言译文的词条会在输出时略去。手写内容不会自动翻译，切换输出语言会清空手改段落，可撤销。补充要求按主体和输出语言分开保留。
- **构图与提示词检查** 在有调整时出现。点开查看原因，点击明细定位字段。默认略去绘画风格下的摄影参数等冲突内容，保留下拉选择。取消自动优化可保留这些创意组合。语言缺失、裁切范围等必要规则仍然生效。
- **全部不指定** 清空四个主体与公共设置、手改段落和补充要求。**重置当前** 仅重置当前主体与公共设置到默认状态。可在当次打开时撤销或重做最近 30 步方案操作。词库管理不参与撤销。
- **我的方案** 可以命名收藏、恢复配置，或查看最近 50 份复制或导出的方案。恢复会替换四个主体的设置。连续相同的记录合并。**搜索全部** 中点击 ☆ 收藏单个词条。
- 草稿、方案、历史和星标存放在当前来源的浏览器本地存储中，不上传到 GitHub 或 Python 服务。受限环境或空间不足时可能仅在本次会话有效。共用设备请注意清除历史与草稿。

### 静态托管与侧边栏

直接使用 `portrait_prompt.html`，包括其中的内联脚本和样式。无需 Python 或后端接口。`index.html` 只负责将网站根地址转到工具页。

窄屏顶部可切换主体，底部可直接复制，展开预览后能分段编辑或导出 TXT。顶部可导出方案 JSON，在词库搜索窗口可导出 CSV。嵌入工具时，宿主需要允许脚本执行。复制和文件下载受宿主权限限制。

静态页面和本地服务各自保存词库，不跨设备同步。浏览器禁止读取本地存储时，页面会提示新词条仅在本次打开期间有效。浏览器允许存储时，重新打开会恢复上次草稿。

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

### Static hosting and sidebar mode

Use `portrait_prompt.html` as a single file with its inline styles and scripts intact. The static build uses browser storage even over HTTPS. It never requests a vocabulary API. If storage access is blocked, the page displays a warning and keeps new terms in memory until reload. Drafts, saved plans, history and starred terms stay in this browser on this origin. They do not sync across devices or different deployments.

In narrow views, switch subjects at the top and copy the prompt at the bottom. Open **Preview** to edit sections or export TXT. Use **Export JSON** to save the plan, or **Search All** to export the vocabulary as CSV. Embedded views need scripts enabled. Clipboard access and downloads depend on the host.

### Version 3.3

- Choose the output language independently of the interface. Changing languages clears manual paragraph edits. Notes are separate by subject and output language.
- Inspect omitted or adjusted fields under **Prompt checks**. Turn off optimization to keep unconventional style combinations. Cropping and translation rules still apply.
- Use **Clear all** for a blank start, **My plans** to save or restore a complete workspace, and **Search All** to star terms. Copying or exporting a plan records it locally, up to 50 entries. Undo and redo cover 30 workspace changes per session.

### Development

Keep the `web/` directory alongside the Python script when running the local server or building the page. The exported HTML is self-contained. Regenerate it after editing the Python template, rules, styles or workspace code.

```sh
python3 portrait_prompt.py --export portrait_prompt.html
```

Run the standalone regression tests with `node tests/regression.cjs`. Node is only needed for these tests.
