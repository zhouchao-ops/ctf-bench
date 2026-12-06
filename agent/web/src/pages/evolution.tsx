import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, json, pretty, type Tool } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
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
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Code, Empty } from "@/components/shared";
import { RecordEditor, DecisionDialog } from "@/components/record-editor";

type Proposal = {
  id: string;
  kind: string;
  target: string;
  title: string;
  reason: string;
  content: Record<string, unknown>;
  evidence: string[];
  state: string;
  created_at: string;
  report: unknown;
  baseline: unknown;
};
type Release = {
  id: string;
  kind: string;
  target: string;
  revision: string;
  state: string;
  created_at: string;
  note: string;
};
type Issue = { id: string; tool: string; state: string; summary: string };
type Artifact = { id: string; kind: string; target: string; content: unknown };
const states: Record<string, string> = {
  draft: "草稿",
  queued: "待评测",
  waiting_dependencies: "等待依赖",
  evaluating: "评测中",
  passed: "评测通过",
  failed: "评测失败",
  review_required: "待审核",
  published: "已发布",
  rejected: "已拒绝",
  rolled_back: "已回滚",
  prepared: "发布中",
  active: "已发布",
  interrupted: "已中断",
  pending: "待分析",
  analyzing: "分析中",
  analyzed: "已分析",
};
const kinds: Record<string, string> = {
  tool: "工具",
  skill: "Skill",
  agent: "Agent",
  toolset: "工具集",
};
export function EvolutionPage({ tools }: { tools: Tool[] }) {
  const [tab, setTab] = useState("proposals");
  const [kind, setKind] = useState("tool");
  const [editor, setEditor] = useState<{
    title: string;
    value: unknown;
    path: string | ((body: Record<string, unknown>) => string);
    method?: string;
  } | null>(null);
  const [decision, setDecision] = useState<{
    title: string;
    path: string;
  } | null>(null);
  const [selected, setSelected] = useState<Proposal | null>(null);
  const client = useQueryClient();
  const proposals = useQuery({
    queryKey: ["proposals"],
    queryFn: () => api<Proposal[]>("/evolution/proposals"),
    refetchInterval: 5000,
  });
  const releases = useQuery({
    queryKey: ["releases"],
    queryFn: () => api<Release[]>("/evolution/releases"),
    refetchInterval: 5000,
  });
  const issues = useQuery({
    queryKey: ["issues"],
    queryFn: () => api<Issue[]>("/evolution/issues"),
    refetchInterval: 5000,
  });
  const artifacts = useQuery({
    queryKey: ["artifacts"],
    queryFn: () => api<Artifact[]>("/evolution/artifacts"),
  });
  const action = useMutation({
    mutationFn: (path: string) => api(path, json("POST")),
    onSuccess: () => client.invalidateQueries(),
    onError: (e: Error) => toast.error(e.message),
  });
  const draft = () => {
    const first = tools[0];
    const content =
      kind === "tool"
        ? first
          ? Object.fromEntries(
              Object.entries(first).filter(
                ([key]) =>
                  ![
                    "available",
                    "revision",
                    "missing_dependencies",
                    "unavailable_reasons",
                  ].includes(key),
              ),
            )
          : {
              name: "my_tool",
              title: "新工具",
              description: "工具描述",
              command: "redis-cli",
              dependencies: { apt: ["redis-tools"] },
              args: ["--version"],
            }
        : kind === "toolset"
          ? { id: "my_toolset", name: "新工具集", tools: [] }
          : {
              markdown: `---\nname: my_${kind}\ndescription: 功能描述\n---\n\n操作步骤\n`,
            };
    setEditor({
      title: "添加候选",
      path: "/evolution/proposals",
      value: {
        kind,
        target: kind === "tool" ? first?.name || "my_tool" : `my_${kind}`,
        title: "",
        reason: "",
        content,
        evidence: [],
      },
    });
  };
  const show =
    selected && (proposals.data?.find((p) => p.id === selected.id) || selected);
  const error = [proposals, releases, issues, artifacts].find(
    (q) => q.isError,
  )?.error;
  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">能力升级</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Qiming 自己工具 / Skill / Agent 的升级审批台；不是经验库。
          </p>
        </div>
        <div className="flex gap-2">
          <Select value={kind} onValueChange={setKind}>
            <SelectTrigger
              className="w-28 border-0 bg-white shadow-xs"
              aria-label="候选类型"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(kinds).map(([key, label]) => (
                <SelectItem key={key} value={key}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button onClick={draft}>
            <Plus />
            添加候选
          </Button>
        </div>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error.message}
        </p>
      )}
      <div className="space-y-4 rounded-xl border border-dashed border-border/70 bg-white/60 p-5">
        <ol className="grid list-none gap-3 p-0 text-sm sm:grid-cols-3">
          {[
            [
              "1",
              "提候选",
              "改工具定义、换 Skill、调 Agent 配置，先存成候选，不直接生效。",
            ],
            [
              "2",
              "隔离评测",
              "用评测集在独立 Worker / Docker 里跑候选，通过才进入发布。",
            ],
            [
              "3",
              "发布 / 回滚",
              "人工确认后发布；运行中的任务固定旧版本，出问题可回滚。",
            ],
          ].map(([step, title, text]) => (
            <li
              key={step}
              className="rounded-lg border border-border/60 bg-white p-3"
            >
              <div className="flex items-center gap-2">
                <span className="flex size-6 items-center justify-center rounded-full bg-primary text-xs text-primary-foreground">
                  {step}
                </span>
                <strong className="text-sm">{title}</strong>
              </div>
              <p className="mt-2 text-xs leading-6 text-muted-foreground">
                {text}
              </p>
            </li>
          ))}
        </ol>
        <p className="text-xs leading-6 text-muted-foreground">
          例：pcap 解析工具总返回空 → 改工具 → 评测集验证 → 发布；下次任务自动用新版本。
          经验库只记录“为什么先看包头”，这里记录“工具本身怎么改”。
        </p>
        <p className="text-xs text-muted-foreground">
          候选为空通常表示本次任务没有提出升级，不是页面故障。
        </p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={draft}>
            <Plus />
            添加候选
          </Button>
          <Button size="sm" variant="outline" onClick={() => setTab("issues")}>
            查看问题
          </Button>
          <Button size="sm" variant="outline" asChild>
            <a href="#experiences">去经验库</a>
          </Button>
        </div>
      </div>
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="mb-5">
          {[
            ["proposals", "候选"],
            ["releases", "发布"],
            ["issues", "问题"],
            ["artifacts", "Skill / Agent"],
          ].map(([id, label]) => (
            <TabsTrigger key={id} value={id}>
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="proposals">
          <div className="overflow-hidden rounded-xl bg-white shadow-xs">
            <Table>
              <TableHeader>
                <TableRow className="border-0">
                  <TableHead className="pl-6">候选</TableHead>
                  <TableHead>类型</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead className="text-right pr-6">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {proposals.data?.map((p) => (
                  <TableRow key={p.id} className="h-20 border-0">
                    <TableCell className="pl-6">
                      <button
                        className="text-left"
                        onClick={() => setSelected(p)}
                      >
                        <div className="font-medium">{p.title}</div>
                        <div className="mt-1 font-mono text-xs text-muted-foreground">
                          {p.target}
                        </div>
                      </button>
                    </TableCell>
                    <TableCell>{kinds[p.kind]}</TableCell>
                    <TableCell>
                      <Badge variant="secondary">
                        {states[p.state] || p.state}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right pr-6">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setSelected(p)}
                      >
                        查看
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {!proposals.data?.length && (
              <Empty>
                {proposals.isPending
                  ? "加载中…"
                  : "暂无候选。可以点右上角「添加候选」，或让 Agent 用 toolbox-evolve Skill 提出工具 / Skill / Agent 升级；通过评测后发布。"}
              </Empty>
            )}
          </div>
        </TabsContent>
        <TabsContent value="releases">
          <div className="rounded-xl bg-white shadow-xs">
            {[...(releases.data || [])].reverse().map((r) => (
              <div
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-3 p-6"
              >
                <div>
                  <span className="text-sm font-medium">{r.target}</span>
                  <Badge variant="secondary" className="ml-3">
                    {states[r.state]}
                  </Badge>
                  <div className="mt-2 text-xs text-muted-foreground">
                    {new Date(r.created_at).toLocaleString()} ·{" "}
                    {r.revision.slice(0, 12)}
                  </div>
                  <p className="mt-2 text-xs">{r.note}</p>
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={r.state !== "active"}
                  onClick={() =>
                    setDecision({
                      title: `回滚 ${r.target}`,
                      path: `/evolution/releases/${r.id}/rollback`,
                    })
                  }
                >
                  回滚
                </Button>
              </div>
            ))}
            {!releases.data?.length && (
              <Empty>暂无发布记录。候选通过评测并发布后会出现在这里。</Empty>
            )}
          </div>
        </TabsContent>
        <TabsContent value="issues">
          <div className="rounded-xl bg-white shadow-xs">
            {issues.data?.map((i) => (
              <div key={i.id} className="space-y-3 p-6">
                <div className="flex items-center justify-between">
                  <div className="text-sm font-medium">
                    {i.tool}
                    <Badge variant="secondary" className="ml-3">
                      {states[i.state]}
                    </Badge>
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={action.isPending || i.state === "pending"}
                    onClick={() =>
                      action.mutate(`/evolution/issues/${i.id}/retry`)
                    }
                  >
                    重新分析
                  </Button>
                </div>
                <Code value={i.summary} />
              </div>
            ))}
            {!issues.data?.length && (
              <Empty>暂无问题。工具运行失败会进入这里，供后续分析。</Empty>
            )}
          </div>
        </TabsContent>
        <TabsContent value="artifacts">
          <div className="rounded-xl bg-white shadow-xs">
            {artifacts.data?.map((a) => (
              <div key={a.id} className="space-y-3 p-6">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-medium">
                    {a.target}
                    <Badge variant="secondary" className="ml-3">
                      {kinds[a.kind]}
                    </Badge>
                  </h2>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setEditor({
                        title: "添加候选",
                        path: "/evolution/proposals",
                        value: {
                          kind: a.kind,
                          target: a.target,
                          title: a.target,
                          reason: "",
                          content: a.content,
                          evidence: [],
                        },
                      })
                    }
                  >
                    修改
                  </Button>
                </div>
                <Code value={pretty(a.content)} />
              </div>
            ))}
            {!artifacts.data?.length && (
              <Empty>暂无已发布内容。发布 Skill / Agent 候选后会出现在这里。</Empty>
            )}
          </div>
        </TabsContent>
      </Tabs>
      <Sheet open={!!show} onOpenChange={(open) => !open && setSelected(null)}>
        <SheetContent
          aria-describedby={undefined}
          className="overflow-y-auto sm:max-w-2xl"
        >
          <SheetHeader>
            <SheetTitle>{show?.title}</SheetTitle>
          </SheetHeader>
          {show && (
            <div className="space-y-6 px-6 pb-8">
              <div className="flex flex-wrap gap-2">
                <Badge variant="secondary">{states[show.state]}</Badge>
                {["draft", "failed", "passed"].includes(show.state) && (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={action.isPending}
                    onClick={() =>
                      action.mutate(`/evolution/proposals/${show.id}/evaluate`)
                    }
                  >
                    评测
                  </Button>
                )}
                {["passed", "review_required"].includes(show.state) && (
                  <Button
                    size="sm"
                    onClick={() =>
                      setDecision({
                        title: "发布候选",
                        path: `/evolution/proposals/${show.id}/publish`,
                      })
                    }
                  >
                    发布
                  </Button>
                )}
                {!["published", "rolled_back", "rejected"].includes(
                  show.state,
                ) && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      setDecision({
                        title: "拒绝候选",
                        path: `/evolution/proposals/${show.id}/reject`,
                      })
                    }
                  >
                    拒绝
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    const { kind, target, title, reason, content, evidence } =
                      show;
                    setEditor({
                      title: "编辑候选",
                      path: [
                        "draft",
                        "failed",
                        "rejected",
                        "waiting_dependencies",
                      ].includes(show.state)
                        ? `/evolution/proposals/${show.id}`
                        : "/evolution/proposals",
                      method: [
                        "draft",
                        "failed",
                        "rejected",
                        "waiting_dependencies",
                      ].includes(show.state)
                        ? "PUT"
                        : "POST",
                      value: { kind, target, title, reason, content, evidence },
                    });
                  }}
                >
                  {[
                    "draft",
                    "failed",
                    "rejected",
                    "waiting_dependencies",
                  ].includes(show.state)
                    ? "编辑"
                    : "复制"}
                </Button>
              </div>
              <p className="text-sm">{show.reason}</p>
              {show.evidence.length > 0 && (
                <Code value={show.evidence.join("\n")} />
              )}
              <h3 className="text-sm font-medium">候选版本</h3>
              <Code value={pretty(show.content)} />
              <h3 className="text-sm font-medium">基准版本</h3>
              <Code value={pretty(show.baseline)} />
              {show.report != null && (
                <>
                  <h3 className="text-sm font-medium">评测结果</h3>
                  <Code value={pretty(show.report)} />
                </>
              )}
            </div>
          )}
        </SheetContent>
      </Sheet>
      {editor && <RecordEditor {...editor} onClose={() => setEditor(null)} />}
      {decision && (
        <DecisionDialog {...decision} onClose={() => setDecision(null)} />
      )}
    </div>
  );
}
