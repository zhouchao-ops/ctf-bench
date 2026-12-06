import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Download, Upload } from "lucide-react";
import { toast } from "sonner";
import { api, json } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

const modules = {
  tools: "工具",
  toolsets: "工具集",
  experiences: "经验",
  cves: "CVE",
  suites: "评测集",
};
type Module = keyof typeof modules;
type Bundle = {
  format: string;
  version: number;
  module: Module;
  records: unknown[];
};
type Preview = {
  module: Module;
  total: number;
  created: number;
  updated: number;
  skipped: number;
  state: string;
};
const notes: Record<Module, string> = {
  tools:
    "包含工具定义和内嵌脚本，外部文件需另行复制。导入后按文件中的启用状态生效。",
  toolsets: "包含工具集名称与成员关系，请先导入所需工具。",
  experiences:
    "包含经验正文、标签和证据，不含已合并来源及审核历史。导入后进入待审核。",
  cves: "包含漏洞描述、影响产品与版本、修复建议和参考链接。",
  suites: "包含评测用例与断言，不含历史评测结果。",
};

export function TransferSettings() {
  const [module, setModule] = useState<Module>("tools");
  const [mode, setMode] = useState("skip");
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  function reset() {
    setBundle(null);
    setPreview(null);
    setError("");
    if (input.current) input.current.value = "";
  }
  async function load(file?: File) {
    setBundle(null);
    setPreview(null);
    setError("");
    if (!file) return;
    setBusy("reading");
    try {
      if (file.size > 20 * 1024 * 1024) throw new Error("文件不能超过 20 MB");
      const value = JSON.parse(await file.text());
      if (
        value?.format !== "kali-toolbox" ||
        value?.version !== 1 ||
        !Array.isArray(value?.records)
      )
        throw new Error("请选择本项目导出的 JSON 文件");
      if (value.module !== module)
        throw new Error(
          `文件不属于${modules[module]}模块，请切换模块后重新选择`,
        );
      setBundle(value);
    } catch (e) {
      setError(e instanceof Error ? e.message : "文件读取失败");
    } finally {
      setBusy("");
    }
  }
  async function download() {
    setBusy("export");
    setError("");
    try {
      const data = await api<Bundle>(`/transfers/${module}/export`);
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = `toolbox-${module}-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success(`已导出 ${data.records.length} 条${modules[module]}`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function inspect() {
    setBusy("preview");
    setError("");
    setPreview(null);
    try {
      setPreview(
        await api<Preview>(
          "/transfers/preview",
          json("POST", { bundle, mode }),
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function apply() {
    if (!preview) return;
    setBusy("import");
    setError("");
    try {
      const result = await api<Preview>(
        "/transfers/import",
        json("POST", { bundle, mode, expected_state: preview.state }),
      );
      await queryClient.invalidateQueries();
      toast.success(
        `导入完成：新增 ${result.created} 条，覆盖 ${result.updated} 条，跳过 ${result.skipped} 条`,
      );
      reset();
    } catch (e) {
      setError((e as Error).message);
      setPreview(null);
    } finally {
      setBusy("");
    }
  }
  return (
    <div className="max-w-3xl space-y-6">
      <div className="space-y-2">
        <Label htmlFor="transfer-module">数据模块</Label>
        <Select
          value={module}
          disabled={!!busy}
          onValueChange={(v) => {
            setModule(v as Module);
            reset();
          }}
        >
          <SelectTrigger id="transfer-module" className="w-full sm:w-64">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(modules).map(([id, name]) => (
              <SelectItem key={id} value={id}>
                {name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <p className="text-sm leading-6 text-muted-foreground">
          {notes[module]}
        </p>
      </div>
      <section className="space-y-4 rounded-xl bg-white p-5 shadow-xs">
        <h2 className="font-medium">导出{modules[module]}</h2>
        <Button variant="outline" onClick={download} disabled={!!busy}>
          <Download />
          {busy === "export" ? "导出中…" : "下载 JSON"}
        </Button>
      </section>
      <section className="space-y-5 rounded-xl bg-white p-5 shadow-xs">
        <h2 className="font-medium">导入{modules[module]}</h2>
        <div className="space-y-2">
          <Label htmlFor="transfer-file">JSON 文件</Label>
          <Input
            ref={input}
            id="transfer-file"
            type="file"
            accept=".json,application/json"
            disabled={!!busy}
            onChange={(e) => load(e.target.files?.[0])}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="transfer-mode">重复记录</Label>
          <Select
            value={mode}
            disabled={!!busy}
            onValueChange={(v) => {
              setMode(v);
              setPreview(null);
              setError("");
            }}
          >
            <SelectTrigger id="transfer-mode" className="w-full sm:w-64">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="skip">跳过已有记录</SelectItem>
              <SelectItem value="replace">覆盖已有记录</SelectItem>
            </SelectContent>
          </Select>
        </div>
        {bundle && (
          <p className="text-sm text-muted-foreground">
            文件包含 {bundle.records.length} 条{modules[module]}
          </p>
        )}
        {preview && (
          <div
            aria-label="导入检查"
            className="space-y-2 rounded-lg bg-muted/50 p-4 text-sm"
          >
            <p>
              新增 {preview.created} 条 · 覆盖 {preview.updated} 条 · 跳过{" "}
              {preview.skipped} 条
            </p>
            {preview.updated > 0 && (
              <p className="text-muted-foreground">
                覆盖会完整替换同标识记录，文件中未提供的可选字段恢复默认值。
              </p>
            )}
          </div>
        )}
        <div className="flex flex-wrap gap-3">
          <Button
            variant="outline"
            disabled={!bundle || !!busy}
            onClick={inspect}
          >
            {busy === "preview" ? "校验中…" : "检查导入"}
          </Button>
          <Button
            disabled={
              !preview || !!busy || preview.created + preview.updated === 0
            }
            onClick={apply}
          >
            <Upload />
            {busy === "import" ? "导入中…" : "确认导入"}
          </Button>
        </div>
      </section>
      {error && (
        <p
          role="alert"
          className="break-words whitespace-pre-wrap text-sm text-destructive"
        >
          {error}
        </p>
      )}
    </div>
  );
}
