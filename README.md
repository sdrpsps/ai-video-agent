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

CLI 会实时输出阶段，并在结束后显示业务 Run ID 和服务端产物路径。重建某次任务时，使用它的业务 Run ID。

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

每次提交都会在服务端的 `var/runs/<业务 Run ID>/` 生成独立产物。
