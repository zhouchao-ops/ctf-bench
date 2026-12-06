import { useDeferredValue, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ChevronDown, ChevronRight, Plus, Search } from "lucide-react";
import { api, json } from "@/lib/api";
import {
  compareText,
  experienceLabels,
  experienceSorts,
  qualityOf,
  selectExperiences,
  topicOf,
  type Experience,
} from "@/lib/experiences";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Empty, Confirm } from "@/components/shared";
import { ExperienceEditor } from "@/components/experience-editor";
import { ExperienceDetail, dateLabel } from "@/components/experience-detail";
import { DecisionDialog } from "@/components/record-editor";

const blank: Experience = {
  title: "",
  problem: "",
  solution: "",
  scope: "project",
  evidence: [],
  tags: [],
  tool: null,
  revision: null,
  expires_at: null,
};
const pageSize = 20;

export function ExperiencesPage() {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editor, setEditor] = useState<Experience | null>(null);
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const [status, setStatus] = useState("all");
  const [tag, setTag] = useState("");
  const [sort, setSort] = useState("topic");
  const [limit, setLimit] = useState(pageSize);
  const [decision, setDecision] = useState<{
    title: string;
    path: string;
    defaultNote?: string;
  } | null>(null);
  const [deleting, setDeleting] = useState<Experience | null>(null);
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["experiences"],
    queryFn: () => api<Experience[]>("/experiences"),
    refetchInterval: 3000,
  });
  const retry = useMutation({
    mutationFn: (id: string) =>
      api(`/experience-review/${id}/retry`, json("POST")),
    onSuccess: () => {
      client.invalidateQueries();
      toast.success("已加入审核队列");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => api(`/experiences/${deleting?.id}`, json("DELETE")),
    onSuccess: () => {
      client.invalidateQueries();
      if (selectedId === deleting?.id) setSelectedId(null);
      setDeleting(null);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const filtered = useMemo(
    () =>
      selectExperiences(query.data || [], {
        search: deferredSearch,
        status,
        tag,
        sort,
      }),
    [query.data, deferredSearch, status, tag, sort],
  );
  const tags = useMemo(
    () =>
      [...new Set((query.data || []).flatMap((item) => item.tags))]
        .filter(Boolean)
        .sort(compareText),
    [query.data],
  );
  const groups = useMemo(() => {
    const result = new Map<string, { items: Experience[]; total: number }>();
    filtered.forEach((item, index) => {
      const key = sort === "topic" ? topicOf(item) : "";
      const group = result.get(key) || { items: [], total: 0 };
      group.total++;
      if (index < limit) group.items.push(item);
      result.set(key, group);
    });
    return [...result.entries()].filter(([, group]) => group.items.length);
  }, [filtered, limit, sort]);
  const selected = query.data?.find((item) => item.id === selectedId);
  const openMerged = (item: Experience) => {
    let target = item;
    const visited = new Set<string>();
    while (target.merged_into) {
      if (visited.has(target.merged_into))
        return toast.error("合并记录存在循环");
      visited.add(target.merged_into);
      const next = query.data?.find((value) => value.id === target.merged_into);
      if (!next) return toast.error("合并后的经验已删除");
      target = next;
    }
    setSelectedId(target.id!);
  };
  const rows = (items: Experience[]) => (
    <div className="space-y-1">
      {items.map((item) => (
        <Button
          key={item.id}
          variant="ghost"
          className="h-auto w-full justify-start gap-4 rounded-lg px-4 py-4 text-left whitespace-normal sm:px-5"
          onClick={() => setSelectedId(item.id!)}
        >
          <span className="min-w-0 flex-1 space-y-1.5">
            <span className="line-clamp-2 text-sm font-medium leading-6">
              {item.title}
            </span>
            <span className="line-clamp-1 text-xs font-normal text-muted-foreground">
              {item.problem}
            </span>
          </span>
          <span className="flex shrink-0 flex-col items-end gap-2">
            <Badge variant="secondary" className="border-0 font-normal">
              {experienceLabels[item.status!] || "待审核"}
            </Badge>
            <span className="text-xs font-normal tabular-nums text-muted-foreground">
              {sort === "quality"
                ? qualityOf(item) < 0
                  ? "未评分"
                  : `${qualityOf(item).toFixed(1)} / 5`
                : dateLabel(item.updated_at)}
            </span>
          </span>
          <ChevronRight className="hidden text-muted-foreground sm:block" />
        </Button>
      ))}
    </div>
  );
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">经验库</h1>
        <Button onClick={() => setEditor(blank)}>
          <Plus />
          添加经验
        </Button>
      </div>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          {Object.entries({ all: "全部", ...experienceLabels }).map(
            ([key, label]) => (
              <Button
                key={key}
                size="sm"
                variant={status === key ? "secondary" : "ghost"}
                aria-pressed={status === key}
                onClick={() => {
                  setStatus(key);
                  setLimit(pageSize);
                }}
              >
                {label}
                <span className="text-xs tabular-nums text-muted-foreground">
                  {
                    (query.data || []).filter(
                      (item) => key === "all" || item.status === key,
                    ).length
                  }
                </span>
              </Button>
            ),
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-48 flex-1">
            <Search className="absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <Input
              aria-label="搜索经验"
              placeholder="搜索标题、内容或标签"
              className="border-0 bg-white pl-9 shadow-xs"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setLimit(pageSize);
              }}
            />
          </div>
          <Select
            value={tag ? `tag:${tag}` : "all"}
            onValueChange={(value) => {
              setTag(value === "all" ? "" : value.slice(4));
              setLimit(pageSize);
            }}
          >
            <SelectTrigger
              aria-label="筛选标签"
              className="max-w-48 border-0 bg-white"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部标签</SelectItem>
              {tags.map((value) => (
                <SelectItem key={value} value={`tag:${value}`}>
                  {value}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select
            value={sort}
            onValueChange={(value) => {
              setSort(value);
              setLimit(pageSize);
            }}
          >
            <SelectTrigger aria-label="经验排序" className="border-0 bg-white">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(experienceSorts).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
      {query.isError && <p role="alert">{query.error.message}</p>}
      <div className="rounded-xl bg-white p-2 shadow-xs">
        {groups.map(([topic, group]) =>
          topic ? (
            <details key={topic} open className="group/topic">
              <summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg px-4 py-3 text-sm font-medium hover:bg-muted/50 focus-visible:outline-ring sm:px-5 [&::-webkit-details-marker]:hidden">
                <ChevronDown className="size-4 -rotate-90 text-muted-foreground transition-transform group-open/topic:rotate-0" />
                {topic}
                <span className="ml-auto text-xs font-normal tabular-nums text-muted-foreground">
                  {group.total}
                </span>
              </summary>
              {rows(group.items)}
            </details>
          ) : (
            <div key="list">{rows(group.items)}</div>
          ),
        )}
        {!filtered.length && (
          <Empty>
            {query.isPending
              ? "加载中…"
              : search || tag
                ? "没有匹配的经验"
                : "暂无经验"}
          </Empty>
        )}
        {!!filtered.length && (
          <div className="flex items-center justify-between px-4 py-3 text-xs text-muted-foreground sm:px-5">
            <span>{filtered.length} 条经验</span>
            {limit < filtered.length && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setLimit((value) => value + pageSize)}
              >
                加载更多
              </Button>
            )}
          </div>
        )}
      </div>
      {selectedId && (
        <ExperienceDetail
          item={selected}
          onClose={() => setSelectedId(null)}
          onEdit={setEditor}
          onVerify={(item) =>
            setDecision({
              title: "通过并生效",
              path: `/experiences/${item.id}/verified`,
              defaultNote: "手动审核通过",
            })
          }
          onRetry={(id) => retry.mutate(id)}
          retrying={retry.isPending}
          onDelete={setDeleting}
          onMerged={openMerged}
          onInvalidate={(item) =>
            setDecision({
              title: "标记失效",
              path: `/experiences/${item.id}/invalid`,
              defaultNote: "手动标记失效",
            })
          }
        />
      )}
      {editor && (
        <ExperienceEditor item={editor} onClose={() => setEditor(null)} />
      )}
      {decision && (
        <DecisionDialog {...decision} onClose={() => setDecision(null)} />
      )}
      <Confirm
        open={!!deleting}
        title={`删除「${deleting?.title}」？`}
        pending={remove.isPending}
        onClose={() => setDeleting(null)}
        onConfirm={() => remove.mutate()}
      />
    </div>
  );
}
