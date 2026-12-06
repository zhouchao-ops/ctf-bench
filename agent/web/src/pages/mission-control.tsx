import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  CheckCheck,
  CircleHelp,
  Archive,
  Clock3,
  Cpu,
  Expand,
  FileText,
  Plus,
  Search,
  Send,
  Square,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { api, json, type Status } from "@/lib/api";
import {
  downloadTaskExport,
  downloadTaskReport,
  isActive,
  stateInfo,
  taskLabels,
  useActivity,
  type AgentConfig,
  type AgentTask,
  type AvatarState,
} from "@/lib/agent";
import { DigitalAgent } from "@/components/digital-agent";
import { AgentConsole } from "@/components/agent-console";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";

export function MissionControl({
  id,
  onNavigate,
  status,
}: {
  id?: string;
  onNavigate: (route: string) => void;
  status?: Status;
}) {
  const client = useQueryClient();
  const [prompt, setPrompt] = useState("");
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [floating, setFloating] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const config = useQuery({
    queryKey: ["agent-config"],
    queryFn: () => api<AgentConfig>("/agent/status"),
    refetchInterval: 10000,
  });
  const list = useQuery({
    queryKey: ["agent-tasks"],
    queryFn: () => api<{ items: AgentTask[]; total: number }>("/agent/tasks"),
    refetchInterval: 2000,
  });
  const detail = useQuery({
    queryKey: ["agent-task", id],
    queryFn: () => api<AgentTask>(`/agent/tasks/${id}`),
    enabled: !!id,
    refetchInterval: 2000,
  });
  const live = useActivity(id);
  const task = detail.data;
  const tasks = list.data?.items || [];
  const busy = isActive(task);
  const ready = config.data?.available && config.data?.configured;
  const create = useMutation({
    mutationFn: () =>
      api<AgentTask>(
        id ? `/agent/tasks/${id}/continue` : "/agent/tasks",
        json("POST", { prompt }),
      ),
    onSuccess: (item) => {
      setPrompt("");
      client.invalidateQueries({ queryKey: ["agent-tasks"] });
      onNavigate(`agent/${item.id}`);
    },
  });
  const cancel = useMutation({
    mutationFn: () => api(`/agent/tasks/${id}/cancel`, json("POST")),
    onSuccess: () => {
      setConfirmCancel(false);
      client.invalidateQueries({ queryKey: ["agent-task", id] });
      client.invalidateQueries({ queryKey: ["agent-tasks"] });
    },
  });
  const compact = useMutation({
    mutationFn: () =>
      api<AgentTask>(
        `/agent/tasks/${id}/continue`,
        json("POST", { prompt: "/compact" }),
      ),
    onSuccess: (item) => {
      client.invalidateQueries({ queryKey: ["agent-tasks"] });
      onNavigate(`agent/${item.id}`);
    },
  });
  useEffect(() => {
    setConfirmCancel(false);
    create.reset();
  }, [id]);
  const events = live.events;
  const state: AvatarState = live.error
    ? "idle"
    : events.at(-1)?.state || (task?.status === "running" ? "reading" : "idle");
  const visible = tasks.filter(
    (x) =>
      (filter === "all" ||
        (filter === "active" ? isActive(x) : x.status === "completed")) &&
      x.title.toLowerCase().includes(search.toLowerCase()),
  );
  const running = tasks.filter(isActive).length;
  const completed = tasks.filter((x) => x.status === "completed").length;
  const newTask = () => {
    onNavigate("agent");
    setPrompt("");
    create.reset();
    document.getElementById("mission-prompt")?.focus();
  };
  return (
    <div className="mission-page">
      <div className="mission-heading">
        <div>
          <h1>启明</h1>
          <p>面向复杂网络环境的自主漏洞挖掘与风险验证智能体</p>
        </div>
        <button className="qm-button secondary" onClick={newTask}>
          <Plus size={15} /> 新建任务
        </button>
      </div>
      <div className="mission-stats">
        {[
          {
            icon: Activity,
            label: "活跃任务",
            value: running,
            unit: "进行中",
          },
          {
            icon: CheckCheck,
            label: "已完成任务",
            value: completed,
            unit: "/ " + tasks.length,
          },
          {
            icon: Cpu,
            label: "启用工具",
            value: status?.enabled_tools ?? "—",
            unit: "TOOLS",
          },
          {
            icon: Clock3,
            label: "服务状态",
            value: config.isError
              ? "离线"
              : ready
                ? "就绪"
                : config.isPending
                  ? "连接中"
                  : "待配置",
            unit: "",
          },
        ].map((item, i) => (
          <div className="mission-stat" key={item.label}>
            <div className="stat-label">
              <span>{item.label}</span>
              <item.icon size={16} />
            </div>
            <div className={`stat-value stat-${i}`}>
              {item.value}
              <small>{item.unit}</small>
            </div>
          </div>
        ))}
      </div>
      <div className="mission-grid">
        <section className="task-panel">
          <div className="section-topline">
            <h2>
              任务空间 <span>{list.data?.total ?? 0}</span>
            </h2>
            <button
              className="icon-button"
              aria-label="新建任务"
              onClick={newTask}
            >
              <Plus size={18} />
            </button>
          </div>
          <label className="task-search">
            <Search size={14} />
            <input
              placeholder="搜索任务…"
              aria-label="搜索任务"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <kbd>⌕</kbd>
          </label>
          <div className="task-filters">
            {[
              ["all", "全部"],
              ["active", "进行中"],
              ["completed", "已完成"],
            ].map(([value, label]) => (
              <button
                key={value}
                className={filter === value ? "active" : ""}
                onClick={() => setFilter(value)}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="task-list">
            {list.isError ? (
              <div className="task-empty">
                <p role="alert">任务列表加载失败</p>
                <button onClick={() => list.refetch()}>重试</button>
              </div>
            ) : list.isPending ? (
              <div className="task-empty">正在读取任务…</div>
            ) : visible.length === 0 ? (
              <div className="task-empty">
                <div className="task-empty-icon">
                  <Plus size={24} />
                </div>
                <strong>
                  {search || filter !== "all" ? "没有匹配的任务" : "暂无任务"}
                </strong>
                {!search && filter === "all" && (
                  <button onClick={newTask}>
                    创建任务 <ArrowRight size={13} />
                  </button>
                )}
              </div>
            ) : (
              visible.map((item) => (
                <div
                  key={item.id}
                  role="button"
                  tabIndex={0}
                  className={`task-card ${id === item.id ? "active" : ""}`}
                  onClick={() => {
                    onNavigate(`agent/${item.id}`);
                  }}
                  onKeyDown={(event) => {
                    if (event.target !== event.currentTarget) return;
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onNavigate(`agent/${item.id}`);
                    }
                  }}
                >
                  <div className="task-card-meta">
                    <span className={`task-status ${item.status}`}>
                      <i />
                      {taskLabels[item.status] || item.status}
                    </span>
                    <span>
                      {new Date(item.created_at).toLocaleDateString("zh-CN", {
                        month: "2-digit",
                        day: "2-digit",
                      })}
                    </span>
                  </div>
                  <strong>{item.title}</strong>
                  <div className="task-card-bottom">
                    <span className="task-card-id">
                      <code>#{(item.root_id || item.id).slice(0, 8)}</code>
                      {item.turn_count && item.turn_count > 1 ? (
                        <span className="task-card-turns">
                          {item.turn_count} 轮
                        </span>
                      ) : null}
                    </span>
                    <span className="task-card-actions">
                      <button
                        type="button"
                        className="task-card-export"
                        aria-label={`下载任务报告 ${item.title}`}
                        title="下载任务报告（HTML）"
                        onClick={(event) => {
                          event.stopPropagation();
                          downloadTaskReport(item.id, true, "html").catch((error) =>
                            toast.error(error.message),
                          );
                        }}
                      >
                        <FileText size={13} />
                      </button>
                      <button
                        type="button"
                        className="task-card-export"
                        aria-label={`下载原始记录 ${item.title}`}
                        title="下载原始记录 ZIP"
                        onClick={(event) => {
                          event.stopPropagation();
                          downloadTaskExport(item.id, true).catch((error) =>
                            toast.error(error.message),
                          );
                        }}
                      >
                        <Archive size={13} />
                      </button>
                      <ArrowUpRight size={14} />
                    </span>
                  </div>
                </div>
              ))
            )}
          </div>
          <div className="task-panel-bottom">
            <span>
              <i /> 任务状态自动同步
            </span>
            <button onClick={newTask}>
              <Plus size={13} />
              新建
            </button>
          </div>
        </section>
        <div className="execution-column">
          <div className="execution-heading">
            <div>
              <span className="execution-dot" />
              <h2>{task?.title || "新的任务会话"}</h2>
            </div>
            <span>{task ? taskLabels[task.status] : "READY"}</span>
          </div>
          {task?.mode === "terminal" && (
            <div className="runtime-note">历史终端任务，仅显示任务状态。</div>
          )}
          {detail.error && (
            <p className="mission-error" role="alert">
              {detail.error.message}
            </p>
          )}
          <AgentConsole
            events={events}
            connected={live.connected}
            error={live.error}
            active={busy}
            onRetry={live.retry}
          />
          <form
            className="prompt-box"
            onSubmit={(e) => {
              e.preventDefault();
              if (prompt.trim() && !busy && ready) create.mutate();
            }}
          >
            <textarea
              id="mission-prompt"
              aria-label="任务指令"
              placeholder={
                id
                  ? "任务完成后，输入追加指令继续探索…"
                  : "描述任务目标，或粘贴需要分析的题目…"
              }
              value={prompt}
              maxLength={65536}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <div className="prompt-actions">
              <span>
                <span className="prompt-model-dot" />
                {config.data?.model || "启明 Agent"} <b>·</b>{" "}
                {busy ? "执行中" : "自主执行"}
              </span>
              <div>
                {!!id && task && (
                  <>
                    <button
                      type="button"
                      className="qm-button secondary"
                      onClick={() => {
                        downloadTaskReport(task.id, true, "html").catch((error) =>
                          toast.error(error.message),
                        );
                      }}
                    >
                      <FileText size={13} />
                      下载报告
                    </button>
                    <button
                      type="button"
                      className="qm-button secondary"
                      onClick={() => {
                        downloadTaskExport(task.id, true).catch((error) =>
                          toast.error(error.message),
                        );
                      }}
                    >
                      <Archive size={13} />
                      原始 ZIP
                    </button>
                  </>
                )}
                {!!id && !busy && ready && (
                  <button
                    type="button"
                    className="qm-button secondary"
                    disabled={compact.isPending || create.isPending || !task}
                    onClick={() => compact.mutate()}
                  >
                    压缩上下文
                  </button>
                )}
                <kbd>⌘ / Ctrl + Enter</kbd>
                {busy ? (
                  <button
                    type="button"
                    className="stop-button"
                    onClick={() => setConfirmCancel(true)}
                  >
                    <Square size={13} />
                    停止
                  </button>
                ) : (
                  <button
                    className="send-button"
                    disabled={
                      !prompt.trim() ||
                      !ready ||
                      create.isPending ||
                      compact.isPending ||
                      (!!id && !task)
                    }
                    aria-label="发送任务"
                  >
                    <Send size={15} />
                  </button>
                )}
              </div>
            </div>
          </form>
          {(create.error || cancel.error || compact.error) && (
            <p className="mission-error" role="alert">
              {(create.error || cancel.error || compact.error)?.message}
            </p>
          )}
          {task?.error && (
            <p className="mission-error" role="alert">
              {task.error}
            </p>
          )}
          {!ready && (
            <p className="runtime-note">
              <CircleHelp size={13} />
              {config.isError
                ? "无法连接智能体服务，请检查服务状态。"
                : "请先配置模型服务与运行环境。"}
              <button
                type="button"
                onClick={() => onNavigate("settings/model")}
              >
                模型设置
              </button>
            </p>
          )}
        </div>
        <aside className="companion-panel">
          <div className="section-topline">
            <h2>数字人伙伴</h2>
            <button
              className="icon-button"
              aria-label="展开数字人"
              onClick={() => setFullscreen(true)}
            >
              <Expand size={15} />
            </button>
          </div>
          <div className="companion-name">
            <div className="companion-monogram">启</div>
            <div>
              <strong>启明</strong>
            </div>
            <span className="companion-online">
              {live.error || config.isError
                ? "离线"
                : ready
                  ? "在线"
                  : "待连接"}
            </span>
          </div>
          <DigitalAgent state={state} />
          <div
            className="avatar-state-grid"
            role="list"
            aria-label="数字人状态"
          >
            {Object.entries(stateInfo).map(([value, info]) => (
              <span
                key={value}
                role="listitem"
                aria-current={state === value ? "step" : undefined}
                className={state === value ? "active" : ""}
              >
                <i style={{ background: info.color }} />
                {info.label}
              </span>
            ))}
          </div>
          {live.error && (
            <div className="companion-note">连接恢复后继续同步状态</div>
          )}
          <button
            className="float-toggle"
            onClick={() => setFloating(!floating)}
          >
            <Expand size={14} />
            {floating ? "收起悬浮伙伴" : "开启悬浮伙伴"}
            <ArrowUpRight size={14} />
          </button>
        </aside>
      </div>
      {floating && (
        <div className="floating-companion">
          <button aria-label="关闭悬浮伙伴" onClick={() => setFloating(false)}>
            <X size={15} />
          </button>
          <DigitalAgent state={state} compact />
          <span>启明</span>
        </div>
      )}
      <Dialog open={fullscreen} onOpenChange={setFullscreen}>
        <DialogContent
          className="qm-avatar-fullscreen"
          style={{
            width: "100vw",
            maxWidth: "100vw",
            height: "100svh",
            borderRadius: 0,
          }}
        >
          <DialogHeader>
            <DialogTitle>启明 · 数字人伙伴</DialogTitle>
            <DialogDescription className="sr-only">
              当前任务的数字人状态
            </DialogDescription>
          </DialogHeader>
          <DigitalAgent state={state} />
          <button
            className="qm-button secondary"
            aria-label="退出数字人全屏"
            onClick={() => setFullscreen(false)}
          >
            返回调度工作台
          </button>
        </DialogContent>
      </Dialog>
      <Dialog open={confirmCancel} onOpenChange={setConfirmCancel}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>停止当前任务？</DialogTitle>
            <DialogDescription>
              执行中的任务会终止，已产生的记录仍可查看。
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-3 pt-3">
            <button
              className="qm-button secondary"
              onClick={() => setConfirmCancel(false)}
            >
              继续执行
            </button>
            <button
              className="qm-button"
              disabled={cancel.isPending}
              onClick={() => cancel.mutate()}
            >
              确认停止
            </button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
