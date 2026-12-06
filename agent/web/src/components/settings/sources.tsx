import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api, json, pretty, type Source } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { Empty, Field, Pending, Confirm } from "@/components/shared";

function Editor({
  source,
  onClose,
}: {
  source: Source | null;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<Source>(
    source || {
      id: "",
      name: "",
      adapter: "custom",
      config: {},
      enabled: false,
    },
  );
  const [config, setConfig] = useState(pretty(draft.config));
  const client = useQueryClient();
  const adapters = useQuery({
    queryKey: ["adapters"],
    queryFn: () => api<string[]>("/knowledge/adapters"),
  });
  const save = useMutation({
    mutationFn: () => {
      const { available: _available, ...body } = draft;
      body.config = JSON.parse(config);
      return api(
        source ? `/knowledge/${source.id}` : "/knowledge",
        json(source ? "PUT" : "POST", body),
      );
    },
    onSuccess: () => {
      client.invalidateQueries();
      toast.success("知识源已保存");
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
          <DialogTitle>{source ? "编辑知识源" : "添加知识源"}</DialogTitle>
        </DialogHeader>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
          className="space-y-5"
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
                disabled={!!source}
                placeholder="my_knowledge"
                value={draft.id}
                onChange={(e) => setDraft({ ...draft, id: e.target.value })}
              />
            </Field>
          </div>
          <Field label="适配器">
            <Input
              aria-label="适配器"
              required
              value={draft.adapter}
              onChange={(e) =>
                setDraft({ ...draft, adapter: e.target.value, enabled: false })
              }
            />
          </Field>
          <Field label="配置">
            <Textarea
              aria-label="配置"
              className="min-h-44 font-mono text-xs"
              value={config}
              onChange={(e) => setConfig(e.target.value)}
            />
          </Field>
          <div className="flex items-center justify-between rounded-lg bg-muted/60 p-3 text-sm">
            <span>
              {adapters.data?.includes(draft.adapter)
                ? "启用检索"
                : "适配器待接入"}
            </span>
            <Switch
              aria-label="启用检索"
              disabled={!adapters.data?.includes(draft.adapter)}
              checked={draft.enabled}
              onCheckedChange={(enabled) => setDraft({ ...draft, enabled })}
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              取消
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending && <Pending />}保存知识源
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function SourceSettings() {
  const [editor, setEditor] = useState<Source | null | undefined>();
  const [deleting, setDeleting] = useState<Source | null>(null);
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["knowledge"],
    queryFn: () => api<Source[]>("/knowledge"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/knowledge/${id}`, json("DELETE")),
    onSuccess: () => {
      client.invalidateQueries();
      setDeleting(null);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <>
      <div className="mb-5 flex justify-end">
        <Button onClick={() => setEditor(null)}>
          <Plus />
          添加知识源
        </Button>
      </div>
      <div className="rounded-xl bg-white p-2 shadow-xs">
        {query.error && <Empty>{query.error.message}</Empty>}
        {query.data?.map((source) => (
          <div
            key={source.id}
            className="flex flex-wrap items-center gap-4 rounded-lg px-5 py-6"
          >
            <div className="min-w-36 flex-1">
              <div className="font-medium">{source.name}</div>
              <div className="mt-1 font-mono text-xs text-muted-foreground">
                {source.adapter}
              </div>
            </div>
            <Badge variant="secondary" className="border-0 font-normal">
              {!source.available
                ? "待接入"
                : source.enabled
                  ? "已启用"
                  : "已停用"}
            </Badge>
            <Button
              aria-label={`编辑 ${source.name}`}
              size="icon"
              variant="ghost"
              onClick={() => setEditor(source)}
            >
              <Pencil className="size-4" />
            </Button>
            <Button
              aria-label={`删除 ${source.name}`}
              size="icon"
              variant="ghost"
              onClick={() => setDeleting(source)}
            >
              <Trash2 className="size-4 text-muted-foreground" />
            </Button>
          </div>
        ))}
        {query.data?.length === 0 && (
          <Empty>
            <Button variant="ghost" onClick={() => setEditor(null)}>
              <Plus />
              添加第一个知识源
            </Button>
          </Empty>
        )}
      </div>
      {editor !== undefined && (
        <Editor source={editor} onClose={() => setEditor(undefined)} />
      )}
      <Confirm
        title={`删除「${deleting?.name}」？`}
        open={!!deleting}
        onClose={() => setDeleting(null)}
        pending={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
      />
    </>
  );
}
