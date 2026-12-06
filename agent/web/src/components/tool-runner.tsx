import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Square } from "lucide-react";
import { api, json, type Tool, type Run, type RunResult } from "@/lib/api";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Empty, Field, Pending } from "@/components/shared";
import { RunOutput } from "@/components/run-output";

export function ToolRunner({
  tool,
  onClose,
}: {
  tool: Tool;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<string, unknown>>(
    Object.fromEntries(
      Object.entries(tool.input_schema.properties)
        .filter(([, p]) => p.default !== undefined)
        .map(([key, p]) => [key, p.default]),
    ),
  );
  const client = useQueryClient();
  const run = useMutation({
    mutationFn: () =>
      api<RunResult>(
        `/tools/${tool.name}/start`,
        json("POST", { arguments: values }),
      ),
    onSettled: () => client.invalidateQueries({ queryKey: ["runs"] }),
  });
  const detail = useQuery({
    queryKey: ["run", run.data?.id],
    queryFn: () => api<Run>(`/runs/${run.data!.id}`),
    enabled: !!run.data?.id,
    refetchInterval: (query) =>
      !query.state.data ||
      ["queued", "running"].includes(query.state.data.status)
        ? 500
        : false,
  });
  const result = detail.data?.result || run.data;
  const active =
    run.isPending ||
    (!!result && ["queued", "running"].includes(result.status));
  const cancel = useMutation({
    mutationFn: () => api(`/runs/${run.data!.id}/cancel`, json("POST")),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: ["run", run.data?.id] }),
  });
  useEffect(() => {
    if (result && !["queued", "running"].includes(result.status)) {
      client.invalidateQueries({ queryKey: ["runs"] });
      client.invalidateQueries({ queryKey: ["status"] });
    }
  }, [client, result?.status]);
  const update = (key: string, value: unknown) =>
    setValues((old) => ({ ...old, [key]: value }));
  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent
        aria-describedby={undefined}
        className="w-full overflow-y-auto sm:max-w-xl"
      >
        <SheetHeader>
          <SheetTitle>{tool.title}</SheetTitle>
        </SheetHeader>
        <div className="space-y-6 px-6 pb-8">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run.mutate();
            }}
            className="space-y-5"
          >
            {Object.entries(tool.input_schema.properties).map(
              ([key, param]) => (
                <Field
                  key={key}
                  label={`${param.title || key}${tool.input_schema.required?.includes(key) ? " *" : ""}`}
                >
                  {param.enum ? (
                    <Select
                      value={String(values[key] ?? "")}
                      onValueChange={(value) =>
                        update(
                          key,
                          param.enum?.find((item) => String(item) === value),
                        )
                      }
                    >
                      <SelectTrigger
                        aria-label={param.title || key}
                        className="w-full"
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {param.enum.map((value) => (
                          <SelectItem key={String(value)} value={String(value)}>
                            {String(value)}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  ) : param.type === "boolean" ? (
                    <Switch
                      aria-label={param.title || key}
                      checked={!!values[key]}
                      onCheckedChange={(value) => update(key, value)}
                    />
                  ) : param.type === "string" ? (
                    <Textarea
                      aria-label={param.title || key}
                      required={tool.input_schema.required?.includes(key)}
                      value={String(values[key] ?? "")}
                      onChange={(e) =>
                        update(
                          key,
                          !tool.input_schema.required?.includes(key) &&
                            e.target.value === ""
                            ? undefined
                            : e.target.value,
                        )
                      }
                      rows={3}
                    />
                  ) : (
                    <Input
                      aria-label={param.title || key}
                      type="number"
                      step={param.type === "integer" ? 1 : "any"}
                      required={tool.input_schema.required?.includes(key)}
                      value={String(values[key] ?? "")}
                      onChange={(e) =>
                        update(
                          key,
                          e.target.value === ""
                            ? undefined
                            : Number(e.target.value),
                        )
                      }
                    />
                  )}
                </Field>
              ),
            )}
            <Button
              className="w-full"
              type="submit"
              disabled={active || !tool.enabled || !tool.available}
            >
              {active ? <Pending /> : <Play className="size-4" />}
              {active ? "执行中" : "运行工具"}
            </Button>
            {active && run.data && (
              <Button
                type="button"
                variant="secondary"
                className="w-full"
                disabled={cancel.isPending}
                onClick={() => cancel.mutate()}
              >
                <Square />
                停止执行
              </Button>
            )}
          </form>
          {(run.error || detail.error || cancel.error) && (
            <div
              role="alert"
              className="rounded-lg bg-red-50 p-4 text-sm text-red-700"
            >
              {(run.error || detail.error || cancel.error)?.message}
            </div>
          )}
          {result ? (
            <RunOutput result={result} />
          ) : (
            !run.isPending && <Empty>等待执行</Empty>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
