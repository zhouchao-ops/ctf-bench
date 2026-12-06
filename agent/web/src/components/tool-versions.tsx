import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, pretty, type Tool } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Code, Empty } from "@/components/shared";
import { DecisionDialog } from "@/components/record-editor";
export function ToolVersions({
  tool,
  onClose,
}: {
  tool: Tool;
  onClose: () => void;
}) {
  const [revision, setRevision] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["versions", tool.name],
    queryFn: () =>
      api<{
        current: string;
        items: { revision: string; created_at: string; spec: Tool }[];
      }>(`/tools/${tool.name}/versions`),
  });
  return (
    <>
      <Sheet open onOpenChange={(open) => !open && onClose()}>
        <SheetContent
          aria-describedby={undefined}
          className="overflow-y-auto sm:max-w-2xl"
        >
          <SheetHeader>
            <SheetTitle>{tool.title} · 版本记录</SheetTitle>
          </SheetHeader>
          <div className="space-y-6 px-6 pb-8">
            {query.isError && <p role="alert">{query.error.message}</p>}
            {query.data?.items.map((item) => (
              <div key={item.revision} className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs">
                    {item.revision.slice(0, 12)}
                  </span>
                  {item.revision === query.data.current ? (
                    <Badge variant="secondary">当前版本</Badge>
                  ) : (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setRevision(item.revision)}
                    >
                      恢复版本
                    </Button>
                  )}
                </div>
                <p className="text-xs text-muted-foreground">
                  {new Date(item.created_at).toLocaleString()}
                </p>
                <Code value={pretty(item.spec)} />
              </div>
            ))}
            {!query.data?.items.length && <Empty>暂无版本记录</Empty>}
          </div>
        </SheetContent>
      </Sheet>
      {revision && (
        <DecisionDialog
          title="恢复工具版本"
          path={`/tools/${tool.name}/rollback`}
          extra={{ revision, expected_revision: query.data?.current }}
          onClose={() => setRevision(null)}
        />
      )}
    </>
  );
}
