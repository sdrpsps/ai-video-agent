import { type FormEvent, useEffect, useState } from "react";
import {
  STAGES,
  streamVideoWorkflow,
  type DesignPrompt,
  type WorkflowState,
} from "./lib/agent-server";

const SAMPLE_SCRIPT =
  "为什么天空看起来是蓝色的？阳光进入大气层后，空气中的微小分子会把光散射到各个方向。" +
  "蓝光比红光更容易被散射，所以白天的天空看起来偏蓝。" +
  "到了傍晚，阳光穿过更厚的大气层，剩下的红光和橙光让晚霞呈现出温暖的颜色。";
const MAX_SCRIPT_LENGTH = 20_000;

type Status = "idle" | "running" | "waiting" | "failed";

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
  const [designPrompt, setDesignPrompt] = useState<DesignPrompt | null>(null);
  const [error, setError] = useState("");
  const running = status === "running";
  const waiting = status === "waiting";

  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - start) / 1_000));
    }, 250);
    return () => window.clearInterval(timer);
  }, [running]);

  function resetProgress() {
    setElapsed(0);
    setStageIndex(-1);
    setWorkflow({});
    setDesignPrompt(null);
    setError("");
  }

  function startNewTask() {
    resetProgress();
    setScript("");
    setStatus("idle");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = script.trim();
    if (running || waiting || !text) return;

    resetProgress();
    setStatus("running");

    try {
      const prompt = await streamVideoWorkflow(text, (state) => {
        setWorkflow(state);
        const index = STAGES.findIndex(([stage]) => stage === state.stage);
        if (index >= 0) setStageIndex(index);
      });
      setDesignPrompt(prompt);
      setStatus("waiting");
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
          <form className="script-panel" data-waiting={waiting} onSubmit={submit}>
            <div className="panel-header">
              <label htmlFor="script">中文口播稿</label>
              <button
                type="button"
                className="text-button"
                disabled={running || waiting}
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
              readOnly={running || waiting}
              required
            />
            {waiting && designPrompt && (
              <section aria-labelledby="design-title">
                <h2 id="design-title">{designPrompt.question}</h2>
                <ul className="design-options">
                  {designPrompt.options.map((option) => (
                    <li key={option.value}>
                      <strong>{option.label}</strong>
                      <p>{option.description}</p>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <div className="script-actions">
              <p className="script-count">{script.length.toLocaleString("zh-CN")} / 20,000 字</p>
              {waiting ? (
                <button key="new-task" type="button" className="submit-button" onClick={startNewTask}>
                  新任务
                </button>
              ) : (
                <button key="submit" type="submit" className="submit-button" disabled={running || !script.trim()}>
                  {running ? "提交中…" : "提交口播稿"}
                </button>
              )}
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
                const active = (running || waiting) && stageIndex === index;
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

        {!running && workflow.run_id && (
          <section className="result" aria-labelledby="result-title">
            <h2 id="result-title">任务记录</h2>
            <dl>
              <div><dt>业务 Run ID</dt><dd><code>{workflow.run_id}</code></dd></div>
              {workflow.thread_id && (
                <div><dt>Thread ID</dt><dd><code>{workflow.thread_id}</code></dd></div>
              )}
            </dl>
          </section>
        )}
      </main>
    </>
  );
}
