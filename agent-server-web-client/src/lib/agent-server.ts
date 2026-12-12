export const STAGES = [
  ["RECEIVED", "接收任务"],
  ["WAITING_FOR_DESIGN", "等待设计选择"],
  ["DESIGN_READY", "准备设计"],
  ["SPEC_READY", "生成分镜"],
  ["AUDIO_READY", "生成逐幕配音"],
  ["BUILDING", "构建视频工程"],
  ["PROJECT_READY", "工程已生成"],
  ["VALIDATING", "校验产物"],
  ["REVIEWING", "沙箱生成审核截图"],
  ["REVIEW_READY", "审核材料已就绪"],
  ["WAITING_FOR_REVIEW", "等待视频审核"],
  ["REVISING", "按反馈修改画面"],
  ["APPROVED", "审核通过"],
  ["RENDERING", "沙箱渲染最终视频"],
  ["COMPLETED", "视频生成完成"],
] as const;

export const REPAIR_STAGES = {
  VALIDATION_FAILED: "记录工程校验错误",
  REVIEW_FAILED: "记录沙箱截图错误",
  RENDER_FAILED: "记录沙箱渲染错误",
  REPAIRING: "自动修复工程",
  RENDERING_RETRY: "沙箱重新渲染",
} as const;

type Stage = (typeof STAGES)[number][0] | keyof typeof REPAIR_STAGES | "FAILED";

export function repairStageLabel(stage: Stage | undefined): string | undefined {
  if (stage && stage in REPAIR_STAGES) return REPAIR_STAGES[stage as keyof typeof REPAIR_STAGES];
}

export type WorkflowState = {
  stage?: Stage;
  thread_id?: string | null;
  run_id?: string | null;
  design_path?: string | null;
  video_spec_path?: string | null;
  audio_manifest_path?: string | null;
  audio_paths?: string[];
  project_path?: string | null;
  timeline_duration_seconds?: number;
  sandbox_review_report_path?: string | null;
  sandbox_review_report_paths?: string[];
  sandbox_render_report_path?: string | null;
  sandbox_render_report_paths?: string[];
  technical_error_paths?: string[];
  repair_count?: number;
  output_path?: string | null;
  review_snapshot_paths?: string[];
  preview_vendor_path?: string | null;
  review_count?: number;
  errors?: string[];
};

export type DesignChoice =
  | { design_source: "default" }
  | { design_source: "custom"; design_markdown: string };

type DesignOption = {
  value: "default" | "custom";
  label: string;
  description: string;
};

export type DesignPrompt = {
  kind: "design_choice";
  version: 1;
  question: string;
  options: DesignOption[];
};

export type ReviewDecision =
  | { decision: "approve" }
  | { decision: "request_revision"; feedback: string };

export type ReviewPrompt = {
  kind: "video_review";
  version: 1;
  question: string;
  report_path: string;
  snapshot_paths: string[];
  project_path: string;
  review_count: number;
  max_revision_count: number;
  options: { value: ReviewDecision["decision"]; label: string; description: string }[];
};

type WorkflowOutcome = { state: WorkflowState; reviewPrompt?: ReviewPrompt };

type ThreadState = {
  values?: WorkflowState;
  interrupts?: { value: unknown }[];
};

function parseEvent(block: string): { event: string; data: unknown } | null {
  let event = "message";
  const data: string[] = [];

  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      data.push(line.slice(5).trimStart());
    }
  }

  return data.length ? { event, data: JSON.parse(data.join("\n")) } : null;
}

function errorMessage(data: unknown): string | undefined {
  if (typeof data === "string") return data;
  if (typeof data !== "object" || data === null) return;

  for (const key of ["message", "detail"] as const) {
    const value = (data as Record<string, unknown>)[key];
    if (typeof value === "string") return value;
    if (Array.isArray(value)) {
      const messages = value.flatMap((item) =>
        typeof item?.msg === "string" ? [item.msg] : [],
      );
      if (messages.length) return messages.join("；");
    }
  }
}

function isDesignOption(value: unknown): value is DesignOption {
  return (
    typeof value === "object" && value !== null &&
    "value" in value && (value.value === "default" || value.value === "custom") &&
    "label" in value && typeof value.label === "string" &&
    "description" in value && typeof value.description === "string"
  );
}

function isDesignPrompt(value: unknown): value is DesignPrompt {
  return (
    typeof value === "object" && value !== null &&
    "kind" in value && value.kind === "design_choice" &&
    "version" in value && value.version === 1 &&
    "question" in value && typeof value.question === "string" &&
    "options" in value && Array.isArray(value.options) &&
    value.options.length === 2 && value.options.every(isDesignOption)
  );
}

function isReviewPrompt(value: unknown): value is ReviewPrompt {
  if (typeof value !== "object" || value === null) return false;
  const prompt = value as Partial<ReviewPrompt>;
  return (
    prompt.kind === "video_review" &&
    prompt.version === 1 &&
    typeof prompt.question === "string" &&
    typeof prompt.report_path === "string" &&
    typeof prompt.project_path === "string" &&
    (prompt.review_count === 0 || prompt.review_count === 1) &&
    prompt.max_revision_count === 1 &&
    Array.isArray(prompt.snapshot_paths) && prompt.snapshot_paths.length === 4 &&
    prompt.snapshot_paths.every((path) => typeof path === "string") &&
    Array.isArray(prompt.options) && prompt.options.length > 0 &&
    prompt.options.every((option) =>
      option && (option.value === "approve" || option.value === "request_revision") &&
      typeof option.label === "string" && typeof option.description === "string",
    )
  );
}

