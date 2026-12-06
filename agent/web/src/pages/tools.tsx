import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal, Plus, Search, Play, ArrowUpRight } from "lucide-react";
import { toast } from "sonner";
import { api, json, type Status, type Tool, type Toolset } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Empty, Confirm } from "@/components/shared";
import { ToolEditor } from "@/components/tool-editor";
import { ToolRunner } from "@/components/tool-runner";
import { ToolVersions } from "@/components/tool-versions";

export function ToolsPage({
  tools,
  status,
}: {
  tools: Tool[];
  status?: Status;
}) {
  const [isCopy, setIsCopy] = useState(false);
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("全部");
  const [collection, setCollection] = useState("all");
  const [editor, setEditor] = useState<Tool | null | undefined>(undefined);
  const [running, setRunning] = useState<Tool | null>(null);
  const [versions, setVersions] = useState<Tool | null>(null);
  const [deleting, setDeleting] = useState<Tool | null>(null);
  const client = useQueryClient();
  const sets = useQuery({
    queryKey: ["toolsets"],
    queryFn: () => api<Toolset[]>("/toolsets"),
  });
  const mutation = useMutation({
    mutationFn: ({
      name,
      method,
      body,
    }: {
      name: string;
      method: string;
      body?: unknown;
    }) => api(`/tools/${name}`, json(method, body)),
    onSuccess: () => {
      client.invalidateQueries();
      setDeleting(null);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const selected = sets.data?.find((s) => s.id === collection);
  const filtered = tools.filter(
    (tool) =>
      (group === "全部" || tool.group === group) &&
      (!selected || selected.tools.includes(tool.name)) &&
      `${tool.title} ${tool.name} ${tool.command}`
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  return (
    <>
      <div className="mb-8 flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">工具</h1>
        <Button onClick={() => setEditor(null)}>
          <Plus />
          添加工具
        </Button>
      </div>
      <div className="mb-8 grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          { label: "全部工具", value: tools.length, suffix: "个" },
          {
            label: "可调用",
            value: tools.filter((t) => t.enabled && t.available).length,
            suffix: "个",
          },
          { label: "工具集", value: sets.data?.length ?? "—", suffix: "个" },
          {
            label: "累计调用",
            value: status?.stats.total ?? "—",
            suffix: "次",
          },
        ].map((item) => (
          <div key={item.label} className="rounded-xl bg-white p-5 shadow-xs">
            <div className="mb-4 text-xs font-medium text-muted-foreground">
              {item.label}
            </div>
            <div className="flex items-baseline gap-2">
              <span className="text-3xl font-medium tracking-tight tabular-nums">
                {item.value}
              </span>
              <span className="text-xs text-muted-foreground">
                {item.suffix}
              </span>
            </div>
          </div>
        ))}
      </div>
      <div className="rounded-xl bg-white shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 pb-3">
          <div className="relative w-full sm:w-64">
            <Search className="absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <Input
              className="border-0 bg-muted/70 pl-9 shadow-none"
              aria-label="搜索工具"
              placeholder="搜索工具…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <Select value={collection} onValueChange={setCollection}>
            <SelectTrigger
              aria-label="筛选工具集"
              className="w-36 border-0 bg-muted/70 shadow-none"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部工具集</SelectItem>
              {sets.data?.map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex gap-1 overflow-x-auto px-5 py-3">
          {["全部", ...new Set(tools.map((t) => t.group))].map((value) => (
            <Button
              key={value}
              size="sm"
              variant={group === value ? "secondary" : "ghost"}
              className={group !== value ? "text-muted-foreground" : ""}
              onClick={() => setGroup(value)}
            >
              {value}
              <span className="ml-1 text-xs text-muted-foreground">
                {value === "全部"
                  ? tools.length
                  : tools.filter((t) => t.group === value).length}
              </span>
            </Button>
          ))}
        </div>
        <Table>
          <TableHeader>
            <TableRow className="border-0 bg-neutral-50/70 hover:bg-neutral-50/70">
              <TableHead className="pl-6">工具</TableHead>
              <TableHead className="hidden md:table-cell">分类</TableHead>
              <TableHead className="hidden lg:table-cell">执行程序</TableHead>
              <TableHead>状态</TableHead>
              <TableHead className="w-28 text-right pr-6">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filtered.map((tool) => (
              <TableRow key={tool.name} className="h-21 border-0">
                <TableCell className="pl-6">
                  <button className="text-left" onClick={() => setEditor(tool)}>
                    <div className="font-medium">{tool.title}</div>
                    <div className="mt-1 font-mono text-xs text-muted-foreground">
                      {tool.name}
                    </div>
                  </button>
                </TableCell>
                <TableCell className="hidden md:table-cell">
                  <Badge variant="secondary" className="border-0 font-normal">
                    {tool.group}
                  </Badge>
                </TableCell>
                <TableCell className="hidden lg:table-cell font-mono text-xs text-muted-foreground">
                  {tool.command}
                  <span className="ml-3 text-neutral-400">{tool.timeout}s</span>
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-2.5">
                    <Switch
                      aria-label={`启用 ${tool.title}`}
                      checked={tool.enabled}
                      disabled={mutation.isPending}
                      onCheckedChange={(enabled) =>
                        mutation.mutate({
                          name: tool.name,
                          method: "PATCH",
                          body: { enabled },
                        })
                      }
                    />
                    <span
                      title={tool.unavailable_reasons?.join("；")}
                      className="text-xs text-muted-foreground"
                    >
                      {!tool.available
                        ? "缺少依赖"
                        : tool.enabled
                          ? "已启用"
                          : "已停用"}
                    </span>
                  </div>
                </TableCell>
                <TableCell className="pr-5">
                  <div className="flex justify-end gap-1">
                    <Button
                      aria-label={`运行 ${tool.title}`}
                      size="icon"
                      variant="ghost"
                      disabled={!tool.enabled || !tool.available}
                      className="size-8 text-muted-foreground"
                      onClick={() => setRunning(tool)}
                    >
                      <Play className="size-3.5" />
                    </Button>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          aria-label={`管理 ${tool.title}`}
                          size="icon"
                          variant="ghost"
                          className="size-8 text-muted-foreground"
                        >
                          <MoreHorizontal />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem onClick={() => setVersions(tool)}>
                          版本记录
                        </DropdownMenuItem>
                        <DropdownMenuItem onClick={() => setEditor(tool)}>
                          编辑工具
                        </DropdownMenuItem>
                        <DropdownMenuItem
                          onClick={() => {
                            setIsCopy(true);
                            setEditor({
                              ...tool,
                              name: `${tool.name}_copy`,
                              title: `${tool.title} 副本`,
                            });
                          }}
                        >
                          复制为新工具
                        </DropdownMenuItem>
                        <DropdownMenuItem
                          variant="destructive"
                          onClick={() => setDeleting(tool)}
                        >
                          删除工具
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {!filtered.length && (
          <Empty>
            {search || group !== "全部" ? "没有匹配的工具" : "暂无工具"}
          </Empty>
        )}
        <div className="flex items-center justify-between px-6 py-4 text-xs text-muted-foreground">
          <span>{filtered.length} 个工具</span>
          <span className="flex items-center gap-1.5">
            Streamable HTTP
            <ArrowUpRight className="size-3" />
          </span>
        </div>
      </div>
      {editor !== undefined && (
        <ToolEditor
          tool={editor}
          isCopy={isCopy}
          onClose={() => {
            setEditor(undefined);
            setIsCopy(false);
          }}
        />
      )}
      {running && (
        <ToolRunner tool={running} onClose={() => setRunning(null)} />
      )}
      {versions && (
        <ToolVersions tool={versions} onClose={() => setVersions(null)} />
      )}
      <Confirm
        title={`删除「${deleting?.title}」？`}
        open={!!deleting}
        onClose={() => setDeleting(null)}
        pending={mutation.isPending}
        onConfirm={() =>
          deleting && mutation.mutate({ name: deleting.name, method: "DELETE" })
        }
      />
    </>
  );
}
