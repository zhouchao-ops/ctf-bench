import { lazy, Suspense, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Menu, ChevronRight, ShieldCheck, Radio } from "lucide-react";
import { navigation, navigationGroups, resolveRoute } from "@/lib/navigation";
import { api, type Status, type Tool } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
const ToolsPage = lazy(() =>
  import("@/pages/tools").then((module) => ({ default: module.ToolsPage })),
);
const OverviewPage = lazy(() =>
  import("@/pages/overview").then((m) => ({ default: m.OverviewPage })),
);
const EvolutionPage = lazy(() =>
  import("@/pages/evolution").then((m) => ({ default: m.EvolutionPage })),
);
const ExperiencesPage = lazy(() =>
  import("@/pages/experiences").then((m) => ({ default: m.ExperiencesPage })),
);
const CvesPage = lazy(() =>
  import("@/pages/cves").then((m) => ({ default: m.CvesPage })),
);
const ToolsetsPage = lazy(() =>
  import("@/pages/toolsets").then((module) => ({
    default: module.ToolsetsPage,
  })),
);
const KnowledgePage = lazy(() =>
  import("@/pages/knowledge").then((module) => ({
    default: module.KnowledgePage,
  })),
);
const RunsPage = lazy(() =>
  import("@/pages/runs").then((module) => ({ default: module.RunsPage })),
);
const SettingsPage = lazy(() =>
  import("@/pages/settings").then((module) => ({
    default: module.SettingsPage,
  })),
);

const TransfersPage = lazy(() =>
  import("@/pages/transfers").then((m) => ({ default: m.TransfersPage })),
);
const SystemPage = lazy(() =>
  import("@/pages/system").then((m) => ({ default: m.SystemPage })),
);

const MissionControl = lazy(() =>
  import("@/pages/mission-control").then((m) => ({
    default: m.MissionControl,
  })),
);
const SkillsPage = lazy(() =>
  import("@/pages/skills").then((m) => ({ default: m.SkillsPage })),
);

