export const STAGES = [
  ["RECEIVED", "接收任务"],
  ["WAITING_FOR_DESIGN", "等待设计选择"],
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
  thread_id?: string | null;
  run_id?: string | null;
  errors?: string[];
};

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

export async function streamVideoWorkflow(
  script: string,
  onState: (state: WorkflowState) => void,
): Promise<DesignPrompt> {
  const threadResponse = await requestAgentServer("/threads", {
    metadata: {
      graph_id: __AGENT_SERVER_GRAPH_ID__,
      __name__: "视频设计选择",
    },
  });
  const thread = (await threadResponse.json()) as { thread_id?: string };
  if (!thread.thread_id) throw new Error("Agent Server 没有返回 Thread ID。");

  const threadPath = `/threads/${encodeURIComponent(thread.thread_id)}`;
  const response = await requestAgentServer(`${threadPath}/runs/stream`, {
    assistant_id: __AGENT_SERVER_GRAPH_ID__,
    input: { script },
    stream_mode: "values",
    on_disconnect: "continue",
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

  const stateResponse = await requestAgentServer(`${threadPath}/state`);
  const threadState = (await stateResponse.json()) as ThreadState;
  const state = threadState.values;
  if (state) onState(state);
  if (state?.stage === "FAILED") {
    throw new Error(state.errors?.join("\n") || "任务执行失败，请查看 Agent Server 终端。");
  }
  if (state?.stage !== "WAITING_FOR_DESIGN") {
    throw new Error("工作流没有停在设计选择阶段。");
  }
  const prompt = threadState.interrupts?.map((item) => item.value).find(isDesignPrompt);
  if (!prompt) throw new Error("Agent Server 没有返回有效的设计选项。");
  return prompt;
}
