import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, json } from "@/lib/api";
import type { Experience } from "@/lib/experiences";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { Field, Pending } from "@/components/shared";

export function ExperienceEditor({
  item,
  onClose,
}: {
  item: Experience;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(item);
  const [evidence, setEvidence] = useState(item.evidence.join("\n"));
  const [tags, setTags] = useState(item.tags.join(", "));
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () => {
      const { title, problem, solution, scope, tool, revision, expires_at } =
        draft;
      return api(
        item.id ? `/experiences/${item.id}` : "/experiences",
        json(item.id ? "PUT" : "POST", {
          title,
          problem,
          solution,
          scope,
          tool: tool || null,
          revision: revision || null,
          expires_at: expires_at || null,
          evidence: evidence
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean),
          tags: tags
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
        }),
      );
    },
    onSuccess: () => {
      client.invalidateQueries();
      onClose();
      toast.success("已进入 AI 审核队列");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        aria-describedby={undefined}
        className="max-h-[90svh] overflow-y-auto sm:max-w-2xl"
      >
        <DialogHeader>
          <DialogTitle>{item.id ? "编辑经验" : "添加经验"}</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          {(
            [
              ["title", "标题"],
              ["problem", "问题"],
              ["solution", "解决方法"],
              ["scope", "适用范围"],
              ["tool", "关联工具"],
              ["revision", "工具版本"],
              ["expires_at", "过期时间（ISO 8601）"],
            ] as const
          ).map(([key, label]) => (
            <Field key={key} label={label}>
              {["problem", "solution"].includes(key) ? (
                <Textarea
                  aria-label={label}
                  required
                  rows={4}
                  value={draft[key] || ""}
                  onChange={(e) =>
                    setDraft({ ...draft, [key]: e.target.value })
                  }
                />
              ) : (
                <Input
                  aria-label={label}
                  required={["title", "scope"].includes(key)}
                  value={draft[key] || ""}
                  onChange={(e) =>
                    setDraft({ ...draft, [key]: e.target.value })
                  }
                />
              )}
            </Field>
          ))}
          <Field label="证据（每行一条）">
            <Textarea
              aria-label="证据"
              value={evidence}
              onChange={(e) => setEvidence(e.target.value)}
            />
          </Field>
          <Field label="标签">
            <Input
              aria-label="标签"
              value={tags}
              onChange={(e) => setTags(e.target.value)}
            />
          </Field>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              取消
            </Button>
            <Button disabled={save.isPending}>
              {save.isPending && <Pending />}保存
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
