import { Check, ChevronRight, MoreHorizontal } from "lucide-react";
import { type Experience, experienceLabels } from "@/lib/experiences";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Empty } from "@/components/shared";
import { ReviewTimeline, reviewLabels } from "@/components/experience-review";

export function dateLabel(value?: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  return new Date(value).toLocaleDateString("zh-CN");
}

export function ExperienceDetail({
  item,
  onClose,
  onEdit,
  onVerify,
  onRetry,
  onInvalidate,
  onDelete,
  onMerged,
  retrying,
}: {
  item?: Experience;
  onClose: () => void;
  onEdit: (item: Experience) => void;
  onVerify: (item: Experience) => void;
  onRetry: (id: string) => void;
  onInvalidate: (item: Experience) => void;
  onDelete: (item: Experience) => void;
  onMerged: (item: Experience) => void;
  retrying: boolean;
}) {
  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent
        aria-describedby={undefined}
        className="w-full gap-0 overflow-y-auto border-0 sm:max-w-2xl"
      >
        {item ? (
          <>
            <SheetHeader className="gap-3 px-6 pt-8 pb-5 pr-12">
              <Badge variant="secondary" className="w-fit border-0 font-normal">
                {experienceLabels[item.status!]}
              </Badge>
              <SheetTitle className="text-xl leading-8">
                {item.title}
              </SheetTitle>
            </SheetHeader>
            <div className="flex items-center justify-between px-6 pb-5">
              <span className="text-xs text-muted-foreground">
                更新于 {dateLabel(item.updated_at)}
              </span>
              <div className="flex items-center gap-1">
                {item.status !== "verified" && item.status !== "merged" && (
                  <Button size="sm" onClick={() => onVerify(item)}>
                    <Check />
                    通过并生效
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => onEdit(item)}
                >
                  编辑
                </Button>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button size="icon" variant="ghost" aria-label="经验操作">
                      <MoreHorizontal />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    {item.status !== "merged" && (
                      <DropdownMenuItem
                        disabled={
                          retrying || item.review?.state === "reviewing"
                        }
                        onClick={() => onRetry(item.id!)}
                      >
                        重新审核
                      </DropdownMenuItem>
                    )}
                    {item.status !== "invalid" && item.status !== "merged" && (
                      <DropdownMenuItem onClick={() => onInvalidate(item)}>
                        标记失效
                      </DropdownMenuItem>
                    )}
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      variant="destructive"
                      onClick={() => onDelete(item)}
                    >
                      删除
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </div>
            </div>
            <Tabs
              key={item.id}
              defaultValue="content"
              className="gap-6 px-6 pb-8"
            >
              <TabsList>
                <TabsTrigger value="content">内容</TabsTrigger>
                <TabsTrigger value="sources">来源</TabsTrigger>
                <TabsTrigger value="review">审核</TabsTrigger>
              </TabsList>
              <TabsContent value="content" className="space-y-6">
                {item.merged_into && (
                  <Button variant="secondary" onClick={() => onMerged(item)}>
                    查看合并后的经验
                    <ChevronRight />
                  </Button>
                )}
                <section className="space-y-2">
                  <h2 className="text-sm font-medium">问题</h2>
                  <p className="whitespace-pre-wrap break-words text-sm leading-7 text-muted-foreground">
                    {item.problem}
                  </p>
                </section>
                <section className="space-y-2">
                  <h2 className="text-sm font-medium">解决方法</h2>
                  <p className="whitespace-pre-wrap break-words text-sm leading-7">
                    {item.solution}
                  </p>
                </section>
                {!!item.tags.length && (
                  <div className="flex flex-wrap gap-2">
                    {item.tags.map((value) => (
                      <Badge
                        key={value}
                        variant="secondary"
                        className="border-0 font-normal"
                      >
                        {value}
                      </Badge>
                    ))}
                  </div>
                )}
              </TabsContent>
              <TabsContent value="sources" className="space-y-8">
                <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-4 text-sm">
                  <dt className="text-muted-foreground">适用范围</dt>
                  <dd className="break-words">{item.scope}</dd>
                  <dt className="text-muted-foreground">关联工具</dt>
                  <dd className="break-words">{item.tool || "—"}</dd>
                  <dt className="text-muted-foreground">工具版本</dt>
                  <dd className="break-all">{item.revision || "—"}</dd>
                  <dt className="text-muted-foreground">有效期至</dt>
                  <dd>
                    {item.expires_at ? dateLabel(item.expires_at) : "长期有效"}
                  </dd>
                </dl>
                <section className="space-y-3">
                  <h2 className="text-sm font-medium">来源证据</h2>
                  {item.evidence.length ? (
                    <ol className="list-inside list-decimal space-y-4 text-sm leading-7 text-muted-foreground">
                      {item.evidence.map((value, index) => (
                        <li
                          key={index}
                          className="whitespace-pre-wrap break-words"
                        >
                          {value}
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="text-sm text-muted-foreground">暂无来源</p>
                  )}
                </section>
              </TabsContent>
              <TabsContent value="review" className="space-y-5">
                {item.review && (
                  <div className="space-y-3">
                    <Badge variant="secondary" className="border-0">
                      {reviewLabels[item.review.state] || item.review.state}
                    </Badge>
                    {item.review.note && (
                      <details className="text-sm">
                        <summary className="cursor-pointer text-muted-foreground">
                          当前审核意见
                        </summary>
                        <p className="mt-3 whitespace-pre-wrap break-words leading-7">
                          {item.review.note}
                        </p>
                      </details>
                    )}
                  </div>
                )}
                <ReviewTimeline id={item.id!} />
              </TabsContent>
            </Tabs>
          </>
        ) : (
          <>
            <SheetHeader>
              <SheetTitle>经验详情</SheetTitle>
            </SheetHeader>
            <Empty>经验已删除</Empty>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
