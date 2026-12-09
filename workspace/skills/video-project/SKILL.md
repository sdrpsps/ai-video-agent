---
name: video-project
description: 根据工作目录中的 video-spec.md 和 design.md，在 video-project 中创建可检查的多场景 HyperFrames 工程。
---

# 课程版多场景视频工程生成方法

## 任务边界

本 Skill 只负责生成工程文件。不要执行 shell、npm、npx、HyperFrames CLI 或 FFmpeg，
不要声称已经完成检查、预览或渲染。

`/video-spec.md` 和 `/design.md` 是只读输入。只允许修改 `/video-project/`。上一阶段的
`/multiscene-demo/` 只用于理解工程契约，不要复制或修改它。

本课的 WAV 和音频清单是工作流独立产物。工程的场景起点和时长仍以 VideoSpec 为准。

## HTML 和时间轴契约

按本 Skill 指定的元素和文件写入 `data-*` 属性及时间轴。将 `data-width`、`data-height`
和 `data-duration` 直接写在对应的根标签上。检查实际的开始标签，CSS 尺寸和 viewport
属于不同的配置。

## 必须执行的步骤

1. 使用 `write_todos` 列出读取输入、规划时间轴、生成工程、读回检查四个阶段；
2. 读取完整的 `/video-spec.md` 和 `/design.md`，处理 VideoSpec 的全部场景。
3. 在所有场景中应用设计文件的配色、排版、安全区和动效。
4. 先按 VideoSpec 列出每幕的 ID、文件名、开始时间、时长和结束时间。第一幕从 0 开始，每幕结束时间等于下一幕开始时间。
5. 为每幕创建一个独立 Sub-composition；
6. 创建顶层 `index.html`，连续挂载全部场景；
7. 创建配置、npm 脚本和 `build-report.md`；
8. 读回 `index.html`、`package.json`、`build-report.md` 和每个场景文件；
9. 确认场景数量、ID、开始时间、时长和总时长与 VideoSpec 一致。
10. 读回 `hyperframes.json`，确认 `authoringSkill` 为 `general-video`。
11. 检查顶层和所有场景的 `font-family` 均为 `system-ui, sans-serif`。

例如，场景时长依次为 3、5、4 秒时：

```text
scene-01: start=0, duration=3
scene-02: start=3, duration=5
scene-03: start=8, duration=4
video-root: duration=12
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
└── compositions/
    ├── scene-01.html
    ├── scene-02.html
    └── ...与 VideoSpec 中的场景一一对应
```

不要生成音频、字幕、图片、网络素材或渲染输出。

## `package.json`

固定使用课程沿用的 HyperFrames 版本：

```json
{
  "name": "ai-video-project",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "npx --yes hyperframes@0.9.19 preview",
    "check": "npx --yes hyperframes@0.9.19 check",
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
4. 根节点 `data-duration` 使用全部场景时长之和，属性值为纯数字秒数。
5. 每幕有且只有一个挂载节点，类名包含 `clip`；
6. 挂载点的 ID、`data-composition-id` 与场景 ID 一致；
7. `data-composition-src="compositions/<scene-id>.html"`；
8. `data-start` 使用累计开始时间，`data-duration` 使用本幕时长，均为纯数字秒数。
9. 每个挂载点都写入 `data-track-index="1"`、`data-width="1080"`、
   `data-height="1920"`；
10. 在 `<head>` 加载 GSAP 3.15.0；
11. 只创建一个 `gsap.timeline({ paused: true })`，并注册到
    `window.__timelines["video-root"]`；
12. 子场景通过挂载节点接入，顶层独立注册自己的时间轴。

## 每个场景文件的契约

每个 `compositions/<scene-id>.html` 都是 Sub-composition：

1. 使用 `<template>` 包住运行时需要的 `<style>`、DOM 和 `<script>`；
2. 根节点必须是 `id="root"`，并使用 `#root` 设置样式；
3. `#root` 使用 `width: 100%; height: 100%`，画布由 `data-width` 和
   `data-height` 描述；
4. 根节点 Composition ID 与文件名一致，在同一个标签直接写入 `data-width="1080"`、`data-height="1920"` 和本幕 `data-duration`。
5. 在模板内的可见 DOM 文本中写出完整 narration 和每一项 `text_elements`。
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

## Scenes

- scene-01: compositions/scene-01.html, start=0s, duration=4s

## Files

- index.html
- package.json
- hyperframes.json
- meta.json

## Not Executed by Agent

- HyperFrames check
- preview
- render
```

场景列表必须来自本次 VideoSpec，不得照抄示例。

## 完成条件

- 已直接核对顶层 `video-root` 和每幕根标签的画布属性、挂载点与文件名，以及各幕连续的开始和结束时间。
- 已读取 `/video-spec.md` 和 `/design.md`，所有场景均使用本次任务的设计参数。
- 每个场景都有且只有一个同名 Composition；
- `index.html` 连续挂载全部场景；
- 总时长等于各幕时长之和；
- 每幕包含自己的 narration 和全部画面文字；
- 所有时间轴都暂停创建并使用匹配的 Composition ID 注册；
- 已写入并读回关键文件；
- 没有执行检查、预览或渲染。
