import { type FormEvent, useEffect, useState } from "react";
import { STAGES, streamVideoWorkflow, type WorkflowState } from "./lib/agent-server";

const SAMPLE_SCRIPT =
  "为什么天空看起来是蓝色的？阳光进入大气层后，空气中的微小分子会把光散射到各个方向。" +
  "蓝光比红光更容易被散射，所以白天的天空看起来偏蓝。" +
  "到了傍晚，阳光穿过更厚的大气层，剩下的红光和橙光让晚霞呈现出温暖的颜色。";
const MAX_SCRIPT_LENGTH = 20_000;

type Status = "idle" | "running" | "completed" | "failed";

function formatElapsed(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

export default function App() {
  const [script, setScript] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [stageIndex, setStageIndex] = useState(-1);
  const [workflow, setWorkflow] = useState<WorkflowState>({});
  const [error, setError] = useState("");
  const running = status === "running";

  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - start) / 1_000));
    }, 250);
    return () => window.clearInterval(timer);
  }, [running]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = script.trim();
    if (running || !text) return;

    setStatus("running");
    setElapsed(0);
    setStageIndex(-1);
    setWorkflow({});
    setError("");

    try {
      const result = await streamVideoWorkflow(text, (state) => {
        setWorkflow(state);
        const index = STAGES.findIndex(([stage]) => stage === state.stage);
        if (index >= 0) setStageIndex(index);
      });
      if (result.stage === "FAILED") {
        throw new Error(result.errors?.join("\n") || "任务执行失败，请查看 Agent Server 终端。");
      }
      setStatus("completed");
    } catch (error) {
      setError(error instanceof Error ? error.message : "任务提交失败。");
      setStatus("failed");
    }
  }

  const stageLabel = status === "failed"
    ? "任务失败"
    : stageIndex >= 0
      ? STAGES[stageIndex][1]
      : running
        ? "正在提交"
        : "等待提交";

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <span className="studio-mark" aria-hidden="true"></span>
          <span>视频工作台</span>
        </div>
      </header>
      <main className="workspace">
        <h1>从口播稿生成视频工程</h1>

        <div className="workbench">
          <form className="script-panel" onSubmit={submit}>
            <div className="panel-header">
              <label htmlFor="script">中文口播稿</label>
              <button
                type="button"
                className="text-button"
                disabled={running}
                onClick={() => setScript(SAMPLE_SCRIPT)}
              >
                填入示例
              </button>
            </div>
            <textarea
              id="script"
              value={script}
              onChange={(event) => setScript(event.target.value)}
              placeholder="粘贴或输入已经定稿的口播内容…"
              maxLength={MAX_SCRIPT_LENGTH}
              readOnly={running}
              required
            />
            <div className="script-actions">
              <p className="script-count">{script.length.toLocaleString("zh-CN")} / 20,000 字</p>
              <button className="submit-button" disabled={running || !script.trim()}>
                {running ? "生成中…" : "生成视频工程"}
              </button>
            </div>
            {error && (
              <p className="error" role="alert">{error}</p>
            )}
          </form>

          <section className="progress-panel" aria-labelledby="progress-title">
            <div className="panel-header">
              <h2 id="progress-title">生成进度</h2>
              <time className="elapsed" aria-label="任务耗时">{formatElapsed(elapsed)}</time>
            </div>
            <ol className="stages">
              {STAGES.map(([stage, label], index) => {
                const active = running && stageIndex === index;
                const done = index <= stageIndex && !active;
                return (
                  <li className="stage" key={stage} data-status={active ? "active" : done ? "done" : "waiting"}>
                    <span className="stage-marker" aria-hidden="true">
                      {done ? "✓" : index + 1}
                    </span>
                    <span aria-current={active ? "step" : undefined}>{label}</span>
                  </li>
                );
              })}
            </ol>
            <p className="status-line" role="status" data-status={status}>{stageLabel}</p>
          </section>
        </div>

        {status !== "running" && workflow.run_id && (
          <section className="result" aria-labelledby="result-title">
            <h2 id="result-title">任务记录</h2>
            <dl>
              <div><dt>业务 Run ID</dt><dd><code>{workflow.run_id}</code></dd></div>
              {status === "completed" && (
                <>
                  <div><dt>场景数</dt><dd>{workflow.scene_count}</dd></div>
                  <div><dt>服务端工程路径</dt><dd><code>{workflow.project_path}</code></dd></div>
                </>
              )}
            </dl>
          </section>
        )}
      </main>
    </>
  );
}
