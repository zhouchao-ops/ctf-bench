import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { KeyRound, RefreshCw, Settings2 } from "lucide-react";
import { api, json } from "@/lib/api";
import { Field, Empty, Pending } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

type ModelConfig = {
  protocol: "openai" | "anthropic";
  base_url: string;
  model: string;
  context_window: number;
  compact_percent: number;
  max_output_tokens: number;
  token_parameter: "max_tokens" | "max_completion_tokens";
  has_api_key: boolean;
  ready: boolean;
  error: string | null;
};
const selectClass =
  "h-10 w-full rounded-md border border-input bg-white px-3 text-sm";

export function ModelSettings() {
  const query = useQuery({
    queryKey: ["model-service"],
    queryFn: () => api<ModelConfig>("/model-service/config"),
  });
  if (query.isPending) return <Empty>加载中…</Empty>;
  if (query.isError) return <p role="alert">{query.error.message}</p>;
  return <ModelForm initial={query.data} />;
}

function ModelForm({ initial }: { initial: ModelConfig }) {
  const [value, setValue] = useState(initial);
  const [saved, setSaved] = useState(initial);
  const [key, setKey] = useState("");
  const [clear, setClear] = useState(false);
  const [env, setEnv] = useState("");
  const [importedEnv, setImportedEnv] = useState("");
  const [importedKey, setImportedKey] = useState(false);
  const [models, setModels] = useState<string[]>([]);
  const client = useQueryClient();
  const update = <K extends keyof ModelConfig>(name: K, next: ModelConfig[K]) =>
    setValue((current) => ({ ...current, [name]: next }));
  const body = () => {
    const {
      ready: _ready,
      has_api_key: _has,
      error: _error,
      ...config
    } = value;
    return {
      ...config,
      api_key: key,
      clear_api_key: clear,
      env_text: importedEnv,
    };
  };
  const save = useMutation({
    mutationFn: () =>
      api<ModelConfig>("/model-service/config", json("PUT", body())),
    onSuccess: (result) => {
      setValue(result);
      setSaved(result);
      setKey("");
      setClear(false);
      setEnv("");
      setImportedEnv("");
      setImportedKey(false);
      client.invalidateQueries();
      toast.success("已保存，下次任务生效");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const check = useMutation({
    mutationFn: () =>
      api<{ latency_ms: number }>("/model-service/test", json("POST", body())),
    onSuccess: (r) => toast.success(`连接成功 · ${r.latency_ms} ms`),
    onError: (e: Error) => toast.error(e.message),
  });
  const discover = useMutation({
    mutationFn: () =>
      api<{ models: string[] }>("/model-service/models", json("POST", body())),
    onSuccess: (r) => {
      setModels(r.models);
      toast.success(
        r.models.length
          ? `已获取 ${r.models.length} 个模型`
          : "未返回模型列表，可直接填写模型名",
      );
    },
    onError: (e: Error) => toast.error(`${e.message}；也可直接填写模型名`),
  });
  const importConfig = useMutation({
    mutationFn: () =>
      api<{ fields: Partial<ModelConfig>; has_imported_key: boolean }>(
        "/model-service/import",
        json("POST", { env_text: env }),
      ),
    onSuccess: (r) => {
      setValue((v) => ({ ...v, ...r.fields }));
      setImportedEnv(env);
      setImportedKey(r.has_imported_key);
      setEnv("");
      setKey("");
      setClear(false);
      setModels([]);
      toast.success("已填入配置，请选择模型并保存");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const busy =
    save.isPending ||
    check.isPending ||
    discover.isPending ||
    importConfig.isPending;
  const sameProvider =
    value.base_url === saved.base_url && value.protocol === saved.protocol;
  return (
    <div className="max-w-3xl space-y-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-lg font-medium">
          <Settings2 className="size-5" />
          模型服务
        </div>
        <Badge variant="secondary">{saved.ready ? "已配置" : "待配置"}</Badge>
      </div>
      {saved.error && (
        <p role="alert" className="text-sm text-destructive">
          {saved.error}
        </p>
      )}
      <form
        className="space-y-6 rounded-xl bg-white p-6 shadow-xs"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label="接口模式">
          <select
            aria-label="接口模式"
            className={selectClass}
            value={value.protocol}
            onChange={(e) => {
              const protocol = e.target.value as ModelConfig["protocol"];
              setValue((v) => ({
                ...v,
                protocol,
                base_url:
                  protocol === "openai"
                    ? "https://api.openai.com/v1"
                    : "https://api.anthropic.com",
                model: "",
                token_parameter:
                  protocol === "openai"
                    ? "max_completion_tokens"
                    : "max_tokens",
              }));
              setModels([]);
              setKey("");
              setImportedEnv("");
              setImportedKey(false);
              setClear(false);
            }}
          >
            <option value="anthropic">Anthropic · Messages</option>
            <option value="openai">OpenAI · Chat Completions</option>
          </select>
        </Field>
        <Field label="API 地址">
          <Input
            aria-label="API 地址"
            value={value.base_url}
            required
            type="url"
            autoComplete="off"
            onChange={(e) => {
              update("base_url", e.target.value);
              setModels([]);
            }}
          />
        </Field>
        <Field
          label={
            importedKey
              ? "API Key（已从配置读入）"
              : sameProvider && saved.has_api_key
                ? "API Key（已配置，留空保留）"
                : "API Key"
          }
        >
          <Input
            type="password"
            aria-label="模型 API Key"
            autoComplete="new-password"
            value={key}
            disabled={clear}
            onChange={(e) => setKey(e.target.value)}
            placeholder={
              sameProvider && saved.has_api_key
                ? "留空保留已保存的 Key"
                : "输入 API Key"
            }
          />
        </Field>
        {saved.has_api_key && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setClear(!clear)}
          >
            {clear ? "取消清除 Key" : "清除已保存 Key"}
          </Button>
        )}
        <Field label="模型名称">
          <div className="flex flex-col gap-2 sm:flex-row">
            <Input
              aria-label="模型名称"
              list="provider-models"
              required
              value={value.model}
              autoComplete="off"
              placeholder="输入模型名称或从列表选择"
              onChange={(e) => update("model", e.target.value)}
            />
            <datalist id="provider-models">
              {models.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => discover.mutate()}
            >
              {discover.isPending ? (
                <Pending />
              ) : (
                <RefreshCw className="size-4" />
              )}
              获取模型
            </Button>
          </div>
        </Field>
        <details className="rounded-lg border p-4">
          <summary className="cursor-pointer text-sm font-medium">
            上下文与输出
          </summary>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="模型上下文容量（tokens）">
              <Input
                aria-label="模型上下文容量"
                type="number"
                min={16384}
                max={2000000}
                value={value.context_window}
                onChange={(e) =>
                  update("context_window", Number(e.target.value))
                }
              />
            </Field>
            <Field label="自动压缩阈值（%）">
              <Input
                aria-label="自动压缩阈值"
                type="number"
                min={30}
                max={85}
                value={value.compact_percent}
                onChange={(e) =>
                  update("compact_percent", Number(e.target.value))
                }
              />
            </Field>
            <Field label="单次输出上限（tokens）">
              <Input
                aria-label="单次输出上限"
                type="number"
                min={512}
                max={64000}
                value={value.max_output_tokens}
                onChange={(e) =>
                  update("max_output_tokens", Number(e.target.value))
                }
              />
            </Field>
            {value.protocol === "openai" && (
              <Field label="输出参数">
                <select
                  aria-label="输出参数"
                  className={selectClass}
                  value={value.token_parameter}
                  onChange={(e) =>
                    update(
                      "token_parameter",
                      e.target.value as ModelConfig["token_parameter"],
                    )
                  }
                >
                  <option value="max_completion_tokens">
                    max_completion_tokens
                  </option>
                  <option value="max_tokens">max_tokens</option>
                </select>
              </Field>
            )}
          </div>
        </details>
        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            disabled={busy}
            onClick={() => check.mutate()}
          >
            {check.isPending && <Pending />}检查连接
          </Button>
          <Button disabled={busy}>
            {save.isPending && <Pending />}保存配置
          </Button>
        </div>
      </form>
      <details className="rounded-xl bg-white p-6 shadow-xs">
        <summary className="cursor-pointer text-sm font-medium">
          <KeyRound className="mr-2 inline size-4" />
          从命令配置导入
        </summary>
        <div className="mt-4 space-y-3">
          <p className="text-sm text-muted-foreground">
            粘贴 deepseek-on 中的 export 配置行。
          </p>
          <Textarea
            aria-label="环境变量配置"
            value={env}
            autoComplete="off"
            spellCheck={false}
            className="min-h-32 font-mono text-sm [-webkit-text-security:disc]"
            onChange={(e) => setEnv(e.target.value)}
            placeholder="export ANTHROPIC_BASE_URL=…\nexport ANTHROPIC_AUTH_TOKEN=…\nexport ANTHROPIC_MODEL=…"
          />
          <Button
            type="button"
            variant="secondary"
            disabled={busy || !env.trim()}
            onClick={() => importConfig.mutate()}
          >
            {importConfig.isPending && <Pending />}填入配置
          </Button>
        </div>
      </details>
    </div>
  );
}
