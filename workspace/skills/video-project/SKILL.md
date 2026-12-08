---
name: video-project
description: 根据工作目录中的完整 video-spec.md，在 video-project 中创建可检查的多场景 HyperFrames 工程。
---

# 课程版多场景视频工程生成方法

## 任务边界

本 Skill 只负责生成工程文件。不要执行 shell、npm、npx、HyperFrames CLI 或 FFmpeg，
不要声称已经完成检查、预览或渲染。

`/video-spec.md` 是只读业务契约；只允许修改 `/video-project/`。上一阶段的
`/multiscene-demo/` 只用于理解工程契约，不要复制或修改它。

## 必须执行的步骤

1. 使用 `write_todos` 列出读取输入、规划时间轴、生成工程、读回检查四个阶段；
2. 读取完整的 `/video-spec.md`，不得只处理前三幕；
3. 按 VideoSpec 顺序累计每幕的 `data-start`；
4. 为每幕创建一个独立 Sub-composition；
5. 创建顶层 `index.html`，连续挂载全部场景；
6. 创建配置、npm 脚本和 `build-report.md`；
7. 读回 `index.html`、`package.json`、`build-report.md` 和每个场景文件；
8. 确认场景数量、ID、开始时间、时长和总时长与 VideoSpec 一致。
9. `authoringSkill`应该是固定的自变量`general-video`,不能理解为工程文件夹的名字。完成后读回`hyperframes.json`文件,确认该字段完全一致。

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
2. 画布固定为 1080×1920；
3. 根节点是 `<main id="root">`，`data-composition-id="video-root"`；
4. 根节点 `data-duration` 等于全部场景时长之和；
5. 每幕有且只有一个挂载节点，类名包含 `clip`；
6. 挂载点的 ID、`data-composition-id` 与场景 ID 一致；
7. `data-composition-src="compositions/<scene-id>.html"`；
8. `data-start` 使用累计开始时间，`data-duration` 使用本幕时长；
9. 每个挂载点都写入 `data-track-index="1"`、`data-width="1080"`、
   `data-height="1920"`；
10. 在 `<head>` 加载 GSAP 3.15.0；
11. 只创建一个 `gsap.timeline({ paused: true })`，并注册到
    `window.__timelines["video-root"]`；
12. 不把子场景时间轴手动加入顶层时间轴。

## 每个场景文件的契约

每个 `compositions/<scene-id>.html` 都是 Sub-composition：

1. 使用 `<template>` 包住运行时需要的 `<style>`、DOM 和 `<script>`；
2. 根节点必须是 `id="root"`，并使用 `#root` 设置样式；
3. `#root` 使用 `width: 100%; height: 100%`，画布由 `data-width` 和
   `data-height` 描述；
4. 根节点 Composition ID 与文件名一致，并写入本幕 `data-duration`；
5. 页面必须包含完整 narration，以及 `text_elements` 的每一项；
6. 画面只使用标题、视觉意图、关键词、口播、场景编号和简单几何装饰；
7. 使用课程统一设计：背景 `#07111f`、表面 `#12243b`、主文字 `#f5f7fa`、
   次要文字 `#9fb1c7`、强调色 `#65e6c4`、暖强调色 `#ffcc66`；
8. 使用 `font-family: system-ui, sans-serif`，不引用未随工程提供的字体；
9. 上安全区至少 120px，左右至少 72px，下方至少 100px；
10. 每幕只创建一个 `gsap.timeline({ paused: true })`，注册键与场景 ID 一致；
11. 使用 `fromTo()` 明确动画起点和终点，不调用 `play()`；
12. 不使用 `Date.now()`、`performance.now()`、无种子的 `Math.random()`、网络读取
    或用户交互状态；
13. 不对 `.clip` 补间 `display`、`visibility` 或 `autoAlpha`；
14. 不用 CSS `transform` 设置随后还要由 GSAP 补间的初始位移；
15. 正文不用 `<br>` 强制换行，标题、说明和口播保持不重叠。

## `build-report.md`

报告必须记录真实输入、场景文件和累计时间，并明确哪些动作尚未执行：

```markdown
# Video Project Build Report

## Input

- video-spec.md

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

- 已读取 `/video-spec.md`；
- 每个场景都有且只有一个同名 Composition；
- `index.html` 连续挂载全部场景；
- 总时长等于各幕时长之和；
- 每幕包含自己的 narration 和全部画面文字；
- 所有时间轴都暂停创建并使用匹配的 Composition ID 注册；
- 已写入并读回关键文件；
- 没有执行检查、预览或渲染。
