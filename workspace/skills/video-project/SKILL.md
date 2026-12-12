---
name: video-project
description: 根据 video-spec.md、design.md 和 audio-manifest.json 创建有声多场景 HyperFrames 工程。
---

# 课程版多场景视频工程生成方法

## 任务边界

本 Skill 只负责生成工程文件。不要执行 shell、npm、npx、HyperFrames CLI 或 FFmpeg，
在报告中记录尚未执行的 snapshot、preview 和 render。

`/video-spec.md`、`/design.md` 和 `/audio-manifest.json` 是只读输入。只允许修改 `/video-project/`。上一阶段的
`/multiscene-demo/` 只用于理解工程契约，不要复制或修改它。

VideoSpec 提供场景、口播和文字，音频清单提供每幕 `duration_seconds` 和实测总时长
`total_duration_seconds`。VideoSpec 中的估算时长仅用于前期规划。每幕画面和配音使用
同一个开始时间和时长，字幕随场景显示到本幕结束。

## HTML 和时间轴契约

按本 Skill 指定的元素和文件写入 `data-*` 属性及时间轴。将 `data-width`、`data-height`
和 `data-duration` 直接写在对应的根标签上。检查实际的开始标签，CSS 尺寸和 viewport
属于不同的配置。

## 必须执行的步骤

1. 使用 `write_todos` 列出读取输入、规划时间轴、生成工程、读回检查四个阶段；
2. 完整读取 `/video-spec.md`、`/design.md` 和 `/audio-manifest.json`，逐幕核对场景 ID 和口播。
3. 在所有场景中应用设计文件的配色、排版、安全区和动效。
4. 按场景顺序列出 ID、文件名、开始时间、实测时长和结束时间。第一幕从 0 开始，按实测时长累计下一幕开始时间，保留清单的小数精度。
5. 为每幕创建一个独立 Sub-composition，并写入整幕字幕。
6. 创建顶层 `index.html`，连续挂载全部场景和对应配音。
7. 创建配置、npm 脚本和 `build-report.md`；
8. 读回 `index.html`、`package.json`、`build-report.md` 和每个场景文件；
9. 确认场景数量和 ID 与 VideoSpec 一致，开始时间、每幕时长和总时长与音频清单一致。
10. 读回 `hyperframes.json`，确认 `authoringSkill` 为 `general-video`。
11. 检查顶层和所有场景的 `font-family` 均为 `system-ui, sans-serif`。

例如，场景实测时长依次为 3.125、5.25、4 秒时：

```text
scene-01: start=0, duration=3.125
scene-02: start=3.125, duration=5.25
scene-03: start=8.375, duration=4
video-root: duration=12.375
```

## 必须生成的目录

```text
/video-project/
├── .gitignore
├── build-report.md
├── hyperframes.json
├── index.html
├── meta.json
├── package.json
├── assets/audio/        # 由 Python 复制逐幕 WAV
└── compositions/
    ├── scene-01.html
    ├── scene-02.html
    └── ...与 VideoSpec 中的场景一一对应
```

Agent 只生成目录树列出的文本文件，字幕直接写入场景 HTML。
由外层 Python 创建 `assets/audio/` 并复制 WAV。
不要创建资产目录、占位文件、独立字幕文件、图片、网络素材或渲染输出。
`vendor/gsap.min.js` 由沙箱从镜像复制，审核完成后下载到本地工程。

## `package.json`

固定使用课程沿用的 HyperFrames 版本：

```json
{
  "name": "ai-video-project",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "npx --yes hyperframes@0.9.19 preview",
    "timeline": "npx --yes hyperframes@0.9.19 timeline --json",
    "snapshot": "npx --yes hyperframes@0.9.19 snapshot --at 2,6,10,14 --output output/snapshots",
    "render": "npx --yes hyperframes@0.9.19 render --quality draft --fps 30 --strict --output output/preview.mp4"
  }
}
```

`.gitignore` 至少包含：

```gitignore
output/
.hyperframes/
.thumbnails/
```

## `hyperframes.json` 与 `meta.json`

`hyperframes.json` 必须是有效 JSON，并包含：

```json
{
  "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
  "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
  "paths": {
    "blocks": "compositions",
    "components": "compositions/components",
    "assets": "assets"
  },
  "media": { "autoProxy": true },
  "authoringSkill": "general-video"
}
```

`meta.json` 至少包含字符串字段 `id` 和 `name`，统一使用 `ai-video-project`。

## 顶层 `index.html` 契约

