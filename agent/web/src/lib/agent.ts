import { useEffect, useRef, useState } from "react";
import { api, token } from "./api";

export type AvatarState =
  "idle" | "thinking" | "reading" | "hint" | "acting" | "success" | "failure";
export type AgentEvent = {
  id: number;
  at: string;
  state: AvatarState;
  kind: string;
  text: string;
  tool?: string;
};
export type AgentTask = {
  id: string;
  title: string;
  prompt?: string;
  status: string;
  mode?: string;
  created_at: string;
  started_at?: string;
  finished_at?: string;
  result?: string;
  error?: string;
  parent_id?: string;
  root_id?: string;
  turn_count?: number;
};
export type AgentConfig = {
  available: boolean;
  configured: boolean;
  startup_error?: string;
  model?: string;
};
export const stateInfo: Record<
  AvatarState,
  { label: string; description: string; color: string }
> = {
  idle: {
    label: "待机",
    description: "准备就绪，等待下一次探索",
    color: "#54b9ae",
  },
  thinking: {
    label: "思考",
    description: "分析线索，推演解题路径",
    color: "#d5a54f",
  },
  reading: {
    label: "读题",
    description: "读取任务，理解目标与约束",
    color: "#549fd7",
  },
  hint: {
    label: "获取提示",
    description: "检索知识，寻找新的突破口",
    color: "#9980d6",
  },
  acting: {
    label: "场景操作",
    description: "调用工具，逐步验证方案",
    color: "#27b6cf",
  },
  success: {
    label: "提交成功",
    description: "Flag 校验通过，任务达成",
    color: "#27b489",
  },
  failure: {
    label: "提交失败",
    description: "检查反馈，准备再次尝试",
    color: "#e27e81",
  },
};
export const taskLabels: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  completed: "已完成",
  failed: "执行异常",
  cancelled: "已取消",
  interrupted: "已中断",
};
export const isActive = (task?: AgentTask) =>
  !!task && ["queued", "running"].includes(task.status);

export function useActivity(id?: string) {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const cursor = useRef(0);
  useEffect(() => {
    setEvents([]);
    setError("");
    setConnected(false);
    cursor.current = 0;
    if (!id) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    const poll = async () => {
      let delay = 650;
      try {
        const data = await api<{
          items: AgentEvent[];
          cursor: number;
          done: boolean;
        }>(`/agent/tasks/${id}/activity?after=${cursor.current}`, {
          signal: controller.signal,
        });
        if (stopped) return;
        cursor.current = data.cursor;
        setConnected(true);
        setError("");
        if (data.items.length)
          setEvents((previous) => [...previous, ...data.items].slice(-2000));
        if (data.done && data.items.length < 200) return;
        if (data.items.length === 200) delay = 20;
      } catch (e) {
        if (stopped) return;
        setConnected(false);
        setError((e as Error).message);
        delay = 2000;
      }
      if (!stopped) timer = setTimeout(poll, delay);
    };
    void poll();
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, attempt]);
  return { events, connected, error, retry: () => setAttempt((x) => x + 1) };
}

const exportHeaders = () =>
  token.get() ? { Authorization: `Bearer ${token.get()}` } : undefined;

async function saveBlob(response: Response, fallback: string): Promise<void> {
  if (!response.ok) {
    let detail = "下载失败";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep the default message
    }
    throw new Error(detail);
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  const disposition = response.headers.get("content-disposition") || "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  link.download = match?.[1] || fallback;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadTaskExport(
  id: string,
  chain = false,
): Promise<void> {
  const response = await fetch(
    `/api/agent/tasks/${id}/export${chain ? "?chain=true" : ""}`,
    { headers: exportHeaders() },
  );
  await saveBlob(
    response,
    `${chain ? "qiming-session" : "qiming-task"}-${id}.zip`,
  );
}

export async function downloadTaskReport(
  id: string,
  chain = true,
  format: "md" | "html" = "html",
): Promise<void> {
  const response = await fetch(
    `/api/agent/tasks/${id}/export?chain=${chain ? "true" : "false"}&format=${format}`,
    { headers: exportHeaders() },
  );
  await saveBlob(response, `qiming-report-${id}.${format}`);
}
