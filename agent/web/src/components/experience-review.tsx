import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Empty } from "@/components/shared";

export const reviewLabels: Record<string, string> = {
  queued: "待审核",
  reviewing: "AI 审核中",
  retrying: "等待重试",
  failed: "待恢复",
  deferred: "等待可用上下文",
  approved: "审核通过",
  rejected: "未通过",
  merged: "已合并",
  stale: "版本已变化",
  error: "调用失败",
  manual: "人工调整",
  edited: "已编辑",
  requeued: "重新复核",
};

type Content = { title: string; problem: string; solution: string };
type Audit = {
  id: string;
  created_at: string;
  outcome: string;
  model?: string;
  error?: string;
  blockers?: string[];
  before?: Content;
  after?: Content;
  related_before?: (Content & { id: string })[];
  rounds?: {
    draft: {
      action: string;
      rationale: string;
      changes: string[];
      content: Content | null;
    };
    critique: {
      rationale: string;
      improvements: string[];
      scores: Record<string, number>;
    };
  }[];
};
export function ReviewTimeline({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["experience-review-history", id],
    queryFn: () => api<Audit[]>(`/experience-review/${id}/history`),
    refetchInterval: 3000,
  });
  return (
    <div className="space-y-4">
      {query.isError && <p role="alert">{query.error.message}</p>}
      <div className="space-y-3">
        {query.data?.map((item) => (
          <details
            key={item.id}
            className="space-y-4 rounded-lg bg-muted/40 p-4"
          >
            <summary className="cursor-pointer text-sm">
              <Badge variant="secondary">
                {reviewLabels[item.outcome] || item.outcome}
              </Badge>
              <span className="ml-3 text-xs text-muted-foreground">
                {new Date(item.created_at).toLocaleString("zh-CN")}
              </span>
            </summary>
            {item.model && (
              <p className="text-xs text-muted-foreground">{item.model}</p>
            )}
            {item.error && <p className="text-sm">{item.error}</p>}
            {!!item.blockers?.length && (
              <p className="text-sm">未生效：{item.blockers.join("；")}</p>
            )}
            {item.before && (
              <details className="text-sm">
                <summary className="cursor-pointer">原始经验</summary>
                <p className="mt-3 whitespace-pre-wrap">
                  {item.before.title}
                  {"\n"}
                  {item.before.problem}
                  {"\n"}
                  {item.before.solution}
                </p>
              </details>
            )}
            {item.rounds?.map((round, index) => (
              <details key={index} className="space-y-3 text-sm">
                <summary className="cursor-pointer">第 {index + 1} 轮</summary>
                <p className="leading-7">{round.draft.rationale}</p>
                {round.draft.changes.length > 0 && (
                  <ul className="list-inside list-disc">
                    {round.draft.changes.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                )}
                {round.draft.content && (
                  <details>
                    <summary className="cursor-pointer">提炼结果</summary>
                    <p className="mt-2 whitespace-pre-wrap leading-7">
                      {round.draft.content.title}
                      {"\n"}
                      {round.draft.content.problem}
                      {"\n"}
                      {round.draft.content.solution}
                    </p>
                  </details>
                )}
                <p className="whitespace-pre-wrap leading-6">
                  {round.critique.rationale}
                </p>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(round.critique.scores).map(([key, score]) => (
                    <Badge variant="secondary" key={key}>
                      {
                        (
                          {
                            generality: "通用性",
                            correctness: "合理性",
                            usefulness: "价值",
                            actionability: "可操作性",
                            evidence: "依据",
                          } as Record<string, string>
                        )[key]
                      }{" "}
                      {score}/5
                    </Badge>
                  ))}
                </div>
                {round.critique.improvements.map((s, i) => (
                  <p key={i}>{s}</p>
                ))}
              </details>
            ))}
            {!!item.related_before?.length && (
              <details className="text-sm">
                <summary className="cursor-pointer">合并来源</summary>
                {item.related_before.map((source) => (
                  <p
                    className="mt-2 whitespace-pre-wrap leading-6"
                    key={source.id}
                  >
                    {source.title}
                    {"\n"}
                    {source.problem}
                    {"\n"}
                    {source.solution}
                  </p>
                ))}
              </details>
            )}
          </details>
        ))}
      </div>
      {!query.data?.length && !query.isError && (
        <Empty>{query.isPending ? "加载中…" : "暂无审核记录"}</Empty>
      )}
    </div>
  );
}