1. 顶层是 Standalone Composition，不使用 `<template>`；
2. `<body>` 直接包含一个顶层合成根节点，CSS 尺寸使用 `width: 100%; height: 100%`。
3. 根节点为 `<main id="root" data-composition-id="video-root" data-width="1080" data-height="1920">`，并在同一个标签上写入 `data-duration`。
4. 根节点 `data-duration` 使用清单中的实测总时长，属性值为纯数字秒数。
5. 每幕有且只有一个挂载节点，类名包含 `clip`；
6. 挂载点的 ID、`data-composition-id` 与场景 ID 一致；
7. `data-composition-src="compositions/<scene-id>.html"`；
8. `data-start` 使用实测时长累计的开始时间，`data-duration` 使用本幕实测时长，均为纯数字秒数。
9. 每个挂载点都写入 `data-track-index="1"`、`data-width="1080"`、
   `data-height="1920"`；
10. 在 `<head>` 中用 `<script src="vendor/gsap.min.js"></script>` 加载 GSAP 3.15.0。
    入口和场景 HTML 均使用本地资源。
11. 只创建一个 `gsap.timeline({ paused: true })`，并注册到
    `window.__timelines["video-root"]`；
12. 子场景通过挂载节点接入，顶层独立注册自己的时间轴。
13. 在 `video-root` 下直接挂载每幕的 `<audio>`，与对应的画面挂载点平级。每个音频使用
    唯一 ID `voice-<scene-id>` 和相对路径 `assets/audio/<scene-id>.wav`。开始时间和
    时长与同幕画面完全一致。设置 `data-track-index="2"` 和 `data-volume="1"`。
    音频由 HyperFrames 管理，省略 `crossorigin` 及自定义播放控制。

```html
<audio
  id="voice-scene-01"
  src="assets/audio/scene-01.wav"
  data-start="0"
  data-duration="3.125"
  data-track-index="2"
  data-volume="1"
></audio>
```

## 每个场景文件的契约

每个 `compositions/<scene-id>.html` 都是 Sub-composition：

1. 使用 `<template>` 包住运行时需要的 `<style>`、DOM 和 `<script>`；
2. 根节点必须是 `id="root"`，并使用 `#root` 设置样式；
3. `#root` 使用 `width: 100%; height: 100%`，画布由 `data-width` 和
   `data-height` 描述；
4. 根节点 Composition ID 与文件名一致，直接写入画布属性和本幕实测 `data-duration`。
5. 在场景根节点内写入唯一的 `<div data-role="subtitle">本幕完整口播</div>`，
   原样保留 `narration`。字幕及其容器不设置 `data-start`、`data-duration`、
   `data-hidden` 或 `hidden`，也不做入场或退场动画。其余画面文字完整包含每项 `text_elements`。
6. 画面只使用标题、视觉意图、关键词、口播、场景编号和简单几何装饰；
7. 使用 `/design.md` 中的配色和动效参数。
8. 课程工程使用 `font-family: system-ui, sans-serif`。用字号、字重、间距和版式体现设计文件中的排版意图。
9. 安全区满足 `/design.md` 的约束；
10. 每幕只创建一个 `gsap.timeline({ paused: true })`，注册键与场景 ID 一致；
11. 使用 `fromTo()` 明确动画起点和终点，不调用 `play()`；
12. 不使用 `Date.now()`、`performance.now()`、无种子的 `Math.random()`、网络读取
    或用户交互状态；
13. 不对 `.clip` 补间 `display`、`visibility` 或 `autoAlpha`；
14. 不用 CSS `transform` 设置随后还要由 GSAP 补间的初始位移；
15. 正文不用 `<br>` 强制换行，标题、说明和口播保持不重叠。

场景内部元素 ID 使用场景前缀，例如 `scene-01-title`。每个媒体元素使用唯一 `id`，本地媒体按工程路径加载。

## `build-report.md`

报告必须记录真实输入、场景文件和累计时间，并明确哪些动作尚未执行：

```markdown
# Video Project Build Report

## Input

- video-spec.md
- design.md
- audio-manifest.json

## Scenes

- scene-01: compositions/scene-01.html, assets/audio/scene-01.wav, start=0s, duration=3.125s

## Files

- index.html
- package.json
- hyperframes.json
- meta.json

## Not Executed by Agent

- snapshot
- preview
- render
```

场景列表来自本次 VideoSpec，起点和时长来自本次音频清单。

## 完成条件

- 已直接核对顶层 `video-root` 和每幕根标签的画布属性、挂载点与文件名，以及各幕连续的开始和结束时间。
- 已读取 `/video-spec.md`、`/design.md` 和 `/audio-manifest.json`，所有场景均使用本次任务的设计参数。
- 每个场景都有且只有一个同名 Composition；
- `index.html` 连续挂载全部画面和配音，同幕音画的开始时间、时长完全一致。
- 总时长等于各幕实测时长之和。
- 每幕包含原样显示的整幕字幕和全部画面文字。
- 所有时间轴都暂停创建并使用匹配的 Composition ID 注册；
- 已写入并读回关键文件；
- 报告记录尚未执行的 snapshot、preview 和 render。
