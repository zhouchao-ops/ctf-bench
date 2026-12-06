import { RefreshCw } from "lucide-react";
import type { Status } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

function duration(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} 分钟`;
  return `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分钟`;
}
export function SystemPage({
  status,
  error,
  loading,
  refreshing,
  onRefresh,
}: {
  status?: Status;
  error: boolean;
  loading: boolean;
  refreshing: boolean;
  onRefresh: () => void;
}) {
  const rows = status
    ? [
        ["服务版本", `v${status.version}`],
        ["运行时间", duration(status.uptime)],
        ["MCP 地址", status.endpoint],
        ["传输协议", status.transport],
        ["执行中", `${status.active} / ${status.concurrency}`],
        ["排队中", `${status.queued} / ${status.queue_limit}`],
        ["启用工具", `${status.enabled_tools} / ${status.tools}`],
        ["工具集", status.toolsets],
        ["知识源", status.knowledge_sources],
      ]
    : [];
  return (
    <div className="max-w-3xl space-y-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">系统状态</h1>
        <Button variant="outline" disabled={refreshing} onClick={onRefresh}>
          <RefreshCw className={refreshing ? "animate-spin" : ""} />
          刷新
        </Button>
      </div>
      <div className="rounded-xl bg-white p-6 shadow-xs">
        <div className="flex items-center justify-between gap-4">
          <h2 className="font-medium">MCP 服务</h2>
          <span className={error ? "text-sm text-red-700" : "text-sm"}>
            {loading ? "连接中…" : error ? "连接中断" : "在线"}
          </span>
        </div>
        {error && (
          <p role="alert" className="mt-4 text-sm text-muted-foreground">
            无法连接服务，请检查容器状态后刷新。
          </p>
        )}
        {loading ? (
          <Skeleton className="mt-6 h-64 w-full" />
        ) : (
          !error && (
            <dl className="mt-6 divide-y divide-border/60">
              {rows.map(([name, value]) => (
                <div
                  key={name}
                  className="grid gap-1 py-3 text-sm sm:grid-cols-[8rem_1fr] sm:gap-6"
                >
                  <dt className="text-muted-foreground">{name}</dt>
                  <dd className="break-all">{value}</dd>
                </div>
              ))}
            </dl>
          )
        )}
      </div>
    </div>
  );
}
