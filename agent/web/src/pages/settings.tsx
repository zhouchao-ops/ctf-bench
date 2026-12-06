import { lazy, Suspense } from "react";
import type { Status, Tool } from "@/lib/api";
import { settingsTabs } from "@/lib/navigation";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";

const ModelSettings = lazy(() =>
  import("@/components/settings/model").then((m) => ({
    default: m.ModelSettings,
  })),
);

const ReviewSettings = lazy(() =>
  import("@/components/settings/review").then((m) => ({
    default: m.ReviewSettings,
  })),
);
const ConnectionSettings = lazy(() =>
  import("@/pages/connection").then((m) => ({ default: m.ConnectionSettings })),
);
const SourceSettings = lazy(() =>
  import("@/components/settings/sources").then((m) => ({
    default: m.SourceSettings,
  })),
);
const EvaluationSettings = lazy(() =>
  import("@/components/settings/evaluation").then((m) => ({
    default: m.EvaluationSettings,
  })),
);

const ToolchainSettings = lazy(() =>
  import("@/components/settings/toolchains").then((m) => ({
    default: m.ToolchainSettings,
  })),
);

export function SettingsPage({
  section,
  status,
  tools,
  onNavigate,
}: {
  section: string;
  status?: Status;
  tools: Tool[];
  onNavigate: (route: string) => void;
}) {
  return (
    <div className="space-y-7">
      <h1 className="text-2xl font-semibold tracking-tight">设置</h1>
      <Tabs
        value={section}
        onValueChange={(value) => onNavigate(`settings/${value}`)}
      >
        <div className="mb-6 overflow-x-auto">
          <TabsList aria-label="设置分类">
            {settingsTabs.map((tab) => (
              <TabsTrigger key={tab.id} value={tab.id}>
                {tab.label}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        <Suspense fallback={<Skeleton className="h-80 w-full" />}>
          <TabsContent value="model">
            <ModelSettings />
          </TabsContent>
          <TabsContent value="toolchains">
            <ToolchainSettings />
          </TabsContent>
          <TabsContent value="review">
            <ReviewSettings />
          </TabsContent>
          <TabsContent value="connection">
            <ConnectionSettings status={status} />
          </TabsContent>
          <TabsContent value="sources">
            <SourceSettings />
          </TabsContent>
          <TabsContent value="evaluation">
            <EvaluationSettings tools={tools} />
          </TabsContent>
        </Suspense>
      </Tabs>
    </div>
  );
}