export default function App() {
  const [route, setRoute] = useState(() => resolveRoute(location.hash));
  const [page, section = "review"] = route.split("/");
  const [mobileOpen, setMobileOpen] = useState(false);
  useEffect(() => {
    const hash = () => {
      const next = resolveRoute(location.hash);
      setRoute(next);
      if (location.hash !== `#${next}`)
        history.replaceState(null, "", `#${next}`);
    };
    hash();
    window.addEventListener("hashchange", hash);
    return () => {
      window.removeEventListener("hashchange", hash);
    };
  }, []);
  const status = useQuery({
    queryKey: ["status"],
    queryFn: () => api<Status>("/status"),
    refetchInterval: 10000,
    retry: false,
  });
  const tools = useQuery({
    queryKey: ["tools"],
    queryFn: () => api<Tool[]>("/tools"),
    retry: false,
  });
  const navigate = (id: string) => {
    const next = resolveRoute(id);
    setRoute(next);
    location.hash = next;
    setMobileOpen(false);
  };
  const sidebar = (
    <div className="qm-sidebar-inner flex h-full min-h-0 flex-col">
      <button className="brand" onClick={() => navigate("agent")}>
        <div className="brand-symbol">
          <ShieldCheck size={22} />
        </div>
        <div>
          <strong>启明</strong>
        </div>
      </button>
      <nav
        aria-label="主导航"
        className="min-h-0 flex-1 space-y-5 overflow-y-auto"
      >
        {navigationGroups.map((group) => (
          <div key={group.label} role="group" aria-label={group.label}>
            <div className="mb-2 px-4 text-xs text-muted-foreground">
              {group.label}
            </div>
            <div className="space-y-1">
              {group.items
                .filter(
                  (item) =>
                    !["skills"].includes(item.id) ||
                    status.data?.claude_enabled,
                )
                .map((item) => (
                  <Button
                    key={item.id}
                    variant="ghost"
                    aria-current={page === item.id ? "page" : undefined}
                    onClick={() => navigate(item.id)}
                    className={cn(
                      "qm-nav-item h-10 w-full justify-start gap-3 px-4 text-sm",
                      page === item.id
                        ? "qm-nav-active font-medium"
                        : "font-normal text-muted-foreground hover:bg-white/60 hover:text-foreground",
                    )}
                  >
                    <item.icon strokeWidth={1.6} className="size-4" />
                    {item.label}
                  </Button>
                ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="sidebar-status">
        <div>
          <span className={status.isError ? "offline-dot" : "online-dot"} />
          <strong>{status.isError ? "服务连接异常" : "MCP 服务在线"}</strong>
        </div>
      </div>
    </div>
  );
  return (
    <div className="qm-app min-h-svh">
      <aside className="qm-sidebar fixed inset-y-0 left-0 z-20 hidden w-56 md:block">
        {sidebar}
      </aside>
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent
          side="left"
          className="w-64 bg-neutral-100"
          aria-describedby={undefined}
        >
          <SheetTitle className="sr-only">导航</SheetTitle>
          {sidebar}
        </SheetContent>
      </Sheet>
      <div className="md:pl-56">
        <header className="qm-header flex items-center justify-between px-6 lg:px-8">
          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <Button
              aria-label="打开导航"
              size="icon"
              variant="ghost"
              className="md:hidden"
              onClick={() => setMobileOpen(true)}
            >
              <Menu />
            </Button>
            <span>工作空间</span>
            <ChevronRight className="size-3 text-neutral-300" />
            <span className="text-neutral-600">
              {navigation.find((n) => n.id === page)?.label}
            </span>
          </div>
          <div className="header-right">
            <span>
              <Radio size={13} />
              {status.isError ? "服务离线" : "实时协作"}
            </span>
            <span className="header-divider" />
            <div className="header-avatar">启</div>
            <span>启明控制台</span>
          </div>
        </header>
        <main
          className={`qm-main mx-auto ${page === "agent" ? "mission-main" : "max-w-7xl px-6 pt-6 pb-12 lg:px-8 lg:pt-9"}`}
        >
          <Suspense fallback={<Skeleton className="h-96 w-full" />}>
            {page === "skills" ? (
              <SkillsPage />
            ) : page === "agent" ? (
              <MissionControl
                key={page}
                id={section === "review" ? undefined : section}
                onNavigate={navigate}
                status={status.data}
              />
            ) : page === "system" ? (
              <SystemPage
                status={status.data}
                error={status.isError}
                loading={status.isPending}
                refreshing={status.isFetching}
                onRefresh={() => status.refetch()}
              />
            ) : page === "transfers" ? (
              <TransfersPage />
            ) : tools.isPending ? (
              <div className="space-y-6">
                <Skeleton className="h-10 w-36" />
                <Skeleton className="h-32 w-full" />
                <Skeleton className="h-96 w-full" />
              </div>
            ) : tools.isError ? (
              <div className="space-y-5 rounded-xl bg-white p-8 shadow-xs">
                <p role="alert" className="text-sm">
                  {tools.error.message}
                </p>
                <Button onClick={() => tools.refetch()}>重新连接</Button>
              </div>
            ) : page === "overview" ? (
              <OverviewPage status={status.data} />
            ) : page === "evolution" ? (
              <EvolutionPage tools={tools.data || []} />
            ) : page === "experiences" ? (
              <ExperiencesPage />
            ) : page === "cves" ? (
              <CvesPage />
            ) : page === "tools" ? (
              <ToolsPage tools={tools.data || []} status={status.data} />
            ) : page === "toolsets" ? (
              <ToolsetsPage tools={tools.data || []} />
            ) : page === "knowledge" ? (
              <KnowledgePage />
            ) : page === "runs" ? (
              <RunsPage />
            ) : (
              <SettingsPage
                section={section}
                status={status.data}
                tools={tools.data || []}
                onNavigate={navigate}
              />
            )}
          </Suspense>
        </main>
      </div>
    </div>
  );
}
