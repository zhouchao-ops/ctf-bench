import { useQuery } from "@tanstack/react-query";
import { RefreshCw, ArrowUpRight } from "lucide-react";
import { api, type Status, type Run } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Empty, StatusBadge } from "@/components/shared";

type Overview = {
  resources: {
    platform: string;
    architecture: string;
    cpu_count: number;
    load_average: number[] | null;
    memory_bytes: number | null;
    memory_limit_bytes: number | null;
    disk_used_bytes: number;
    disk_total_bytes: number;
  };
  trend: { hour: string; total: number; success: number; failed: number }[];
  tasks: { id: string; active: number }[];
  recent: Run[];
  evolution: {
    queued: number;
    review: number;
    published: number;
    experiences: number;
    verified: number;
  };
  worker_configured: boolean;
  split_auth: boolean;
  console_no_auth: boolean;
};
const bytes = (n: number | null) =>
  n === null ? "—" : `${(n / 1024 ** 3).toFixed(1)} GB`;
function uptime(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  return minutes < 60
    ? `${minutes} 分钟`
    : minutes < 1440
      ? `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分钟`
      : `${Math.floor(minutes / 1440)} 天 ${Math.floor(minutes / 60) % 24} 小时`;
}
export function OverviewPage({ status }: { status?: Status }) {
  const query = useQuery({
    queryKey: ["overview"],
    queryFn: () => api<Overview>("/overview"),
    refetchInterval: 5000,
  });
  if (query.isPending) return <Skeleton className="h-96" />;
  if (query.isError)
    return (
      <div role="alert" className="space-y-4">
        <p>{query.error.message}</p>
        <Button onClick={() => query.refetch()}>重试</Button>
      </div>
    );
  const data = query.data;
  const completed = (status?.stats.success ?? 0) + (status?.stats.failed ?? 0);
  const hours = Array.from({ length: 24 }, (_, index) => {
    const date = new Date();
    date.setUTCMinutes(0, 0, 0);
    date.setUTCHours(date.getUTCHours() - 23 + index);
    const row = data.trend.find(
      (item) => item.hour === date.toISOString().slice(0, 13),
    );
    return {
      date,
      total: row?.total ?? 0,
      success: row?.success ?? 0,
      failed: row?.failed ?? 0,
    };
  });
  const max = Math.max(1, ...hours.map((h) => h.total));
  return (
    <div className="space-y-7">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">概览</h1>
        <Button
          variant="ghost"
          size="sm"
          disabled={query.isFetching}
          onClick={() => query.refetch()}
        >
          <RefreshCw className={query.isFetching ? "animate-spin" : ""} />
          刷新
        </Button>
      </div>
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {[
          [
            "调用记录",
            status?.stats.total ?? "—",
            `${status?.stats.failed ?? 0} 次失败`,
          ],
          [
            "成功率",
            completed
              ? `${(((status?.stats.success ?? 0) / completed) * 100).toFixed(1)}%`
              : "—",
            "已完成调用",
          ],
          [
            "正在执行",
            status?.active ?? "—",
            `排队 ${status?.queued ?? 0} · 并发上限 ${status?.concurrency ?? "—"}`,
          ],
          [
            "运行时间",
            status ? uptime(status.uptime) : "—",
            `v${status?.version ?? "—"}`,
          ],
        ].map(([label, value, detail]) => (
          <div key={label} className="rounded-xl bg-white p-5 shadow-xs">
            <div className="text-xs text-muted-foreground">{label}</div>
            <div className="my-4 text-2xl font-medium tracking-tight tabular-nums">
              {value}
            </div>
            <div className="text-xs text-muted-foreground">{detail}</div>
          </div>
        ))}
      </div>
      <div className="grid gap-5 xl:grid-cols-3">
        <section className="rounded-xl bg-white p-6 shadow-xs xl:col-span-2">
          <div className="mb-8 flex items-center justify-between">
            <h2 className="text-sm font-medium">调用趋势</h2>
            <span className="text-xs text-muted-foreground">
              24 小时 · {hours.reduce((n, h) => n + h.total, 0)} 次
            </span>
          </div>
          <div
            role="img"
            aria-label="最近 24 小时调用趋势"
            className="flex h-40 items-end gap-1.5 sm:gap-2"
          >
            {hours.map((h) => (
              <div
                key={h.date.toISOString()}
                className="flex h-full flex-1 items-end"
                title={`${h.date.toLocaleString()} · ${h.total} 次调用 · ${h.failed} 次失败`}
              >
                <div
                  className="w-full rounded-t-sm bg-neutral-500"
                  style={{
                    height: `${Math.max(2, (h.total / max) * 100)}%`,
                    opacity: h.total ? 1 : 0.12,
                  }}
                />
              </div>
            ))}
          </div>
          <div className="mt-3 flex justify-between text-[11px] text-muted-foreground">
            <span>
              {hours[0].date.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
            <span>现在</span>
          </div>
        </section>
        <section className="rounded-xl bg-white p-6 shadow-xs">
          <h2 className="mb-6 text-sm font-medium">系统资源</h2>
          <dl className="space-y-5 text-xs">
            {[
              [
                "系统",
                `${data.resources.platform} · ${data.resources.architecture}`,
              ],
              ["处理器", `${data.resources.cpu_count ?? "—"} 核`],
              [
                "主机负载 · 1 分钟",
                data.resources.load_average?.[0].toFixed(2) ?? "—",
              ],
              [
                "容器内存",
                `${bytes(data.resources.memory_bytes)} / ${bytes(data.resources.memory_limit_bytes)}`,
              ],
              [
                "数据盘",
                `${bytes(data.resources.disk_used_bytes)} / ${bytes(data.resources.disk_total_bytes)}`,
              ],
            ].map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="text-right tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          [
            "工具",
            `${status?.enabled_tools ?? 0} / ${status?.tools ?? 0}`,
            "tools",
          ],
          ["任务目录", data.tasks.length, "runs"],
          [
            "已验证经验",
            `${data.evolution.verified} / ${data.evolution.experiences}`,
            "experiences",
          ],
        ].map(([label, value, path]) => (
          <a
            key={label}
            href={`#${path}`}
            className="rounded-xl bg-white p-5 shadow-xs"
          >
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              {label}
              <ArrowUpRight className="size-3.5" />
            </div>
            <div className="mt-4 text-xl font-medium tabular-nums">{value}</div>
          </a>
        ))}
      </div>
      <section className="overflow-hidden rounded-xl bg-white shadow-xs">
        <div className="flex items-center justify-between p-6">
          <h2 className="text-sm font-medium">最近执行</h2>
          <Button variant="ghost" size="sm" asChild>
            <a href="#runs">
              查看全部
              <ArrowUpRight />
            </a>
          </Button>
        </div>
        <Table>
          <TableHeader>
            <TableRow className="border-0 bg-neutral-50">
              <TableHead className="pl-6">工具</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>耗时</TableHead>
              <TableHead className="pr-6 text-right">时间</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.recent.map((run) => (
              <TableRow key={run.id} className="h-16 border-0">
                <TableCell className="pl-6 font-mono text-xs">
                  {run.name}
                </TableCell>
                <TableCell>
                  <StatusBadge value={run.status} />
                </TableCell>
                <TableCell className="text-xs tabular-nums">
                  {run.duration_ms === null ? "—" : `${run.duration_ms} ms`}
                </TableCell>
                <TableCell className="pr-6 text-right text-xs text-muted-foreground">
                  {new Date(run.started_at).toLocaleString()}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {!data.recent.length && <Empty>暂无执行记录</Empty>}
      </section>
      <div className="flex flex-wrap gap-3">
        <Badge variant="secondary">
          {data.console_no_auth
            ? "免登录工作空间"
            : data.split_auth
              ? "权限已分离"
              : "统一访问令牌"}
        </Badge>
        <Badge variant="secondary">
          {data.worker_configured ? "评测 Worker 已配置" : "评测 Worker 未配置"}
        </Badge>
        <span className="ml-auto text-xs text-muted-foreground">
          更新于 {new Date(query.dataUpdatedAt).toLocaleTimeString()}
        </span>
      </div>
    </div>
  );
}
