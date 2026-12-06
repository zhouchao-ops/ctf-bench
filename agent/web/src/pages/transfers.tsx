import { TransferSettings } from "@/components/settings/transfers";

export function TransfersPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">导入导出</h1>
      <TransferSettings />
    </div>
  );
}
