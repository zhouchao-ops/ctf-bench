export type Parameter = {
  type: string;
  title?: string;
  default?: string | number | boolean;
  enum?: (string | number | boolean)[];
  [key: string]: unknown;
};
export type Schema = {
  type: "object";
  properties: Record<string, Parameter>;
  required?: string[];
  additionalProperties: false;
};
export type Tool = {
  name: string;
  title: string;
  description: string;
  group: string;
  command: string;
  args: (string | { when: string; args: string[] })[];
  input_schema: Schema;
  timeout: number;
  enabled: boolean;
  available?: boolean;
  missing_dependencies?: string[];
  unavailable_reasons?: string[];
  dependencies?: { apt: string[] };
  input_mode?: "argv" | "json_stdin";
  revision?: string;
  script?: string | null;
  resource_locks?: string[];
  workspace_mode?: "task" | "shared";
};
export type Toolset = { id: string; name: string; tools: string[] };
export type Source = {
  id: string;
  name: string;
  adapter: string;
  config: Record<string, unknown>;
  enabled: boolean;
  available?: boolean;
};
export type Run = {
  id: string;
  name: string;
  source: string;
  status: string;
  started_at: string;
  duration_ms: number | null;
  arguments?: unknown;
  result?: RunResult;
  task?: string;
  revision?: string;
  trace?: unknown;
};
export type RunResult = {
  id: string;
  status: "queued" | "running" | "success" | "failed" | "timeout" | "cancelled";
  stdout: string;
  stderr: string;
  duration_ms: number;
  truncated: boolean;
  output_truncated: boolean;
  stdout_bytes: number;
  stderr_bytes: number;
  interruption?: string | null;
};

export async function downloadOutput(id: string, stream: string) {
  const response = await fetch(`/api/runs/${id}/download?stream=${stream}`, {
    headers: { Authorization: `Bearer ${token.get()}` },
  });
  if (!response.ok)
    throw new Error((await response.json()).detail || "下载失败");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `${id}.${stream}.txt`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export type Status = {
  claude_enabled?: boolean;
  version: string;
  endpoint: string;
  transport: string;
  uptime: number;
  active: number;
  queued: number;
  queue_limit: number;
  concurrency: number;
  tools: number;
  enabled_tools: number;
  toolsets: number;
  knowledge_sources: number;
  stats: {
    total: number;
    success: number;
    failed: number;
    avg_duration_ms: number;
  };
};

export const token = {
  get: () => sessionStorage.getItem("toolbox-token") || "",
  set: (value: string) => sessionStorage.setItem("toolbox-token", value),
  clear: () => sessionStorage.removeItem("toolbox-token"),
};

export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token.get() ? { Authorization: `Bearer ${token.get()}` } : {}),
      ...options.headers,
    },
  });
  const body = await response.json();
  if (!response.ok) {
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : JSON.stringify(body.detail),
    );
  }
  return body as T;
}

export const json = (method: string, body?: unknown) => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
});
export const pretty = (value: unknown) => JSON.stringify(value, null, 2);
