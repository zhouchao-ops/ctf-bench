import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArrowLeft, FileText, Plus, Square } from "lucide-react";
import { toast } from "sonner";
import { api, json } from "@/lib/api";
import { downloadTaskExport, downloadTaskReport } from "@/lib/agent";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Field, Empty } from "@/components/shared";
import { TaskTerminal } from "@/components/task-terminal";

type Task = {
  id: string;
  title: string;
  prompt: string;
  model: string;
  max_turns: number;
  mode?: "terminal" | "batch";
  launch_command: string;
  status: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
  result: string;
  error: string | null;
};
type Config = {
  available: boolean;
  configured: boolean;
  model: string;
  max_turns: number;
  launch_command: string;
  startup_error: string | null;
};
const labels: Record<string, string> = {
  queued: "排队中",
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
  interrupted: "已中断",
};
const active = (status: string) => ["queued", "running"].includes(status);
const time = (value?: string | null) =>
  value ? new Date(value).toLocaleString() : "—";
function Status({ value }: { value: string }) {
  return (
    <Badge
      variant="secondary"
      className={value === "failed" ? "text-red-700" : ""}
    >
      {labels[value] || value}
    </Badge>
  );
}

function Editor({
  config,
  onClose,
  onCreated,
}: {
  config: Config;
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const [form, setForm] = useState({
    title: "",
    prompt: "",
    model: config.model,
    max_turns: 0,
    mode: "terminal",
    launch_command: config.launch_command,
  });
  const submit = useMutation({
    mutationFn: () =>
      api<Task>(
        "/claude/tasks",
        json("POST", {
          ...form,
        }),
      ),
    onSuccess: (task) => onCreated(task.id),
  });
  return (
    <Dialog open onOpenChange={onClose}>
      <DialogContent
        className="max-h-[90svh] min-w-0 grid-cols-1 overflow-y-auto sm:max-w-2xl"
        aria-describedby={undefined}
      >
        <DialogHeader>
          <DialogTitle>新建任务</DialogTitle>
        </DialogHeader>
        <form
          className="min-w-0 space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit.mutate();
          }}
        >
          <Field label="名称">
            <Input
              aria-label="名称"
              maxLength={120}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
            />
          </Field>
          <Field label="Prompt">
            <Textarea
              aria-label="Prompt"
              required
              rows={6}
              value={form.prompt}
              onChange={(e) => setForm({ ...form, prompt: e.target.value })}
            />
          </Field>
          <Field label="启动命令">
            <Textarea
              aria-label="启动命令"
              required
              rows={3}
              className="font-mono text-xs"
              value={form.launch_command}
              onChange={(e) =>
                setForm({ ...form, launch_command: e.target.value })
              }
            />
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="模型">
              <Input
                aria-label="模型"
                placeholder="默认模型"
                value={form.model}
                onChange={(e) => setForm({ ...form, model: e.target.value })}
              />
            </Field>
            <Field label="最大轮数">
              <Input aria-label="最大轮数" value="不限" readOnly />
            </Field>
          </div>
          {submit.isError && (
            <p role="alert" className="break-words text-sm text-red-700">
              {submit.error.message}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onClose}>
              取消
            </Button>
            <Button disabled={submit.isPending || !form.prompt.trim()}>
              {submit.isPending ? "提交中…" : "启动任务"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function ClaudeTasksPage({
  id,
  onNavigate,
}: {
  id?: string;
  onNavigate: (route: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [filter, setFilter] = useState("all");
  const [offset, setOffset] = useState(0);
  const client = useQueryClient();
  const config = useQuery({
    queryKey: ["claude", "status"],
    queryFn: () => api<Config>("/claude/status"),
  });
  const list = useQuery({
    queryKey: ["claude", "tasks", filter, offset],
    queryFn: () =>
      api<{ items: Task[]; total: number }>(
        `/claude/tasks?limit=20&offset=${offset}&status=${filter === "all" ? "" : filter}`,
      ),
    enabled: !id,
    refetchInterval: 3000,
  });
  const detail = useQuery({
    queryKey: ["claude", "task", id],
    queryFn: () => api<Task>(`/claude/tasks/${id}`),
    enabled: !!id,
    refetchInterval: (query) =>
      active(query.state.data?.status || "running") ? 2000 : false,
  });
  const cancel = useMutation({
    mutationFn: () => api(`/claude/tasks/${id}/cancel`, json("POST")),
    onSuccess: () => client.invalidateQueries({ queryKey: ["claude"] }),
    onError: (e) => toast.error(e.message),
  });
  const task = detail.data;
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          {id && (
            <Button
              size="icon"
              variant="ghost"
              aria-label="返回任务列表"
              onClick={() => onNavigate("claude")}
            >
              <ArrowLeft />
            </Button>
          )}
          <h1 className="text-2xl font-semibold tracking-tight">
            {id ? "任务详情" : "Claude 任务"}
          </h1>
        </div>
        {id ? (
          task && (
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                onClick={() => {
                  downloadTaskReport(task.id, true, "html").catch((error) =>
                    toast.error(error.message),
                  );
                }}
              >
                <FileText />
                下载报告
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  downloadTaskExport(task.id, true).catch((error) =>
                    toast.error(error.message),
                  );
                }}
              >
                <Archive />
                原始 ZIP
              </Button>
              {active(task.status) && (
                <Button
                  variant="outline"
                  disabled={cancel.isPending}
                  onClick={() => cancel.mutate()}
                >
                  <Square />
                  取消任务
                </Button>
              )}
            </div>
          )
        ) : (
          <Button
            disabled={!config.data?.available || !config.data?.configured}
            onClick={() => setEditing(true)}
          >
            <Plus />
            新建任务
          </Button>
        )}
      </div>
      {config.data && (!config.data.available || !config.data.configured) && (
        <p role="alert" className="text-sm text-muted-foreground">
          {!config.data.available
            ? "当前镜像未启用 Claude Code"
            : "请配置容器的模型凭据"}
        </p>
      )}
      {config.data?.startup_error && (
        <p role="alert" className="text-sm text-red-700">
          {config.data.startup_error}
        </p>
      )}
      {(config.isError || list.isError || detail.isError) && (
        <p role="alert" className="text-sm text-red-700">
          {config.error?.message ||
            list.error?.message ||
            detail.error?.message}
        </p>
      )}
      {id ? (
        task ? (
          <>
            <div className="space-y-4 rounded-xl bg-white p-5 shadow-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="break-words font-medium">{task.title}</h2>
                <Status value={task.status} />
              </div>
              <dl className="grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
                {[
                  ["模型", task.model || "默认模型"],
                  [
                    "最大轮数",
                    task.max_turns === 0 ? "不限" : String(task.max_turns),
                  ],
                  ["开始时间", time(task.started_at)],
                  ["结束时间", time(task.finished_at)],
                ].map(([name, value]) => (
                  <div key={name}>
                    <dt className="mb-1 text-muted-foreground">{name}</dt>
                    <dd className="break-all">{value}</dd>
                  </div>
                ))}
              </dl>
              <details>
                <summary className="cursor-pointer text-sm">
                  Prompt 与启动命令
                </summary>
                <pre className="mt-3 whitespace-pre-wrap break-words text-sm">
                  {task.prompt}
                </pre>
                <pre className="mt-3 whitespace-pre-wrap break-words text-xs text-muted-foreground">
                  {task.launch_command || "claude --bare"}
                </pre>
              </details>
              {task.error && (
                <p role="alert" className="text-sm text-red-700">
                  {task.error}
                </p>
              )}
            </div>
            <TaskTerminal id={task.id} />
            {task.result && (
              <section className="space-y-3 rounded-xl bg-white p-5 shadow-xs">
                <h2 className="font-medium">结果</h2>
                <p className="whitespace-pre-wrap break-words text-sm leading-6">
                  {task.result}
                </p>
              </section>
            )}
          </>
        ) : (
          <Empty>{detail.isPending ? "加载中…" : "任务不存在"}</Empty>
        )
      ) : (
        <>
          <Select
            value={filter}
            onValueChange={(v) => {
              setFilter(v);
              setOffset(0);
            }}
          >
            <SelectTrigger aria-label="任务状态" className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部状态</SelectItem>
              {Object.entries(labels).map(([key, label]) => (
                <SelectItem key={key} value={key}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <div className="divide-y divide-border/50 rounded-xl bg-white shadow-xs">
            {list.data?.items.map((item) => (
              <div
                key={item.id}
                role="button"
                tabIndex={0}
                className="flex w-full cursor-pointer flex-wrap items-center gap-3 p-5 text-left hover:bg-muted/30"
                onClick={() => onNavigate(`claude/${item.id}`)}
                onKeyDown={(event) => {
                  if (event.target !== event.currentTarget) return;
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onNavigate(`claude/${item.id}`);
                  }
                }}
              >
                <div className="min-w-0 flex-1">
                  <div className="break-words text-sm font-medium">
                    {item.title}
                  </div>
                  <div className="mt-1 text-xs text-muted-foreground">
                    {time(item.created_at)}
                  </div>
                </div>
                <Button
                  size="icon"
                  variant="outline"
                  aria-label={`下载任务报告 ${item.title}`}
                  title="下载任务报告（HTML）"
                  onClick={(event) => {
                    event.stopPropagation();
                    downloadTaskReport(item.id, true, "html").catch((error) =>
                      toast.error(error.message),
                    );
                  }}
                >
                  <FileText />
                </Button>
                <Button
                  size="icon"
                  variant="outline"
                  aria-label={`下载原始记录 ${item.title}`}
                  title="下载原始记录 ZIP"
                  onClick={(event) => {
                    event.stopPropagation();
                    downloadTaskExport(item.id, true).catch((error) =>
                      toast.error(error.message),
                    );
                  }}
                >
                  <Archive />
                </Button>
                <Status value={item.status} />
              </div>
            ))}
            {!list.data?.items.length && (
              <Empty>{list.isPending ? "加载中…" : "暂无任务"}</Empty>
            )}
          </div>
          <div className="flex items-center justify-between gap-3 text-sm text-muted-foreground">
            <span>共 {list.data?.total || 0} 条</span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                disabled={offset === 0}
                onClick={() => setOffset(offset - 20)}
              >
                上一页
              </Button>
              <Button
                variant="outline"
                disabled={offset + 20 >= (list.data?.total || 0)}
                onClick={() => setOffset(offset + 20)}
              >
                下一页
              </Button>
            </div>
          </div>
        </>
      )}
      {editing && config.data && (
        <Editor
          config={config.data}
          onClose={() => setEditing(false)}
          onCreated={(taskId) => {
            setEditing(false);
            client.invalidateQueries({ queryKey: ["claude"] });
            onNavigate(`claude/${taskId}`);
          }}
        />
      )}
    </div>
  );
}
