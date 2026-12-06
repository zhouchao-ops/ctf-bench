import { useDeferredValue, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Plus,
  Search,
  Upload,
  Pencil,
  Trash2,
  ExternalLink,
} from "lucide-react";
import { api, json } from "@/lib/api";
import {
  severityLabels,
  sourceLabels,
  statusLabels,
  type CveRecord,
  type CveResults,
  type Severity,
} from "@/lib/cves";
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
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Confirm, Empty, Pending } from "@/components/shared";
import { CveEditor, CveImportDialog } from "@/components/cve-editor";

function SeverityBadge({ value }: { value: Severity }) {
  return (
    <Badge
      variant="secondary"
      className={
        value === "critical" || value === "high"
          ? "border-0 bg-red-50 text-red-700"
          : "border-0"
      }
    >
      {severityLabels[value]}
    </Badge>
  );
}

export function CvesPage() {
  const [search, setSearch] = useState("");
  const [product, setProduct] = useState("");
  const [severity, setSeverity] = useState("all");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [editor, setEditor] = useState<{ item: CveRecord | null } | null>(null);
  const [importing, setImporting] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);
  const deferredSearch = useDeferredValue(search);
  const deferredProduct = useDeferredValue(product);
  const client = useQueryClient();
  const params = new URLSearchParams({
    query: deferredSearch,
    product: deferredProduct,
    limit: "20",
    offset: String(offset),
  });
  if (severity !== "all") params.set("severity", severity);
  const query = useQuery({
    queryKey: ["cves", "list", params.toString()],
    queryFn: () => api<CveResults>(`/cves?${params}`),
  });
  const detail = useQuery({
    queryKey: ["cves", "detail", selected],
    queryFn: () => api<CveRecord>(`/cves/${selected}`),
    enabled: !!selected,
  });
  const remove = useMutation({
    mutationFn: () => api(`/cves/${deleting}`, json("DELETE")),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["cves"] });
      setSelected(null);
      setDeleting(null);
      setOffset(0);
      toast.success("已删除");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const record = detail.data;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">漏洞库</h1>
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-56 flex-1">
          <Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" />
          <Input
            aria-label="搜索漏洞"
            className="pl-9"
            placeholder="编号、关键词或标签"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setOffset(0);
            }}
          />
        </div>
        <Input
          aria-label="筛选产品"
          className="w-full sm:w-44"
          placeholder="产品名称"
          value={product}
          onChange={(e) => {
            setProduct(e.target.value);
            setOffset(0);
          }}
        />
        <Select
          value={severity}
          onValueChange={(v) => {
            setSeverity(v);
            setOffset(0);
          }}
        >
          <SelectTrigger className="w-32" aria-label="筛选严重程度">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">全部等级</SelectItem>
            {Object.entries(severityLabels).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button variant="outline" onClick={() => setImporting(true)}>
          <Upload />
          导入
        </Button>
        <Button onClick={() => setEditor({ item: null })}>
          <Plus />
          添加漏洞
        </Button>
      </div>
      {query.isError ? (
        <div role="alert" className="flex items-center gap-3 text-sm">
          <span>{query.error.message}</span>
          <Button variant="outline" onClick={() => query.refetch()}>
            重试
          </Button>
        </div>
      ) : query.isPending ? (
        <Empty>
          <Pending />
        </Empty>
      ) : !query.data?.items.length ? (
        search || product || severity !== "all" ? (
          <Empty>没有匹配的漏洞</Empty>
        ) : (
          <Empty>
            <div className="mx-auto max-w-xl space-y-3">
              <p>
                暂无漏洞。漏洞库收录手工记录、导入的参考数据，以及 Agent 通过
                <code>vulnerability_report</code> 上报的已利用漏洞。
              </p>
              <p>
                Agent 也可以用 <code>cve_search</code> / <code>cve_get</code>
                查询这里；任务中总结的方法论在经验库。
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="outline" onClick={() => setImporting(true)}>
                  <Upload />
                  导入 JSON
                </Button>
                <Button onClick={() => setEditor({ item: null })}>
                  <Plus />
                  添加漏洞
                </Button>
                <Button asChild variant="ghost">
                  <a href="#experiences">去经验库</a>
                </Button>
              </div>
            </div>
          </Empty>
        )
      ) : (
        <>
          <div className="overflow-hidden rounded-xl bg-white shadow-sm">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="min-w-72">漏洞</TableHead>
                  <TableHead className="min-w-32">影响产品</TableHead>
                  <TableHead>严重程度</TableHead>
                  <TableHead>来源</TableHead>
                  <TableHead>CVSS</TableHead>
                  <TableHead className="min-w-28">公开日期</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.items.map((item) => (
                  <TableRow key={item.cve_id}>
                    <TableCell className="max-w-lg">
                      <button
                        className="max-w-full space-y-1 text-left focus-visible:outline-2 focus-visible:outline-ring"
                        onClick={() => setSelected(item.cve_id)}
                      >
                        <span className="block font-mono text-xs text-muted-foreground">
                          {item.cve_id}
                        </span>
                        <span className="block whitespace-normal font-medium text-primary hover:underline">
                          {item.title}
                        </span>
                      </button>
                    </TableCell>
                    <TableCell className="max-w-56 whitespace-normal text-sm">
                      {item.products.join("、") || "—"}
                    </TableCell>
                    <TableCell>
                      <SeverityBadge value={item.severity} />
                    </TableCell>
                    <TableCell>
                      <Badge variant="secondary" className="border-0">
                        {sourceLabels[item.source || "manual"]}
                      </Badge>
                      <span className="ml-2 text-xs text-muted-foreground">
                        {statusLabels[item.status || "discovered"]}
                      </span>
                    </TableCell>
                    <TableCell>{item.cvss_score ?? "—"}</TableCell>
                    <TableCell className="text-muted-foreground">
                      {item.published_date || "—"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="flex items-center justify-between gap-3 text-sm">
            <span className="text-muted-foreground">
              共 {query.data.total} 条
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - 20))}
              >
                上一页
              </Button>
              <Button
                variant="outline"
                disabled={offset + 20 >= query.data.total}
                onClick={() => setOffset(offset + 20)}
              >
                下一页
              </Button>
            </div>
          </div>
        </>
      )}
      <Sheet
        open={!!selected}
        onOpenChange={(open) => !open && setSelected(null)}
      >
        <SheetContent
          aria-describedby={undefined}
          className="w-full overflow-y-auto sm:max-w-2xl"
        >
          <SheetHeader>
            <SheetTitle>{selected}</SheetTitle>
          </SheetHeader>
          <div className="space-y-7 px-6 pb-8">
            {detail.isPending ? (
              <Empty>
                <Pending />
              </Empty>
            ) : detail.isError ? (
              <p role="alert" className="text-sm">
                {detail.error.message}
              </p>
            ) : (
              record && (
                <>
                  <div className="space-y-4">
                    <h2 className="break-words text-xl font-semibold">
                      {record.title}
                    </h2>
                    <div className="flex flex-wrap items-center gap-3">
                      <SeverityBadge value={record.severity} />
                      <span className="text-sm text-muted-foreground">
                        CVSS {record.cvss_score ?? "未填写"}
                      </span>
                      {record.published_date && (
                        <span className="text-sm text-muted-foreground">
                          {record.published_date}
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <Badge variant="secondary" className="border-0">
                        {sourceLabels[record.source || "manual"]}
                      </Badge>
                      <Badge variant="secondary" className="border-0">
                        {statusLabels[record.status || "discovered"]}
                      </Badge>
                      {record.task_id && (
                        <a
                          href={`#agent/${record.task_id}`}
                          className="text-primary hover:underline"
                        >
                          关联任务 {record.task_id.slice(0, 8)}
                        </a>
                      )}
                    </div>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setEditor({ item: record })}
                      >
                        <Pencil />
                        编辑
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setDeleting(record.cve_id)}
                      >
                        <Trash2 />
                        删除
                      </Button>
                    </div>
                  </div>
                  {(
                    [
                      ["漏洞描述", record.description],
                      ["影响产品", record.products.join("、")],
                      ["影响版本", record.affected_versions],
                      ["修复建议", record.remediation],
                    ] as const
                  ).map(([label, value]) => (
                    <section key={label} className="space-y-2">
                      <h3 className="text-sm font-medium">{label}</h3>
                      <p className="whitespace-pre-wrap break-words text-sm leading-7 text-muted-foreground">
                        {value || "未填写"}
                      </p>
                    </section>
                  ))}
                  {record.evidence && (
                    <section className="space-y-2">
                      <h3 className="text-sm font-medium">利用证据</h3>
                      <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted/40 p-3 text-xs leading-6">
                        {record.evidence}
                      </pre>
                    </section>
                  )}
                  {!!record.references.length && (
                    <section className="space-y-3">
                      <h3 className="text-sm font-medium">参考链接</h3>
                      {record.references.map((url, i) => (
                        <a
                          key={`${url}-${i}`}
                          href={url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-start gap-2 text-sm text-primary hover:underline"
                        >
                          <ExternalLink className="mt-0.5 size-4 shrink-0" />
                          <span className="break-all">{url}</span>
                        </a>
                      ))}
                    </section>
                  )}
                  {!!record.tags.length && (
                    <div className="flex flex-wrap gap-2">
                      {record.tags.map((tag, i) => (
                        <Badge variant="secondary" key={`${tag}-${i}`}>
                          {tag}
                        </Badge>
                      ))}
                    </div>
                  )}
                  <p className="text-xs text-muted-foreground">
                    更新于 {new Date(record.updated_at).toLocaleString("zh-CN")}
                  </p>
                </>
              )
            )}
          </div>
        </SheetContent>
      </Sheet>
      {editor && (
        <CveEditor item={editor.item} onClose={() => setEditor(null)} />
      )}
      {importing && <CveImportDialog onClose={() => setImporting(false)} />}
      <Confirm
        open={!!deleting}
        title={`删除 ${deleting || ""}？`}
        pending={remove.isPending}
        onClose={() => setDeleting(null)}
        onConfirm={() => remove.mutate()}
      />
    </div>
  );
}
