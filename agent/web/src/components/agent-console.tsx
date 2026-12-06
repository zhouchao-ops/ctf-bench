import { useEffect, useRef, useState } from "react";
import { ArrowDown, Check, Copy, Terminal, WifiOff } from "lucide-react";
import type { AgentEvent } from "@/lib/agent";

export function AgentConsole({
  events,
  connected,
  error,
  active,
  onRetry,
}: {
  events: AgentEvent[];
  connected: boolean;
  error?: string;
  active?: boolean;
  onRetry: () => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState("");
  const rows: AgentEvent[] = [];
  for (const event of events) {
    const last = rows.at(-1);
    if (last?.kind === "text" && event.kind === "text") last.text += event.text;
    else rows.push({ ...event });
  }
  useEffect(() => {
    if (follow && viewport.current)
      viewport.current.scrollTop = viewport.current.scrollHeight;
  }, [events, follow]);
  return (
    <section className="agent-console" aria-label="启明交互终端">
      <div className="console-toolbar">
        <div>
          <Terminal size={15} />
          <span>启明交互终端</span>
          <span className="console-tag">LIVE</span>
        </div>
        <button
          title="复制终端记录"
          aria-label="复制终端记录"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(
                rows
                  .map((x) => `${x.tool ? `[${x.tool}] ` : ""}${x.text}`)
                  .join("\n"),
              );
              setCopied(true);
              setCopyError("");
              setTimeout(() => setCopied(false), 1800);
            } catch {
              setCopyError("复制失败，请手动选择终端文本");
            }
          }}
        >
          {copied ? <Check size={15} /> : <Copy size={15} />}
        </button>
      </div>
      <div
        ref={viewport}
        className="console-body"
        role="log"
        aria-label="实时执行记录"
        aria-live="off"
        onScroll={() => {
          const el = viewport.current!;
          setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < 50);
        }}
      >
        <div className="console-intro">
          <span className="console-mark">✦</span>
          <div>
            <strong>启明</strong>
          </div>
        </div>
        <div className="console-divider">执行记录</div>
        {rows.length === 0 && (
          <div className="console-empty">
            <span>01</span>
            <div>
              <p>等待任务指令</p>
            </div>
          </div>
        )}
        {rows.map((event) => (
          <div
            className={`console-event event-${event.kind} event-${event.state}`}
            key={event.id}
          >
            <time>
              {new Date(event.at).toLocaleTimeString("zh-CN", {
                hour12: false,
              })}
            </time>
            <div>
              <span className="event-prefix">
                {event.kind === "tool"
                  ? "↗ 工具调用"
                  : event.kind === "text"
                    ? "启明"
                    : event.kind === "submission"
                      ? "◇ 提交反馈"
                      : "· 系统"}
              </span>
              {event.tool && (
                <code className="event-tool">
                  {event.tool.replace(/^mcp__[^_]+__/, "")}
                </code>
              )}
              <OutputText text={event.text} />
            </div>
          </div>
        ))}
        {active && (
          <div className="console-working">
            <i />
            <i />
            <i />
            <span>执行中</span>
          </div>
        )}
      </div>
      {!follow && (
        <button className="console-follow" onClick={() => setFollow(true)}>
          <ArrowDown size={13} />
          回到最新
        </button>
      )}
      <div className="console-footer">
        <span className={error ? "console-offline" : ""}>
          {error ? <WifiOff size={12} /> : <i />}
          {error
            ? "连接中断 · 正在重连"
            : connected
              ? "事件通道已连接"
              : "等待会话"}
        </span>
        <span>
          UTF-8 <b>·</b> {events.length} EVENTS
        </span>
      </div>
      {error && (
        <button className="console-error" onClick={onRetry}>
          {error} · 点击重新连接
        </button>
      )}
      {copyError && (
        <p role="alert" className="console-error">
          {copyError}
        </p>
      )}
    </section>
  );
}

function OutputText({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false);
  const content = text.replace(/claude(?:[- ]code)?|anthropic/gi, "启明");
  const long = content.length > 2400;
  return (
    <>
      <p>{long && !expanded ? content.slice(0, 2400) + "…" : content}</p>
      {long && (
        <button
          type="button"
          className="text-xs underline underline-offset-4"
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "收起内容" : "展开完整内容"}
        </button>
      )}
    </>
  );
}
