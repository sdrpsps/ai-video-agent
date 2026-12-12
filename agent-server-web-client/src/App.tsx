import { type FormEvent, useEffect, useState } from "react";
import {
  STAGES,
  finalVideoUrl,
  repairStageLabel,
  resumeVideoWorkflow,
  reviewAssetUrl,
  streamVideoWorkflow,
  type DesignChoice,
  type DesignPrompt,
  type ReviewDecision,
  type ReviewPrompt,
  type WorkflowState,
} from "./lib/agent-server";

const SAMPLE_SCRIPT =
  "为什么天空看起来是蓝色的？阳光进入大气层后，空气中的微小分子会把光散射到各个方向。" +
  "蓝光比红光更容易被散射，所以白天的天空看起来偏蓝。" +
  "到了傍晚，阳光穿过更厚的大气层，剩下的红光和橙光让晚霞呈现出温暖的颜色。";
const MAX_SCRIPT_LENGTH = 20_000;
const CUSTOM_DESIGN_EXAMPLE = "## Colors\n- primary: #EA580C\n";

type Status = "idle" | "running" | "waiting" | "review" | "completed" | "failed";
type PausedTask = { threadId: string; runId: string; prompt: DesignPrompt };

function formatElapsed(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

function ArtifactPaths({ label, paths, latest }: {
  label: string;
  paths?: string[];
  latest?: string | null;
}) {
  const files = paths?.length ? paths : latest ? [latest] : [];
  if (!files.length) return null;
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        <ul className="artifact-list">
          {files.map((path) => <li key={path}><code>{path}</code></li>)}
        </ul>
      </dd>
    </div>
  );
}

