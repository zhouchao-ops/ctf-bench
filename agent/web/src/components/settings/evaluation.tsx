import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api, type Tool } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Empty } from "@/components/shared";
import { RecordEditor } from "@/components/record-editor";
type Suite = { target: string; cases: unknown[] };
export function EvaluationSettings({ tools }: { tools: Tool[] }) {
  const [editor, setEditor] = useState<{
    title: string;
    value: unknown;
    path: string | ((body: Record<string, unknown>) => string);
    method?: string;
  } | null>(null);
  const suites = useQuery({
    queryKey: ["suites"],
    queryFn: () => api<Suite[]>("/evolution/suites"),
  });
  return (
    <>
      {suites.isError && <p role="alert">{suites.error.message}</p>}
      <div className="space-y-4">
        <Button
          variant="secondary"
          onClick={() =>
            setEditor({
              title: "编辑评测集",
              method: "PUT",
              path: (body) =>
                `/evolution/suites/${encodeURIComponent(String(body.target))}`,
              value: {
                target: tools[0]?.name || "my_tool",
                cases: [
                  { id: "normal", arguments: {}, stdout_equals: "hello\n" },
                  { id: "edge", arguments: {}, stdout_contains: "hello" },
                ],
              },
            })
          }
        >
          <Plus />
          添加评测集
        </Button>
        <div className="rounded-xl bg-white p-2 shadow-xs">
          {suites.data?.map((s) => (
            <div
              key={s.target}
              className="flex items-center justify-between p-4"
            >
              <div className="text-sm">
                {s.target}
                <span className="ml-4 text-xs text-muted-foreground">
                  {s.cases.length} 条用例
                </span>
              </div>
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  setEditor({
                    title: "编辑评测集",
                    path: `/evolution/suites/${s.target}`,
                    method: "PUT",
                    value: { target: s.target, cases: s.cases },
                  })
                }
              >
                编辑
              </Button>
            </div>
          ))}
          {!suites.data?.length && (
            <Empty>{suites.isPending ? "加载中…" : "暂无评测集"}</Empty>
          )}
        </div>
      </div>

      {editor && <RecordEditor {...editor} onClose={() => setEditor(null)} />}
    </>
  );
}
