import { useState } from "react";
import { Plus, X } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  api,
  json,
  pretty,
  type Tool,
  type Schema,
  type Parameter,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { Field, Pending } from "@/components/shared";

const blank: Tool = {
  name: "",
  title: "",
  description: "",
  group: "自定义",
  command: "",
  args: [],
  input_schema: {
    type: "object",
    properties: {},
    required: [],
    additionalProperties: false,
  },
  timeout: 20,
  enabled: true,
};
type Param = { key: string; value: Parameter; required: boolean };

export function ToolEditor({
  tool,
  isCopy = false,
  onClose,
}: {
  tool: Tool | null;
  isCopy?: boolean;
  onClose: () => void;
}) {
  const editing = !!tool && !isCopy;
  const [draft, setDraft] = useState<Tool>(tool ? { ...tool } : blank);
  const [params, setParams] = useState<Param[]>(
    Object.entries(draft.input_schema.properties).map(([key, value]) => ({
      key,
      value,
      required: draft.input_schema.required?.includes(key) || false,
    })),
  );
  const [mode, setMode] = useState("form");
  const [schemaText, setSchemaText] = useState(pretty(draft.input_schema));
  const client = useQueryClient();
  const patch = (value: Partial<Tool>) =>
    setDraft((old) => ({ ...old, ...value }));
  const schema = (): Schema => ({
    ...draft.input_schema,
    type: "object",
    properties: Object.fromEntries(params.map((p) => [p.key, p.value])),
    required: params.filter((p) => p.required).map((p) => p.key),
    additionalProperties: false,
  });
  const updateParam = (index: number, patch: Partial<Param>) =>
    setParams((old) =>
      old.map((p, i) => (i === index ? { ...p, ...patch } : p)),
    );
  const save = useMutation({
    mutationFn: async () => {
      if (
        mode === "form" &&
        new Set(params.map((p) => p.key)).size !== params.length
      )
        throw new Error("参数名不能重复");
      draft.dependencies = {
        apt: (draft.dependencies?.apt || [])
          .map((s) => s.trim())
          .filter(Boolean),
      };
      const {
        available: _available,
        revision: _revision,
        missing_dependencies: _missing,
        unavailable_reasons: _reasons,
        ...body
      } = draft;
      body.input_schema = mode === "json" ? JSON.parse(schemaText) : schema();
      body.resource_locks = body.resource_locks?.filter(Boolean) || [];
      return api(
        editing ? `/tools/${tool!.name}` : "/tools",
        json(editing ? "PUT" : "POST", body),
      );
    },
    onSuccess: () => {
      client.invalidateQueries();
      toast.success("工具已保存");
      onClose();
    },
    onError: (error: Error) => toast.error(error.message),
  });

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[90svh] overflow-y-auto sm:max-w-2xl"
      >
        <DialogHeader>
          <DialogTitle>{editing ? "编辑工具" : "添加工具"}</DialogTitle>
        </DialogHeader>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
          className="space-y-6"
        >
          <Tabs defaultValue="basic">
            <TabsList className="mb-5">
              <TabsTrigger value="basic">基本信息</TabsTrigger>
              <TabsTrigger value="command">执行命令</TabsTrigger>
              <TabsTrigger value="parameters">输入参数</TabsTrigger>
            </TabsList>
            <TabsContent value="basic" className="space-y-5">
              <div className="grid grid-cols-2 gap-4">
                <Field label="名称">
                  <Input
                    aria-label="名称"
                    value={draft.title}
                    onChange={(e) => patch({ title: e.target.value })}
                  />
                </Field>
                <Field label="标识">
                  <Input
                    aria-label="标识"
                    disabled={editing}
                    placeholder="my_tool"
                    value={draft.name}
                    onChange={(e) => patch({ name: e.target.value })}
                  />
                </Field>
              </div>
              <Field label="工具描述">
                <Textarea
                  aria-label="工具描述"
                  rows={3}
                  value={draft.description}
                  onChange={(e) => patch({ description: e.target.value })}
                />
              </Field>
              <div className="grid grid-cols-2 gap-4">
                <Field label="分类">
                  <Input
                    aria-label="分类"
                    value={draft.group}
                    onChange={(e) => patch({ group: e.target.value })}
                  />
                </Field>
                <Field label="超时（秒）">
                  <Input
                    aria-label="超时"
                    type="number"
                    min={1}
                    max={3600}
                    value={draft.timeout}
                    onChange={(e) => patch({ timeout: Number(e.target.value) })}
                  />
                </Field>
              </div>
              <div className="flex items-center justify-between rounded-lg bg-muted/60 p-3 text-sm">
                发布到 MCP
                <Switch
                  aria-label="发布到 MCP"
                  checked={draft.enabled}
                  onCheckedChange={(enabled) => patch({ enabled })}
                />
              </div>
            </TabsContent>
            <TabsContent value="command" className="space-y-5">
              <Field label="工作目录">
                <Select
                  value={draft.workspace_mode || "task"}
                  onValueChange={(value) =>
                    patch({ workspace_mode: value as "task" | "shared" })
                  }
                >
                  <SelectTrigger aria-label="工作目录">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="task">任务独立目录</SelectItem>
                    <SelectItem value="shared">共享工作目录</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="资源锁（逗号分隔）">
                <Input
                  aria-label="资源锁"
                  value={(draft.resource_locks || []).join(",")}
                  onChange={(e) =>
                    patch({
                      resource_locks: e.target.value
                        .split(",")
                        .map((s) => s.trim()),
                    })
                  }
                />
              </Field>
              <Field label="APT 依赖">
                <Input
                  aria-label="APT 依赖"
                  placeholder="mariadb-client, redis-tools"
                  value={(draft.dependencies?.apt || []).join(", ")}
                  onChange={(e) =>
                    patch({
                      dependencies: {
                        apt: e.target.value.split(",").map((s) => s.trim()),
                      },
                    })
                  }
                />
              </Field>
              <Field label="参数传递">
                <Select
                  value={draft.input_mode || "argv"}
                  onValueChange={(v) =>
                    patch({ input_mode: v as "argv" | "json_stdin" })
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="argv">命令参数</SelectItem>
                    <SelectItem value="json_stdin">JSON 标准输入</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Python 脚本">
                <Textarea
                  aria-label="Python 脚本"
                  className="min-h-32 font-mono text-xs"
                  value={draft.script || ""}
                  onChange={(e) => patch({ script: e.target.value || null })}
                />
              </Field>
              <Field label="可执行程序">
                <Input
                  aria-label="可执行程序"
                  placeholder="curl"
                  value={draft.command}
                  onChange={(e) => patch({ command: e.target.value })}
                />
              </Field>
              <Field label="命令参数">
                {draft.args.map((arg, i) =>
                  typeof arg !== "string" ? (
                    <div
                      key={i}
                      className="space-y-3 rounded-lg bg-muted/60 p-4"
                    >
                      <div className="flex gap-2">
                        <Input
                          aria-label={`条件参数 ${i + 1}`}
                          placeholder="条件参数名"
                          value={arg.when}
                          onChange={(e) =>
                            patch({
                              args: draft.args.map((a, n) =>
                                n === i ? { ...arg, when: e.target.value } : a,
                              ),
                            })
                          }
                        />
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`删除命令参数 ${i + 1}`}
                          onClick={() =>
                            patch({
                              args: draft.args.filter((_, n) => n !== i),
                            })
                          }
                        >
                          <X />
                        </Button>
                      </div>
                      <Textarea
                        aria-label={`可选参数组 ${i + 1}`}
                        className="font-mono text-xs"
                        value={arg.args.join("\n")}
                        onChange={(e) =>
                          patch({
                            args: draft.args.map((a, n) =>
                              n === i
                                ? { ...arg, args: e.target.value.split("\n") }
                                : a,
                            ),
                          })
                        }
                      />
                    </div>
                  ) : (
                    <div key={i} className="flex gap-2">
                      <Input
                        aria-label={`命令参数 ${i + 1}`}
                        className="font-mono text-xs"
                        placeholder="{{parameter}}"
                        value={arg}
                        onChange={(e) =>
                          patch({
                            args: draft.args.map((a, n) =>
                              n === i ? e.target.value : a,
                            ),
                          })
                        }
                      />
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        aria-label={`删除命令参数 ${i + 1}`}
                        onClick={() =>
                          patch({ args: draft.args.filter((_, n) => n !== i) })
                        }
                      >
                        <X />
                      </Button>
                    </div>
                  ),
                )}
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => patch({ args: [...draft.args, ""] })}
                >
                  <Plus />
                  添加参数
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    patch({
                      args: [
                        ...draft.args,
                        { when: "", args: ["--option", "{{parameter}}"] },
                      ],
                    })
                  }
                >
                  <Plus />
                  添加可选参数组
                </Button>
              </Field>
            </TabsContent>
            <TabsContent value="parameters" className="space-y-4">
              <Tabs
                value={mode}
                onValueChange={(value) => {
                  try {
                    if (value === "json") setSchemaText(pretty(schema()));
                    else {
                      const parsed: Schema = JSON.parse(schemaText);
                      setParams(
                        Object.entries(parsed.properties || {}).map(
                          ([key, val]) => ({
                            key,
                            value: val,
                            required: parsed.required?.includes(key) || false,
                          }),
                        ),
                      );
                      patch({ input_schema: parsed });
                    }
                    setMode(value);
                  } catch {
                    toast.error("JSON 格式无效");
                  }
                }}
              >
                <TabsList>
                  <TabsTrigger value="form">表单</TabsTrigger>
                  <TabsTrigger value="json">JSON Schema</TabsTrigger>
                </TabsList>
                <TabsContent value="json">
                  <Textarea
                    aria-label="JSON Schema"
                    value={schemaText}
                    onChange={(e) => setSchemaText(e.target.value)}
                    className="min-h-72 font-mono text-xs"
                  />
                </TabsContent>
                <TabsContent value="form" className="space-y-3">
                  {params.map((p, i) => (
                    <div
                      key={i}
                      className="space-y-3 rounded-lg bg-muted/60 p-4"
                    >
                      <div className="flex gap-2">
                        <Input
                          aria-label={`参数名 ${i + 1}`}
                          placeholder="参数名"
                          value={p.key}
                          onChange={(e) =>
                            updateParam(i, { key: e.target.value })
                          }
                        />
                        <Select
                          value={p.value.type}
                          onValueChange={(type) => {
                            const { default: _default, ...rest } = p.value;
                            updateParam(i, { value: { ...rest, type } });
                          }}
                        >
                          <SelectTrigger
                            aria-label={`参数类型 ${i + 1}`}
                            className="w-32"
                          >
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {["string", "integer", "number", "boolean"].map(
                              (type) => (
                                <SelectItem key={type} value={type}>
                                  {type}
                                </SelectItem>
                              ),
                            )}
                          </SelectContent>
                        </Select>
                        <Button
                          type="button"
                          size="icon"
                          variant="ghost"
                          aria-label={`删除参数 ${i + 1}`}
                          onClick={() =>
                            setParams((old) => old.filter((_, n) => n !== i))
                          }
                        >
                          <X />
                        </Button>
                      </div>
                      <div className="flex items-center gap-2">
                        <Input
                          aria-label={`参数标题 ${i + 1}`}
                          placeholder="显示名称"
                          value={p.value.title || ""}
                          onChange={(e) =>
                            updateParam(i, {
                              value: { ...p.value, title: e.target.value },
                            })
                          }
                        />
                        <Input
                          aria-label={`默认值 ${i + 1}`}
                          placeholder="默认值"
                          value={String(p.value.default ?? "")}
                          onChange={(e) => {
                            const value = { ...p.value };
                            if (e.target.value === "") delete value.default;
                            else
                              value.default =
                                p.value.type === "boolean"
                                  ? e.target.value === "true"
                                  : ["integer", "number"].includes(p.value.type)
                                    ? Number(e.target.value)
                                    : e.target.value;
                            updateParam(i, { value });
                          }}
                        />
                        <span className="shrink-0 text-xs text-muted-foreground">
                          必填
                        </span>
                        <Switch
                          aria-label={`必填 ${i + 1}`}
                          checked={p.required}
                          onCheckedChange={(required) =>
                            updateParam(i, { required })
                          }
                        />
                      </div>
                    </div>
                  ))}
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setParams((old) => [
                        ...old,
                        { key: "", value: { type: "string" }, required: true },
                      ])
                    }
                  >
                    <Plus />
                    添加输入参数
                  </Button>
                </TabsContent>
              </Tabs>
            </TabsContent>
          </Tabs>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              取消
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending && <Pending />}保存工具
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
