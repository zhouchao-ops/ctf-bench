import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { api, pretty, type Run } from "@/lib/api";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Code, Empty, StatusBadge } from "@/components/shared";

import { RunOutput } from "@/components/run-output";

export function RunsPage() {
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const runs = useQuery({
    queryKey: ["runs", page],
    queryFn: () =>
      api<{ items: Run[]; total: number }>(
        `/runs?limit=20&offset=${page * 20}`,
      ),
    refetchInterval: 3000,
  });
  const detail = useQuery({
    queryKey: ["run", selected],
    queryFn: () => api<Run>(`/runs/${selected}`),
    enabled: !!selected,
    refetchInterval: (query) =>
      ["running", "queued"].includes(query.state.data?.status || "")
        ? 500
        : false,
  });
  return (
    <>
      <div className="mb-8 flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">执行记录</h1>
        <Button variant="secondary" onClick={() => runs.refetch()}>
          <RefreshCw className={runs.isFetching ? "animate-spin" : ""} />
          刷新
        </Button>
      </div>
      <div className="rounded-xl bg-white p-2 shadow-xs">
        <Table>
          <TableHeader>
            <TableRow className="border-0">
              <TableHead className="pl-4">工具</TableHead>
              <TableHead>状态</TableHead>
              <TableHead className="hidden sm:table-cell">来源</TableHead>
              <TableHead className="hidden md:table-cell">执行时间</TableHead>
              <TableHead className="text-right pr-4">耗时</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {runs.data?.items.map((run) => (
              <TableRow key={run.id} className="h-16 border-0">
                <TableCell className="pl-4">
                  <button
                    className="font-mono text-xs hover:underline"
                    onClick={() => setSelected(run.id)}
                  >
                    {run.name}
                  </button>
                </TableCell>
                <TableCell>
                  <StatusBadge value={run.status} />
                </TableCell>
                <TableCell className="hidden text-xs text-muted-foreground sm:table-cell">
                  {run.source === "mcp" ? "MCP" : "管理面板"}
                </TableCell>
                <TableCell className="hidden text-xs text-muted-foreground md:table-cell">
                  {new Date(run.started_at).toLocaleString("zh-CN", {
                    hour12: false,
                  })}
                </TableCell>
                <TableCell className="pr-4 text-right text-xs tabular-nums text-muted-foreground">
                  {run.duration_ms === null ? "—" : `${run.duration_ms} ms`}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {runs.error && <Empty>{runs.error.message}</Empty>}
        {runs.data?.total === 0 && <Empty>暂无执行记录</Empty>}
        <div className="flex items-center justify-between p-4 text-xs text-muted-foreground">
          <span>{runs.data?.total ?? 0} 条记录</span>
          <div className="flex items-center gap-2">
            <Button
              aria-label="上一页"
              size="icon"
              variant="ghost"
              disabled={page === 0}
              onClick={() => setPage((p) => p - 1)}
            >
              <ChevronLeft />
            </Button>
            <span>{page + 1}</span>
            <Button
              aria-label="下一页"
              size="icon"
              variant="ghost"
              disabled={(page + 1) * 20 >= (runs.data?.total || 0)}
              onClick={() => setPage((p) => p + 1)}
            >
              <ChevronRight />
            </Button>
          </div>
        </div>
      </div>
      <Sheet
        open={!!selected}
        onOpenChange={(value) => !value && setSelected(null)}
      >
        <SheetContent
          aria-describedby={undefined}
          className="w-full overflow-y-auto sm:max-w-xl"
        >
          <SheetHeader>
            <SheetTitle>执行详情</SheetTitle>
          </SheetHeader>
          <div className="space-y-5 px-6 pb-8">
            {detail.data ? (
              <>
                <RunOutput
                  result={
                    detail.data.result || {
                      id: detail.data.id,
                      status: detail.data.status as "running",
                      stdout: "",
                      stderr: "",
                      duration_ms: 0,
                      truncated: false,
                      output_truncated: false,
                      stdout_bytes: 0,
                      stderr_bytes: 0,
                    }
                  }
                />
                <Code
                  value={pretty({
                    arguments: detail.data.arguments,
                    task: detail.data.task,
                    trace: detail.data.trace,
                    revision: detail.data.revision,
                  })}
                />
              </>
            ) : (
              <Empty>{detail.error?.message || "加载中"}</Empty>
            )}
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
