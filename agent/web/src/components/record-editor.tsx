import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, json, pretty } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { Field, Pending } from "@/components/shared";

export function RecordEditor({
  title,
  value,
  path,
  method = "POST",
  onClose,
}: {
  title: string;
  value: unknown;
  path: string | ((value: Record<string, unknown>) => string);
  method?: string;
  onClose: () => void;
}) {
  const [text, setText] = useState(pretty(value));
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () => {
      const body = JSON.parse(text);
      return api(
        typeof path === "function" ? path(body) : path,
        json(method, body),
      );
    },
    onSuccess: () => {
      client.invalidateQueries();
      onClose();
      toast.success("已保存");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent aria-describedby={undefined} className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
          className="space-y-5"
        >
          <Textarea
            aria-label={title}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="h-[55svh] font-mono text-xs"
            spellCheck={false}
          />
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
export function DecisionDialog({
  title,
  path,
  extra,
  defaultNote = "",
  onClose,
}: {
  title: string;
  path: string;
  extra?: Record<string, unknown>;
  defaultNote?: string;
  onClose: () => void;
}) {
  const [note, setNote] = useState(defaultNote);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () => api(path, json("POST", { ...extra, note })),
    onSuccess: () => {
      client.invalidateQueries();
      onClose();
      toast.success("已完成");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label="审核备注">
            <Input
              aria-label="审核备注"
              required
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>
              取消
            </Button>
            <Button disabled={save.isPending || !note.trim()}>
              {save.isPending && <Pending />}确认
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
