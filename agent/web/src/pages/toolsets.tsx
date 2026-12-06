import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, MoreHorizontal } from "lucide-react";
import { toast } from "sonner";
import { api, json, type Tool, type Toolset } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Empty, Field, Pending, Confirm } from "@/components/shared";

function Editor({
  collection,
  tools,
  onClose,
}: {
  collection: Toolset | null;
  tools: Tool[];
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<Toolset>(
    collection || { id: "", name: "", tools: [] },
  );
  const [search, setSearch] = useState("");
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      api(
        collection ? `/toolsets/${collection.id}` : "/toolsets",
        json(collection ? "PUT" : "POST", draft),
      ),
    onSuccess: () => {
      client.invalidateQueries();
      toast.success("工具集已保存");
      onClose();
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(value) => !value && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[90svh] overflow-auto"
      >
        <DialogHeader>
          <DialogTitle>{collection ? "编辑工具集" : "新建工具集"}</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <div className="grid grid-cols-2 gap-4">
            <Field label="名称">
              <Input
                aria-label="名称"
                required
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              />
            </Field>
            <Field label="标识">
              <Input
                aria-label="标识"
                required
                disabled={!!collection}
                placeholder="my_toolset"
                value={draft.id}
                onChange={(e) => setDraft({ ...draft, id: e.target.value })}
              />
            </Field>
          </div>
          <Field label={`选择工具 · ${draft.tools.length}`}>
            <Input
              aria-label="搜索可选工具"
              placeholder="搜索工具…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <div className="max-h-72 overflow-auto rounded-lg bg-muted/50 p-2">
              {tools
                .filter((t) => `${t.name}${t.title}`.includes(search))
                .map((tool) => (
                  <label
                    key={tool.name}
                    className="flex cursor-pointer items-center gap-3 rounded-md p-3 hover:bg-white"
                  >
                    <Checkbox
                      checked={draft.tools.includes(tool.name)}
                      onCheckedChange={(checked) =>
                        setDraft({
                          ...draft,
                          tools: checked
                            ? [...draft.tools, tool.name]
                            : draft.tools.filter((n) => n !== tool.name),
                        })
                      }
                    />
                    <span className="flex-1 text-sm">{tool.title}</span>
                    <span className="font-mono text-xs text-muted-foreground">
                      {tool.name}
                    </span>
                  </label>
                ))}
            </div>
          </Field>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              取消
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending && <Pending />}保存工具集
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function ToolsetsPage({ tools }: { tools: Tool[] }) {
  const [editor, setEditor] = useState<Toolset | null | undefined>();
  const [deleting, setDeleting] = useState<Toolset | null>(null);
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["toolsets"],
    queryFn: () => api<Toolset[]>("/toolsets"),
  });
  const mutation = useMutation({
    mutationFn: ({
      id,
      method,
      enabled,
    }: {
      id: string;
      method: string;
      enabled?: boolean;
    }) =>
      api(
        `/toolsets/${id}`,
        json(method, enabled === undefined ? undefined : { enabled }),
      ),
    onSuccess: () => {
      client.invalidateQueries();
      setDeleting(null);
      toast.success("已更新");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <>
      <div className="mb-8 flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">工具集</h1>
        <Button onClick={() => setEditor(null)}>
          <Plus />
          新建工具集
        </Button>
      </div>
      {query.error && <Empty>{query.error.message}</Empty>}
      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {query.data?.map((collection) => (
          <div
            key={collection.id}
            className="rounded-xl bg-white p-6 shadow-xs"
          >
            <div className="mb-7 flex items-start justify-between">
              <button
                className="text-left text-base font-medium"
                onClick={() => setEditor(collection)}
              >
                {collection.name}
              </button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`管理 ${collection.name}`}
                    className="-mt-1 -mr-2 size-8"
                  >
                    <MoreHorizontal />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onClick={() => setEditor(collection)}>
                    编辑工具集
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    disabled={mutation.isPending}
                    onClick={() =>
                      mutation.mutate({
                        id: collection.id,
                        method: "PATCH",
                        enabled: true,
                      })
                    }
                  >
                    启用集内工具
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    disabled={mutation.isPending}
                    onClick={() =>
                      mutation.mutate({
                        id: collection.id,
                        method: "PATCH",
                        enabled: false,
                      })
                    }
                  >
                    停用集内工具
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    variant="destructive"
                    onClick={() => setDeleting(collection)}
                  >
                    删除工具集
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
            <div className="mb-7 flex min-h-18 flex-wrap content-start gap-2">
              {collection.tools.map((name) => (
                <Badge
                  key={name}
                  variant="secondary"
                  className="border-0 font-normal"
                >
                  {tools.find((t) => t.name === name)?.title || name}
                </Badge>
              ))}
              {!collection.tools.length && (
                <span className="text-sm text-muted-foreground">
                  尚未添加工具
                </span>
              )}
            </div>
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>{collection.tools.length} 个工具</span>
              <span>
                {
                  collection.tools.filter(
                    (name) => tools.find((t) => t.name === name)?.enabled,
                  ).length
                }{" "}
                个已启用
              </span>
            </div>
          </div>
        ))}
      </div>
      {query.data?.length === 0 && (
        <div className="rounded-xl bg-white shadow-xs">
          <Empty>
            <Button variant="ghost" onClick={() => setEditor(null)}>
              <Plus />
              新建第一个工具集
            </Button>
          </Empty>
        </div>
      )}
      {editor !== undefined && (
        <Editor
          collection={editor}
          tools={tools}
          onClose={() => setEditor(undefined)}
        />
      )}
      <Confirm
        title={`删除「${deleting?.name}」工具集？`}
        open={!!deleting}
        onClose={() => setDeleting(null)}
        pending={mutation.isPending}
        onConfirm={() =>
          deleting && mutation.mutate({ id: deleting.id, method: "DELETE" })
        }
      />
    </>
  );
}
