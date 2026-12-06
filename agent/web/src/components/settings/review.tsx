import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, json } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Field, Pending, Empty } from "@/components/shared";
export type ReviewConfig = {
  yaml: string;
  has_api_key: boolean;
  ready: boolean;
  waiting_for_key?: boolean;
  pending_count?: number;
  error: string | null;
};

export function ReviewSettings() {
  const query = useQuery({
    queryKey: ["experience-review-config"],
    queryFn: () => api<ReviewConfig>("/experience-review/config"),
  });
  if (query.isPending) return <Empty>加载中…</Empty>;
  if (query.isError) return <p role="alert">{query.error.message}</p>;
  return (
    <div className="max-w-3xl space-y-5">
      <Badge variant="secondary">
        {query.data.waiting_for_key
          ? "待填写 Key"
          : query.data.ready
            ? "已启用"
            : "未启用"}
      </Badge>
      {query.data.error && <p role="alert">{query.data.error}</p>}
      <div className="rounded-xl bg-white p-6 shadow-xs">
        <ReviewForm value={query.data} />
      </div>
    </div>
  );
}
function ReviewForm({ value }: { value: ReviewConfig }) {
  const [yaml, setYaml] = useState(value.yaml);
  const [key, setKey] = useState("");
  const [clear, setClear] = useState(false);
  const client = useQueryClient();
  const body = () => ({ yaml, api_key: key || null, clear_api_key: clear });
  const check = useMutation({
    mutationFn: () =>
      api<{ ok: boolean; latency_ms: number }>(
        "/experience-review/test",
        json("POST", body()),
      ),
    onSuccess: (result) =>
      result.ok
        ? toast.success(`连接成功 · ${result.latency_ms} ms`)
        : toast.info("连接测试暂缓，详情已记录"),
    onError: (e: Error) => toast.error(`连接失败 · ${e.message}`),
  });
  const save = useMutation({
    mutationFn: () =>
      api<ReviewConfig>("/experience-review/config", json("PUT", body())),
    onSuccess: (saved) => {
      client.invalidateQueries();
      toast.success(
        saved.ready && saved.pending_count
          ? `已保存，${saved.pending_count} 条待审核经验将自动处理`
          : "已保存",
      );
      setYaml(saved.yaml);
      setKey("");
      setClear(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="接口模式">
        <select
          aria-label="审核接口模式"
          className="h-10 w-full rounded-md border px-3 text-sm"
          value={
            yaml.match(/^protocol:\s*["']?(openai|anthropic)/m)?.[1] || "openai"
          }
          onChange={(e) =>
            setYaml((text) =>
              /^protocol:/m.test(text)
                ? text.replace(/^protocol:.*$/m, `protocol: ${e.target.value}`)
                : `protocol: ${e.target.value}\n${text}`,
            )
          }
        >
          <option value="openai">OpenAI · Chat Completions</option>
          <option value="anthropic">Anthropic · Messages</option>
        </select>
      </Field>
      <Field label="YAML 配置文件">
        <Textarea
          aria-label="YAML 配置文件"
          className="min-h-80 font-mono text-sm"
          spellCheck={false}
          value={yaml}
          onChange={(e) => setYaml(e.target.value)}
        />
      </Field>
      <Field label="导入配置">
        <Input
          type="file"
          aria-label="导入配置"
          accept=".yaml,.yml,.json"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            if (file) {
              if (file.size > 16000) {
                toast.error("配置文件不能超过 16 KB");
                return;
              }
              try {
                setYaml(await file.text());
              } catch {
                toast.error("读取配置失败");
              }
            }
          }}
        />
      </Field>
      <Field
        label={value.has_api_key ? "API Key（已配置，留空保留）" : "API Key"}
      >
        <Input
          type="password"
          aria-label="API Key"
          autoComplete="new-password"
          value={key}
          disabled={clear}
          onChange={(e) => setKey(e.target.value)}
        />
      </Field>
      {value.has_api_key && (
        <Button
          type="button"
          variant={clear ? "secondary" : "ghost"}
          onClick={() => setClear(!clear)}
        >
          {clear ? "取消清除 Key" : "清除 Key"}
        </Button>
      )}
      <div className="flex justify-end gap-2">
        <Button
          type="button"
          variant="secondary"
          disabled={check.isPending || save.isPending}
          onClick={() => check.mutate()}
        >
          {check.isPending && <Pending />}测试连接
        </Button>
        <Button disabled={save.isPending || check.isPending}>
          {save.isPending && <Pending />}保存
        </Button>
      </div>
    </form>
  );
}
