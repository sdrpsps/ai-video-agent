# AI Video Agent

## 启动 Agent Server

在项目根目录根据 `.env.example` 创建 `.env`。分镜和工程生成使用 `OPENAI_API_KEY`、`OPENAI_MODEL` 和所需的 `OPENAI_BASE_URL`。逐幕配音使用 `DASHSCOPE_API_KEY` 和 `DASHSCOPE_WORKSPACE_ID`，工作空间须位于百炼华北 2（北京）。

```sh
make dev
```

## CLI 客户端

另开终端，在项目根目录提交口播稿。省略 `--script` 会使用示例稿件。

```sh
uv run ai-video-client --script "这里输入最终口播稿"
```

CLI 会创建 Thread，在 `WAITING_FOR_DESIGN` 暂停后提交设计选择，并在同一个 Thread 上继续生成。省略设计参数会采用默认设计。

```sh
uv run ai-video-client --design-source custom --design-file data/custom-design-example.md
uv run ai-video-client --thread-id "$THREAD_ID" --design-source default
```

第二条命令用来恢复已有的等待任务，`THREAD_ID` 取自该任务的输出。`uv run ai-video-agent` 可直接演示暂停、恢复和写入 `design.md`。演示停在设计准备完成的阶段。

截图生成后，CLI 会打印截图路径并停在审核阶段。查看截图后，在同一 Thread 上任选一种审核决定。

```sh
uv run ai-video-client --thread-id "$THREAD_ID" --review-decision approve
uv run ai-video-client --thread-id "$THREAD_ID" --review-decision request_revision \
  --review-feedback "把第二幕的关键词上移，并增加它与背景的对比度"
```

重建已经生成过 VideoSpec 的任务时，使用它的业务 Run ID。重建会使用已有音频清单，早期缺少清单的任务会先补生成配音。重建也会通过 OpenSandbox 生成审核截图和本地预览所需的 GSAP。

```sh
uv run ai-video-project --run-id <业务 Run ID>
```

## 网页客户端

```sh
cd agent-server-web-client
npm ci
npm run dev
```

打开 `http://localhost:5173`。Vite 将网页请求代理到 Agent Server。CLI 和 Vite 都从项目根目录的 `.env` 读取 `AGENT_SERVER_URL` 和 `AGENT_SERVER_GRAPH_ID`，默认连接 `http://127.0.0.1:2024` 上的 `video_workflow`。

每次提交都会创建独立的 Thread，先将 `script.md` 和 `project-state.json` 保存到 `var/runs/<业务 Run ID>/`。确认设计后，工作流会在同一目录写入 `design.md` 和 `video-spec.md`，再用 `qwen-audio-3.1-tts-plus` 生成 `audio/scene-NN.wav`。所有 WAV 保存后，工作流发布 `audio-manifest.json`，记录逐幕口播、相对路径、实测时长和配音请求 ID，再继续生成视频工程。

工程将逐幕配音复制到 `video-project/assets/audio/`。每幕画面和配音共用同一个时间窗口，时长取自 WAV，从第一幕开始依次累加。原始口播以整幕字幕显示。任务完成时，状态中的 `timeline_duration_seconds` 记录工程总时长。

Agent Server 待审核的任务可以在 `video-project/` 执行 `npm run dev`，用本地 HyperFrames Studio 打开有声工程。

自定义 Markdown 支持 `Canvas.safe_area`、`Colors`、`Typography` 和 `Motion` 中的字段，只需填写要覆盖的项。画幅和帧率固定为 `9:16` 和 `30 fps`。可参照 [默认设计](data/default-design.md) 和 [自定义示例](data/custom-design-example.md)。

## OpenSandbox 与 Docker

`ai-video-sandbox-check` 连接本机 OpenSandbox Server，由 Server 创建短命 Docker 沙箱。沙箱运行镜像内的固定探测命令，检查 Node.js、HyperFrames、Chromium、FFmpeg 和本地 GSAP 资产，命令结束后销毁沙箱。探测无需视频工程或模型配置。

启动本机 Docker 后，在项目根目录构建镜像并复制 Server 配置。

```sh
docker build -f docker/sandbox.Dockerfile -t ai-video-hyperframes:1.0.0 .
cp -n .sandbox.toml.example .sandbox.toml
```

在 `.sandbox.toml` 的 `[server]` 中设置本机 API Key，并将同一个值填入 `.env` 的 `SANDBOX_API_KEY`。在终端 A 启动 Server。

```sh
uvx --from opensandbox-server==1.1.1 opensandbox-server --config .sandbox.toml
```

在终端 B 检查 Server 和 Docker 沙箱的完整生命周期。

```sh
curl --fail http://127.0.0.1:8080/health
uv run ai-video-sandbox-check
```

使用已有 Server 时，在 `.env` 中填写对应的 `SANDBOX_DOMAIN`、`SANDBOX_PROTOCOL` 和 `SANDBOX_API_KEY`，并在该 Server 使用的 Docker 主机上构建课程镜像。沙箱使用 Server 的 `[docker].network_mode` 配置，出站访问由 Docker 网络和宿主机规则决定。

### 视频工程审核

设计确认后，工作流生成工程并在本地校验。随后用 SDK 上传工程文件和 WAV，在沙箱中加载镜像自带的 GSAP，运行 `hyperframes snapshot`，下载四张 PNG 和用于 Studio 预览的 `vendor/gsap.min.js`。每次审核的报告写入 `reports/sandbox-review-attempt-<n>.json`，当前截图位于 `review/`。工作流在 `WAITING_FOR_REVIEW` 暂停，网页直接展示四张截图。

反馈修改需要填写具体的画面意见，最多 2,000 个字符。Agent 在同一任务内修改画面 HTML，沿用分镜、配音和时间轴，校验后用新的沙箱重新截图。课程允许修改一轮，第二次审核只提供通过选项。

通过审核后，原 Thread 进入 `APPROVED`，重新校验工程，再创建新沙箱执行严格渲染。视频写入 `video-project/output/final.mp4`，每次渲染的报告写入 `reports/sandbox-render-attempt-<n>.json`。两项落盘后，任务进入 `COMPLETED`，网页提供播放器和下载按钮，CLI 打印文件路径。渲染命令的默认超时为 600 秒，可用 `SANDBOX_RENDER_TIMEOUT_SECONDS` 调整。

本地校验、沙箱截图和严格渲染共享两次自动技术修复机会，与人工反馈修改独立计数。每次技术失败写入 `reports/technical-error-<n>.md`。修复 Agent 根据诊断编辑源码，随后重新校验，再回到截图或渲染。音频契约损坏、沙箱启动或下载异常、修复额度耗尽时，任务进入 `FAILED`。

审核和渲染都使用 `SANDBOX_REVIEW_NETWORK_POLICY`，默认 `inherit`，由 OpenSandbox Server 管理 Docker 网络和出站访问。使用 `bridge` 的 Server 可显式设置 `deny` 来限制沙箱出站。