export function reviewAssetUrl(runId: string, framePath: string, revision: number): string {
  const filename = framePath.split(/[\\/]/).at(-1) ?? "";
  return `/review-assets/${encodeURIComponent(runId)}/${encodeURIComponent(filename)}?revision=${revision}`;
}

export function finalVideoUrl(runId: string, outputPath: string): string | undefined {
  if (
    /^[0-9a-f]{32}$/.test(runId) &&
    outputPath.replaceAll("\\", "/").endsWith(`/var/runs/${runId}/video-project/output/final.mp4`)
  ) return `/final-assets/${runId}/final.mp4`;
}

async function requestAgentServer(path: string, body?: object): Promise<Response> {
  const options: RequestInit | undefined = body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(`/agent-api${path}`, options).catch(() => {
    throw new Error("无法连接 Agent Server，请确认服务已启动。");
  });

  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null);
    throw new Error(
      errorMessage(data) ??
        `Agent Server 请求失败（HTTP ${response.status}），请查看服务终端。`,
    );
  }
  return response;
}

type RunInput =
  | { input: { script: string } }
  | { command: { resume: DesignChoice | ReviewDecision } };

async function readThreadState(threadPath: string): Promise<ThreadState> {
  const response = await requestAgentServer(`${threadPath}/state`);
  return (await response.json()) as ThreadState;
}

function getDesignPrompt(state: ThreadState): DesignPrompt | undefined {
  return state.interrupts?.map((item) => item.value).find(isDesignPrompt);
}

async function streamRun(
  threadPath: string,
  input: RunInput,
  onState: (state: WorkflowState) => void,
): Promise<ThreadState> {
  const response = await requestAgentServer(`${threadPath}/runs/stream`, {
    assistant_id: __AGENT_SERVER_GRAPH_ID__,
    stream_mode: "values",
    on_disconnect: "continue",
    multitask_strategy: "reject",
    ...input,
  });
  if (!response.body) throw new Error("Agent Server 没有返回事件流。");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      // Preserve incomplete events, including a CRLF pair split across chunks.
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";
      if (done && buffer.trim()) blocks.push(buffer);

      for (const block of blocks) {
        const event = parseEvent(block);
        if (event?.event === "error") {
          throw new Error(errorMessage(event.data) ?? "Agent Server 执行任务失败。");
        }
        if (event?.event === "values" && event.data && typeof event.data === "object") {
          onState(event.data as WorkflowState);
        }
      }

      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }

  const threadState = await readThreadState(threadPath);
  if (threadState.values) onState(threadState.values);
  return threadState;
}

export async function streamVideoWorkflow(
  script: string,
  onState: (state: WorkflowState) => void,
): Promise<{ threadId: string; runId: string; prompt: DesignPrompt }> {
  const threadResponse = await requestAgentServer("/threads", {
    metadata: {
      graph_id: __AGENT_SERVER_GRAPH_ID__,
      __name__: "视频生成",
    },
  });
  const thread = (await threadResponse.json()) as { thread_id?: string };
  if (!thread.thread_id) throw new Error("Agent Server 没有返回 Thread ID。");

  const threadPath = `/threads/${encodeURIComponent(thread.thread_id)}`;
  const threadState = await streamRun(threadPath, { input: { script } }, onState);
  const state = threadState.values;
  if (state?.stage === "FAILED") {
    throw new Error(state.errors?.join("\n") || "任务执行失败，请查看 Agent Server 终端。");
  }
  if (state?.stage !== "WAITING_FOR_DESIGN" || !state.run_id) {
    throw new Error("工作流没有停在设计选择阶段。");
  }
  const prompt = getDesignPrompt(threadState);
  if (!prompt) throw new Error("Agent Server 没有返回有效的设计选项。");
  return { threadId: thread.thread_id, runId: state.run_id, prompt };
}

export async function resumeVideoWorkflow(
  threadId: string,
  runId: string,
  choice: DesignChoice | ReviewDecision,
  onState: (state: WorkflowState) => void,
  reviewCount?: number,
): Promise<WorkflowOutcome> {
  const threadPath = `/threads/${encodeURIComponent(threadId)}`;
  let checkpoint = await readThreadState(threadPath);
  if (checkpoint.values?.run_id !== runId || checkpoint.values.thread_id !== threadId) {
    throw new Error("该 Thread 的任务已变更。");
  }

  const phase = checkpoint.values.stage;
  const review = checkpoint.interrupts?.map((item) => item.value).find(isReviewPrompt);
  if ("decision" in choice) {
    if (phase === "WAITING_FOR_REVIEW" && review?.review_count === reviewCount) {
      if (!review?.options.some((option) => option.value === choice.decision)) {
        throw new Error("当前审核轮次不接受此决定。");
      }
      checkpoint = await streamRun(threadPath, { command: { resume: choice } }, onState);
    }
  } else if (phase === "WAITING_FOR_DESIGN" && getDesignPrompt(checkpoint)) {
    checkpoint = await streamRun(threadPath, { command: { resume: choice } }, onState);
  }

  const state = checkpoint.values;
  if (state?.run_id !== runId || state.thread_id !== threadId) {
    throw new Error("恢复后的任务与暂停的任务不一致。");
  }
  if (state.stage === "WAITING_FOR_REVIEW") {
    const prompt = checkpoint.interrupts?.map((item) => item.value).find(isReviewPrompt);
    if (!prompt) throw new Error("Agent Server 没有返回视频审核材料。");
    onState(state);
    return { state, reviewPrompt: prompt };
  }
  if (state.stage !== "COMPLETED" && state.stage !== "FAILED") {
    throw new Error("任务仍在执行，可以稍后重新查看进度。");
  }
  onState(state);
  return { state };
}
