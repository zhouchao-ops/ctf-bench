import { Download } from "lucide-react";
import { toast } from "sonner";
import { downloadOutput, pretty, type RunResult } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Code, StatusBadge } from "@/components/shared";

export function RunOutput({ result }: { result: RunResult }) {
  const active = ["queued", "running"].includes(result.status);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <StatusBadge value={result.status} />
        <span className="text-xs text-muted-foreground">
          {result.duration_ms} ms{result.truncated ? " · 末尾片段" : ""}
        </span>
      </div>
      <p className="break-all font-mono text-xs text-muted-foreground">
        {result.id}
      </p>
      {result.interruption && (
        <p className="text-xs text-muted-foreground">{result.interruption}</p>
      )}
      {result.output_truncated && (
        <p role="status" className="text-xs text-red-700">
          日志达到保存上限或未完整采集
        </p>
      )}
      <Tabs defaultValue="stdout">
        <TabsList>
          <TabsTrigger value="stdout">输出</TabsTrigger>
          <TabsTrigger value="stderr">错误</TabsTrigger>
          <TabsTrigger value="json">JSON</TabsTrigger>
        </TabsList>
        {(["stdout", "stderr"] as const).map((stream) => (
          <TabsContent key={stream} value={stream} className="space-y-3">
            <Code value={result[stream] || (active ? "等待输出…" : "无输出")} />
            <div className="flex items-center justify-between">
              <span className="text-xs text-muted-foreground">
                {result[`${stream}_bytes`] ?? 0} bytes
              </span>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={active}
                onClick={() =>
                  downloadOutput(result.id, stream).catch((e) =>
                    toast.error(e.message),
                  )
                }
              >
                <Download />
                下载日志
              </Button>
            </div>
          </TabsContent>
        ))}
        <TabsContent value="json">
          <Code value={pretty(result)} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