export default function App() {
  const [script, setScript] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [stageIndex, setStageIndex] = useState(-1);
  const [workflow, setWorkflow] = useState<WorkflowState>({});
  const [pausedTask, setPausedTask] = useState<PausedTask | null>(null);
  const [designSource, setDesignSource] = useState<DesignChoice["design_source"]>("default");
  const [customDesign, setCustomDesign] = useState(CUSTOM_DESIGN_EXAMPLE);
  const [reviewPrompt, setReviewPrompt] = useState<ReviewPrompt | null>(null);
  const [reviewDecision, setReviewDecision] = useState<ReviewDecision["decision"]>("approve");
  const [reviewFeedback, setReviewFeedback] = useState("");
  const [error, setError] = useState("");
  const running = status === "running";
  const waiting = status === "waiting";
  const reviewing = status === "review";
  const draftLocked = running || pausedTask !== null;
  const finalVideo = workflow.stage === "COMPLETED" && workflow.run_id && workflow.output_path
    ? finalVideoUrl(workflow.run_id, workflow.output_path)
    : undefined;

  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    let previous = 0;
    const timer = window.setInterval(() => {
      const seconds = Math.floor((Date.now() - start) / 1_000);
      const increment = seconds - previous;
      previous = seconds;
      if (increment > 0) setElapsed((elapsed) => elapsed + increment);
    }, 250);
    return () => window.clearInterval(timer);
  }, [running]);

  function resetProgress() {
    setElapsed(0);
    setStageIndex(-1);
    setWorkflow({});
    setPausedTask(null);
    setDesignSource("default");
    setCustomDesign(CUSTOM_DESIGN_EXAMPLE);
    setReviewPrompt(null);
    setReviewDecision("approve");
    setReviewFeedback("");
    setError("");
  }

  function startNewTask() {
    resetProgress();
    setScript("");
    setStatus("idle");
  }

  function updateProgress(state: WorkflowState) {
    setWorkflow(state);
    const index = STAGES.findIndex(([stage]) => stage === state.stage);
    if (index >= 0) setStageIndex(index);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = script.trim();
    if (draftLocked || !text) return;

    resetProgress();
    setStatus("running");

    try {
      setPausedTask(await streamVideoWorkflow(text, updateProgress));
      setStatus("waiting");
    } catch (error) {
      setError(error instanceof Error ? error.message : "任务提交失败。");
      setStatus("failed");
    }
  }

  async function submitDesign() {
    if (!waiting || !pausedTask) return;
    const markdown = customDesign.trim();
    if (designSource === "custom" && !markdown) {
      setError("请填写自定义设计 Markdown。");
      return;
    }
    const choice: DesignChoice = designSource === "custom"
      ? { design_source: "custom", design_markdown: markdown }
      : { design_source: "default" };
    await resumeTask(choice, "waiting");
  }

  async function submitReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!reviewing || !reviewPrompt) return;
    const feedback = reviewFeedback.trim();
    if (reviewDecision === "request_revision" && !feedback) {
      setError("请填写具体的画面修改意见。");
      return;
    }
    const choice: ReviewDecision = reviewDecision === "request_revision"
      ? { decision: "request_revision", feedback }
      : { decision: "approve" };
    await resumeTask(choice, "review", reviewPrompt.review_count);
  }

  async function resumeTask(choice: DesignChoice | ReviewDecision, retryStatus: "waiting" | "review", round?: number) {
    if (!pausedTask) return;
    setError("");
    setStatus("running");
    try {
      const result = await resumeVideoWorkflow(
        pausedTask.threadId, pausedTask.runId, choice, updateProgress, round,
      );
      if (result.state.stage === "FAILED") {
        setReviewPrompt(null);
        setError(result.state.errors?.join("\n") || "任务执行失败，请查看 Agent Server 终端。");
        setStatus("failed");
      } else if (result.reviewPrompt) {
        setReviewPrompt(result.reviewPrompt);
        setReviewDecision("approve");
        setReviewFeedback("");
        setStatus("review");
      } else {
        setReviewPrompt(null);
        setStatus("completed");
      }
    } catch (error) {
      setError(error instanceof Error ? error.message : "暂时无法恢复任务。");
      setStatus(retryStatus);
    }
  }

  const technicalStage = repairStageLabel(workflow.stage);
  const stageLabel = status === "failed"
    ? "任务失败"
    : technicalStage ?? (stageIndex >= 0
      ? STAGES[stageIndex][1]
      : running
        ? "正在提交"
        : "等待提交");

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
                disabled={draftLocked}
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
              readOnly={draftLocked}
              required
            />
            {waiting && pausedTask && (
              <fieldset className="design-fields">
                <legend>{pausedTask.prompt.question}</legend>
                <div className="design-options">
                  {pausedTask.prompt.options.map((option) => (
                    <label className="design-option" key={option.value}>
                      <input
                        type="radio"
                        name="design-source"
                        value={option.value}
                        checked={designSource === option.value}
                        onChange={() => {
                          setDesignSource(option.value);
                          setError("");
                        }}
                      />
                      <span>
                        <strong>{option.label}</strong>
                        <span className="option-description">{option.description}</span>
                      </span>
                    </label>
                  ))}
                </div>
                {designSource === "custom" && (
                  <div className="custom-design">
                    <label htmlFor="custom-design">自定义设计 Markdown</label>
                    <textarea
                      id="custom-design"
                      value={customDesign}
                      onChange={(event) => setCustomDesign(event.target.value)}
                      maxLength={4_000}
                      aria-describedby="design-hint"
                    />
                    <small id="design-hint">只填写要修改的字段，其余字段沿用默认设计。</small>
                  </div>
                )}
              </fieldset>
            )}
            <div className="script-actions">
              <p className="script-count">{script.length.toLocaleString("zh-CN")} / 20,000 字</p>
              <div className="action-buttons">
                {!running && pausedTask && (
                  <button type="button" className="text-button" onClick={startNewTask}>
                    新任务
                  </button>
                )}
                {waiting ? (
                  <button key="resume" type="button" className="submit-button" onClick={submitDesign}>
                    确认设计并继续生成
                  </button>
                ) : (!pausedTask || running) && (
                  <button key="submit" type="submit" className="submit-button" disabled={running || !script.trim()}>
                    {running ? pausedTask ? "生成中…" : "提交中…" : "提交口播稿"}
                  </button>
                )}
              </div>
            </div>
            {error && !reviewing && (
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
                const active = !technicalStage && (running || waiting || reviewing) && stageIndex === index;
                const done = index <= stageIndex && !active &&
                  (stage !== "REVISING" || (workflow.review_count ?? 0) > 0);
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

        {reviewPrompt && pausedTask && (
          <section className="result review-panel" aria-labelledby="review-title">
            <h2 id="review-title">审核视频画面</h2>
            <p className="review-question">{reviewPrompt.question}</p>
            <div className="review-frames">
              {reviewPrompt.snapshot_paths.map((path, index) => {
                const url = reviewAssetUrl(pausedTask.runId, path, reviewPrompt.review_count);
                return (
                  <a key={url} href={url} target="_blank" rel="noreferrer">
                    <img src={url} alt={`审核截图 ${index + 1}，第 ${reviewPrompt.review_count + 1} 轮`} />
                  </a>
                );
              })}
            </div>
            <form onSubmit={submitReview}>
              <fieldset className="design-fields" disabled={!reviewing}>
                <legend>审核决定 · 已修改 {reviewPrompt.review_count}/{reviewPrompt.max_revision_count} 轮</legend>
                <div className="design-options">
                  {reviewPrompt.options.map((option) => (
                    <label key={option.value} className="design-option">
                      <input
                        type="radio"
                        name="review-decision"
                        checked={reviewDecision === option.value}
                        onChange={() => { setReviewDecision(option.value); setError(""); }}
                      />
                      <span>
                        <strong>{option.label}</strong>
                        <span className="option-description">{option.description}</span>
                      </span>
                    </label>
                  ))}
                </div>
                {reviewDecision === "request_revision" && (
                  <div className="custom-design review-feedback">
                    <label htmlFor="review-feedback">具体修改意见</label>
                    <textarea
                      id="review-feedback"
                      value={reviewFeedback}
                      onChange={(event) => setReviewFeedback(event.target.value)}
                      placeholder="例如，把第二张截图上的关键词上移，避免与字幕重叠。"
                      maxLength={2_000}
                      required
                    />
                  </div>
                )}
              </fieldset>
              {error && reviewing && <p className="error" role="alert">{error}</p>}
              <button type="submit" className="submit-button" disabled={!reviewing}>
                {running ? "正在处理…" : "提交审核决定"}
              </button>
            </form>
          </section>
        )}

        {!running && finalVideo && (
          <section className="result final-video" aria-labelledby="final-video-title">
            <div className="panel-header">
              <h2 id="final-video-title">最终视频</h2>
              <a className="text-button" href={finalVideo} download="final.mp4">下载 MP4</a>
            </div>
            <video controls playsInline preload="metadata" src={finalVideo}>
              当前浏览器无法播放此 MP4。
            </video>
          </section>
        )}

        {!running && workflow.run_id && (
          <section className="result" aria-labelledby="result-title">
            <h2 id="result-title">任务记录</h2>
            <dl>
              <div><dt>业务 Run ID</dt><dd><code>{workflow.run_id}</code></dd></div>
              {workflow.thread_id && (
                <div><dt>Thread ID</dt><dd><code>{workflow.thread_id}</code></dd></div>
              )}
              {workflow.design_path && (
                <div><dt>设计文件</dt><dd><code>{workflow.design_path}</code></dd></div>
              )}
              {workflow.video_spec_path && (
                <div><dt>分镜文件</dt><dd><code>{workflow.video_spec_path}</code></dd></div>
              )}
              {workflow.audio_manifest_path && (
                <div><dt>音频清单</dt><dd><code>{workflow.audio_manifest_path}</code></dd></div>
              )}
              {!!workflow.audio_paths?.length && (
                <div>
                  <dt>逐幕音频</dt>
                  <dd>
                    <ul className="artifact-list">
                      {workflow.audio_paths.map((path) => <li key={path}><code>{path}</code></li>)}
                    </ul>
                  </dd>
                </div>
              )}
              {workflow.project_path && (
                <div><dt>视频工程</dt><dd><code>{workflow.project_path}</code></dd></div>
              )}
              {workflow.timeline_duration_seconds != null && workflow.timeline_duration_seconds > 0 && (
                <div><dt>时间轴总时长</dt><dd>{workflow.timeline_duration_seconds} 秒</dd></div>
              )}
              <ArtifactPaths label="沙箱审核报告" paths={workflow.sandbox_review_report_paths}
                latest={workflow.sandbox_review_report_path} />
              <ArtifactPaths label="沙箱渲染报告" paths={workflow.sandbox_render_report_paths}
                latest={workflow.sandbox_render_report_path} />
              <ArtifactPaths label="技术错误诊断" paths={workflow.technical_error_paths} />
              {workflow.repair_count !== undefined && (
                <div><dt>技术修复次数</dt><dd>{workflow.repair_count} / 2</dd></div>
              )}
              {workflow.output_path && (
                <div><dt>最终视频文件</dt><dd><code>{workflow.output_path}</code></dd></div>
              )}
              {!!workflow.review_snapshot_paths?.length && (
                <div>
                  <dt>审核截图</dt>
                  <dd>
                    <ul className="artifact-list">
                      {workflow.review_snapshot_paths.map((path) => <li key={path}><code>{path}</code></li>)}
                    </ul>
                  </dd>
                </div>
              )}
            </dl>
          </section>
        )}
      </main>
    </>
  );
}
