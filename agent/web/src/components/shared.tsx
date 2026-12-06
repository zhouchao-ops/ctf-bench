import type { ReactNode } from "react";
import { Copy, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

export function Field({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      {children}
    </div>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-48 items-center justify-center text-sm text-muted-foreground">
      {children}
    </div>
  );
}
export function Pending() {
  return <Loader2 className="size-4 animate-spin" />;
}
export function StatusBadge({ value }: { value: string }) {
  const labels: Record<string, string> = {
    success: "成功",
    failed: "失败",
    timeout: "超时",
    cancelled: "中断",
    running: "运行中",
    queued: "排队中",
  };
  return (
    <Badge
      variant="secondary"
      className={
        ["failed", "timeout"].includes(value)
          ? "border-0 bg-red-50 text-red-700"
          : "border-0 font-normal"
      }
    >
      {labels[value] || value}
    </Badge>
  );
}
export function Code({ value }: { value: string }) {
  return (
    <div className="relative rounded-lg bg-neutral-50 p-4">
      <pre className="overflow-auto whitespace-pre-wrap break-all pr-8 font-mono text-xs leading-6">
        {value}
      </pre>
      <Button
        aria-label="复制"
        size="icon"
        variant="ghost"
        className="absolute top-2 right-2 size-8"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            toast.success("已复制");
          } catch {
            toast.error("复制失败");
          }
        }}
      >
        <Copy className="size-3.5" />
      </Button>
    </div>
  );
}
export function Confirm({
  title,
  open,
  onClose,
  onConfirm,
  pending,
}: {
  title: string;
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  pending: boolean;
}) {
  return (
    <AlertDialog open={open} onOpenChange={(value) => !value && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>此操作无法撤销。</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={pending}>取消</AlertDialogCancel>
          <AlertDialogAction
            disabled={pending}
            onClick={(event) => {
              event.preventDefault();
              onConfirm();
            }}
          >
            {pending && <Pending />}删除
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
