# AI Video Agent

## 启动 Agent Server

在项目根目录根据 `.env.example` 创建 `.env`，填好 `OPENAI_API_KEY`、`OPENAI_MODEL` 和所需的 `OPENAI_BASE_URL`，然后启动服务。

```sh
make dev
```

## CLI 客户端

另开终端，在项目根目录提交口播稿。省略 `--script` 会使用示例稿件。

```sh
uv run ai-video-client --script "这里输入最终口播稿"
```

CLI 会实时输出阶段。任务在 `WAITING_FOR_DESIGN` 暂停时会显示设计选项、Thread ID、业务 Run ID 和 Checkpoint ID。保留 Thread ID，供后续恢复该任务。

`uv run ai-video-agent` 可直接在本地演示暂停，Checkpoint 保存在当前进程内。

重建已经生成过 VideoSpec 的任务时，使用它的业务 Run ID。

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

每次提交都会创建独立的 Thread，先将 `script.md` 和 `project-state.json` 保存到 `var/runs/<业务 Run ID>/`，然后暂停。网页在暂停后展示设计选项和 Thread ID。本节的客户端只展示选项。
