import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { toast } from "sonner";
import { api, json, pretty, type Source } from "@/lib/api";
import { type Experience } from "@/lib/experiences";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Empty, Pending, Code } from "@/components/shared";

function dateLabel(value?: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  return new Date(value).toLocaleDateString("zh-CN");
}

function SearchDialog({
  source,
  onClose,
}: {
  source: Source;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const search = useMutation({
    mutationFn: () =>
      api(`/knowledge/${source.id}/search`, json("POST", { query, limit: 5 })),
  });
  return (
    <Dialog open onOpenChange={(value) => !value && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[85svh] overflow-auto"
      >
        <DialogHeader>
          <DialogTitle>检索 · {source.name}</DialogTitle>
        </DialogHeader>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            search.mutate();
          }}
        >
          <Input
            aria-label="检索内容"
            required
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入检索内容"
          />
          <Button disabled={search.isPending}>
            {search.isPending ? <Pending /> : "检索"}
          </Button>
        </form>
        {search.error && (
          <div role="alert" className="text-sm text-red-700">
            {search.error.message}
          </div>
        )}
        {search.data !== undefined && <Code value={pretty(search.data)} />}
      </DialogContent>
    </Dialog>
  );
}

export function KnowledgePage() {
  const [searching, setSearching] = useState<Source | null>(null);
  const [filter, setFilter] = useState("");
  const client = useQueryClient();
  const sources = useQuery({
    queryKey: ["knowledge"],
    queryFn: () => api<Source[]>("/knowledge"),
  });
  const experiences = useQuery({
    queryKey: ["knowledge", "experiences"],
    queryFn: () => api<Experience[]>("/experiences"),
    refetchInterval: 10000,
  });
  const verified = useMemo(
    () =>
      (experiences.data || []).filter(
        (item) => item.status === "verified",
      ),
    [experiences.data],
  );
  const pendingCount = (experiences.data || []).filter(
    (item) => item.status === "pending",
  ).length;
  const filtered = useMemo(() => {
    const query = filter.trim().toLowerCase();
    if (!query) return verified;
    return verified.filter((item) =>
      [item.title, item.problem, item.solution, item.scope, ...(item.tags || [])]
        .join(" ")
        .toLowerCase()
        .includes(query),
    );
  }, [verified, filter]);
  const enable = useMutation({
    mutationFn: () =>
      api(
        "/knowledge",
        json("POST", {
          id: "project_experience",
          name: "项目经验",
          adapter: "experience",
          config: { scope: "project" },
          enabled: true,
        }),
      ),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["knowledge"] });
      toast.success("已启用项目经验源");
    },
    onError: (error: Error) => toast.error(error.message),
  });
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">知识库</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          已确认经验会直接展示在这里；未通过审核的经验不会被展示或检索。
        </p>
      </div>

      {pendingCount > 0 && (
        <div className="rounded-xl border border-dashed border-border/70 bg-white/60 p-4 text-sm text-muted-foreground">
          还有 {pendingCount} 条经验待审核，
          <a href="#experiences" className="ml-1 text-primary hover:underline">
            去经验库通过
          </a>
          后会自动加入知识库。
        </div>
      )}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-medium">
            已确认经验
            <span className="ml-2 text-xs font-normal text-muted-foreground">
              {verified.length} 条
            </span>
          </h2>
          <div className="relative w-full sm:w-80">
            <Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" />
            <Input
              aria-label="搜索已确认经验"
              className="pl-9"
              placeholder="搜索标题、问题、解决方法、标签"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </div>
        </div>
        {experiences.isError && (
          <Empty>{experiences.error.message}</Empty>
        )}
        {experiences.isPending && <Empty>加载中…</Empty>}
        {!experiences.isPending && filtered.length === 0 ? (
          <Empty>
            <div className="mx-auto max-w-xl space-y-3">
              <p>
                {verified.length === 0
                  ? "暂无已确认经验。去经验库把待审核经验「通过并生效」后，这里会自动出现。"
                  : "没有匹配的已确认经验。"}
              </p>
              {verified.length === 0 && (
                <Button asChild variant="ghost">
                  <a href="#experiences">去经验库</a>
                </Button>
              )}
            </div>
          </Empty>
        ) : (
          <div className="space-y-3">
            {filtered.map((item, index) => (
              <article
                key={item.id || `${item.title}-${index}`}
                className="rounded-xl bg-white p-5 shadow-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <h3 className="break-words font-medium">{item.title}</h3>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {item.verified_at
                      ? `已验证 ${dateLabel(item.verified_at)}`
                      : "已验证"}
                  </span>
                </div>
                <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-7 text-muted-foreground">
                  {item.problem}
                </p>
                <details className="mt-3 text-sm">
                  <summary className="cursor-pointer text-muted-foreground">
                    解决方法
                  </summary>
                  <p className="mt-2 whitespace-pre-wrap break-words leading-7">
                    {item.solution}
                  </p>
                </details>
                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <Badge variant="secondary" className="border-0">
                    {item.scope}
                  </Badge>
                  {item.tool && (
                    <Badge variant="secondary" className="border-0">
                      {item.tool}
                    </Badge>
                  )}
                  {item.tags?.map((tag) => (
                    <Badge
                      key={tag}
                      variant="secondary"
                      className="border-0"
                    >
                      {tag}
                    </Badge>
                  ))}
                  {!!item.evidence?.length && (
                    <span className="text-xs text-muted-foreground">
                      证据 {item.evidence.length} 条
                    </span>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <div>
          <h2 className="text-sm font-medium">检索源</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Agent 通过 knowledge_search 检索这里启用的源；项目经验源只返回已生效经验。
          </p>
        </div>
        <div className="rounded-xl bg-white p-2 shadow-xs">
          {sources.isError && <Empty>{sources.error.message}</Empty>}
          {sources.isPending && <Empty>加载中…</Empty>}
          {sources.data?.map((source) => (
            <div
              key={source.id}
              className="flex flex-wrap items-center gap-4 px-5 py-6"
            >
              <span className="min-w-36 flex-1 text-sm font-medium">
                {source.name}
              </span>
              <Badge variant="secondary">
                {!source.available
                  ? "待接入"
                  : source.enabled
                    ? "已启用"
                    : "已停用"}
              </Badge>
              <Button
                variant="secondary"
                size="sm"
                disabled={!source.available || !source.enabled}
                onClick={() => setSearching(source)}
              >
                检索
              </Button>
            </div>
          ))}
          {sources.data?.length === 0 && (
            <Empty>
              <div className="mx-auto max-w-xl space-y-3">
                <p>
                  还没有检索源。启用项目经验源后，Agent 可以通过
                  <code>knowledge_search</code> 检索已确认经验。
                </p>
                <div className="flex flex-wrap justify-center gap-2">
                  <Button
                    onClick={() => enable.mutate()}
                    disabled={enable.isPending}
                  >
                    <Plus />
                    启用项目经验源
                  </Button>
                  <Button asChild variant="ghost">
                    <a href="#settings/sources">高级配置</a>
                  </Button>
                </div>
              </div>
            </Empty>
          )}
        </div>
      </section>

      {searching && (
        <SearchDialog source={searching} onClose={() => setSearching(null)} />
      )}
    </div>
  );
}
