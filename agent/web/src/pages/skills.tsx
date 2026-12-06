import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, RefreshCw, Search } from "lucide-react";
import { toast } from "sonner";
import { api, json } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Code, Empty, Field } from "@/components/shared";

type Skill = {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  manual_only: boolean;
  argument_hint: string;
  error: string | null;
  custom?: boolean;
};

function CreateSkill({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const [form, setForm] = useState({
    id: "",
    name: "",
    description: "",
    body: "",
  });
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: () => api<Skill>("/claude/skills", json("POST", form)),
    onSuccess: (skill) => {
      client.invalidateQueries({ queryKey: ["claude-skills"] });
      toast.success("Skill 已创建");
      onCreated(skill.id);
    },
    onError: (error: Error) => toast.error(error.message),
  });
  return (
    <Dialog open onOpenChange={(value) => !value && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[90svh] overflow-y-auto sm:max-w-2xl"
      >
        <DialogHeader>
          <DialogTitle>新建 Skill</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <Field label="目录 ID">
            <Input
              aria-label="目录 ID"
              required
              maxLength={128}
              placeholder="my-skill"
              value={form.id}
              onChange={(event) =>
                setForm({ ...form, id: event.target.value })
              }
            />
          </Field>
          <Field label="名称">
            <Input
              aria-label="名称"
              maxLength={120}
              placeholder="可选，默认使用目录 ID"
              value={form.name}
              onChange={(event) =>
                setForm({ ...form, name: event.target.value })
              }
            />
          </Field>
          <Field label="描述">
            <Input
              aria-label="描述"
              required
              maxLength={1000}
              placeholder="一句话说明这个 Skill 做什么、何时使用"
              value={form.description}
              onChange={(event) =>
                setForm({ ...form, description: event.target.value })
              }
            />
          </Field>
          <Field label="指令正文">
            <Textarea
              aria-label="指令正文"
              rows={12}
              className="font-mono text-xs"
              placeholder="操作步骤、判断依据、工具用法…；可留空，之后再补充"
              value={form.body}
              onChange={(event) =>
                setForm({ ...form, body: event.target.value })
              }
            />
          </Field>
          {create.isError && (
            <p role="alert" className="break-words text-sm text-red-700">
              {create.error.message}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onClose}>
              取消
            </Button>
            <Button
              disabled={
                create.isPending ||
                !form.id.trim() ||
                !form.description.trim()
              }
            >
              {create.isPending ? "创建中…" : "创建"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Detail({ skill, onClose }: { skill: Skill; onClose: () => void }) {
  const [file, setFile] = useState("SKILL.md");
  const detail = useQuery({
    queryKey: ["claude-skill", skill.id],
    queryFn: () =>
      api<Skill & { files: string[] }>(`/claude/skills/${skill.id}`),
  });
  const content = useQuery({
    queryKey: ["claude-skill-file", skill.id, file],
    queryFn: () =>
      api<{ content: string }>(
        `/claude/skills/${skill.id}/file?path=${encodeURIComponent(file)}`,
      ),
  });
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        className="flex max-h-[90svh] flex-col sm:max-w-3xl"
      >
        <DialogHeader>
          <DialogTitle className="break-all pr-6">{skill.name}</DialogTitle>
        </DialogHeader>
        <div className="min-h-0 space-y-5 overflow-y-auto">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Badge variant="secondary">
              {skill.enabled ? "已启用" : "已停用"}
            </Badge>
            {skill.custom && (
              <Badge variant="secondary">自定义</Badge>
            )}
            <span>{skill.manual_only ? "手动调用" : "自动 / 手动"}</span>
            {skill.argument_hint && (
              <span className="break-words">参数：{skill.argument_hint}</span>
            )}
          </div>
          <p className="text-sm leading-6">{skill.description}</p>
          <Select value={file} onValueChange={setFile}>
            <SelectTrigger aria-label="Skill 文件" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(detail.data?.files || ["SKILL.md"]).map((name) => (
                <SelectItem key={name} value={name}>
                  {name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {(detail.error || content.error) && (
            <p role="alert" className="text-sm text-red-700">
              {(detail.error || content.error)?.message}
            </p>
          )}
          {content.isPending ? (
            <Skeleton className="h-64" />
          ) : (
            content.data && <Code value={content.data.content} />
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function SkillsPage() {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["claude-skills"],
    queryFn: () =>
      api<{ available: boolean; items: Skill[] }>("/claude/skills"),
  });
  const toggle = useMutation({
    mutationFn: (skill: Skill) =>
      api(
        `/claude/skills/${skill.id}/enabled`,
        json("PUT", { enabled: !skill.enabled }),
      ),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["claude-skills"] });
      toast.success("已保存");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const items = (query.data?.items || []).filter(
    (s) =>
      `${s.name} ${s.description}`
        .toLowerCase()
        .includes(search.toLowerCase()) &&
      (filter === "all" || s.enabled === (filter === "enabled")),
  );
  const current = query.data?.items.find((s) => s.id === selected);
  return (
    <div className="space-y-7">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Skills</h1>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => query.refetch()}
            disabled={query.isFetching}
          >
            <RefreshCw className="size-3.5" />
            刷新
          </Button>
          <Button
            size="sm"
            onClick={() => setCreating(true)}
            disabled={!query.data?.available}
          >
            <Plus />
            新建
          </Button>
        </div>
      </div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1 sm:max-w-sm">
          <Search className="absolute top-3 left-3 size-4 text-muted-foreground" />
          <Input
            aria-label="搜索 Skills"
            placeholder="搜索 Skills"
            className="pl-9"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Select value={filter} onValueChange={setFilter}>
          <SelectTrigger aria-label="启用状态" className="w-full sm:w-32">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">全部状态</SelectItem>
            <SelectItem value="enabled">已启用</SelectItem>
            <SelectItem value="disabled">已停用</SelectItem>
          </SelectContent>
        </Select>
        <span className="text-xs text-muted-foreground sm:ml-auto">
          {items.length} 个 Skills
        </span>
      </div>
      {query.isError ? (
        <p role="alert" className="text-sm text-red-700">
          {query.error.message}
        </p>
      ) : query.isPending ? (
        <Skeleton className="h-72" />
      ) : (
        <div className="divide-y divide-neutral-100 rounded-2xl bg-white shadow-xs">
          {!items.length && (
            <Empty>
              {query.data.items.length ? "没有匹配的 Skills" : "暂无 Skills"}
            </Empty>
          )}
          {items.map((skill) => (
            <div
              key={skill.id}
              className="flex items-start gap-5 px-5 py-5 sm:px-6"
              data-testid={`skill-${skill.id}`}
            >
              <button
                className="min-w-0 flex-1 rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => setSelected(skill.id)}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="break-all text-sm font-medium">
                    {skill.name}
                  </span>
                  {skill.custom && (
                    <Badge
                      variant="secondary"
                      className="text-[10px] font-normal"
                    >
                      自定义
                    </Badge>
                  )}
                  {skill.manual_only && (
                    <Badge
                      variant="secondary"
                      className="text-[10px] font-normal"
                    >
                      手动调用
                    </Badge>
                  )}
                </div>
                <p className="mt-2 text-sm leading-6 text-muted-foreground">
                  {skill.description}
                </p>
                {skill.error && (
                  <p className="mt-2 text-xs text-red-700">{skill.error}</p>
                )}
              </button>
              <div className="flex shrink-0 flex-col items-center gap-2 pt-0.5">
                <Switch
                  aria-label={`启用 ${skill.name}`}
                  checked={skill.enabled}
                  disabled={
                    !query.data.available || !!skill.error || toggle.isPending
                  }
                  onCheckedChange={() => toggle.mutate(skill)}
                />
                <span className="text-[10px] text-muted-foreground">
                  {skill.enabled ? "已启用" : "已停用"}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
      {current && (
        <Detail
          key={current.id}
          skill={current}
          onClose={() => setSelected(null)}
        />
      )}
      {creating && (
        <CreateSkill
          onClose={() => setCreating(false)}
          onCreated={(id) => {
            setCreating(false);
            setSelected(id);
          }}
        />
      )}
    </div>
  );
}
