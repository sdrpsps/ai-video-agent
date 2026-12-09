export const STAGES = [
  ["RECEIVED", "接收任务"],
  ["DESIGN_READY", "准备设计"],
  ["SPEC_READY", "生成分镜"],
  ["BUILDING", "构建视频工程"],
  ["PROJECT_READY", "工程已生成"],
  ["VALIDATING", "校验产物"],
  ["RENDERING", "写入预览占位文件"],
  ["COMPLETED", "任务完成"],
] as const;

type Stage = (typeof STAGES)[number][0] | "FAILED";

export type WorkflowState = {
  stage?: Stage;
  run_id?: string | null;
  project_path?: string | null;
  scene_count?: number;
  errors?: string[];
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

export async function streamVideoWorkflow(
  script: string,
  onState: (state: WorkflowState) => void,
): Promise<WorkflowState> {
  const response = await fetch("/agent-api/runs/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      assistant_id: __AGENT_SERVER_GRAPH_ID__,
      input: { script, design_source: "default" },
      stream_mode: "values",
      on_disconnect: "continue",
    }),
  }).catch(() => {
    throw new Error("无法连接 Agent Server，请确认服务已启动。");
  });

  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null);
    throw new Error(
      errorMessage(data) ??
        `Agent Server 请求失败（HTTP ${response.status}），请查看服务终端。`,
    );
  }
  if (!response.body) throw new Error("Agent Server 没有返回事件流。");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalState: WorkflowState = {};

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
          finalState = event.data as WorkflowState;
          onState(finalState);
        }
      }

      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }

  if (finalState.stage !== "COMPLETED" && finalState.stage !== "FAILED") {
    throw new Error("事件流已结束，Agent Server 没有返回最终状态。");
  }
  return finalState;
}
