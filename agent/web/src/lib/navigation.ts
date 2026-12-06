import {
  LayoutDashboard,
  History,
  Wrench,
  Layers,
  BookOpen,
  Database,
  Settings,
  ShieldAlert,
  ArrowLeftRight,
  Activity,
  TerminalSquare,
  Puzzle,
} from "lucide-react";

export const navigationGroups = [
  {
    label: "工作台",
    items: [
      { id: "agent", label: "调度工作台", icon: LayoutDashboard },
      { id: "overview", label: "运行概览", icon: TerminalSquare },
      { id: "runs", label: "执行记录", icon: History },
    ],
  },
  {
    label: "工具与扩展",
    items: [
      { id: "tools", label: "工具", icon: Wrench },
      { id: "toolsets", label: "工具集", icon: Layers },
      { id: "skills", label: "Skills", icon: Puzzle },
    ],
  },
  {
    label: "知识",
    items: [
      { id: "experiences", label: "经验库", icon: BookOpen },
      { id: "cves", label: "漏洞库", icon: ShieldAlert },
      { id: "knowledge", label: "知识库", icon: Database },
    ],
  },
  {
    label: "系统",
    items: [
      { id: "transfers", label: "导入导出", icon: ArrowLeftRight },
      { id: "system", label: "系统状态", icon: Activity },
      { id: "settings", label: "设置", icon: Settings },
    ],
  },
];
export const navigation = navigationGroups.flatMap((group) => group.items);
export const settingsTabs = [
  { id: "model", label: "模型服务" },
  { id: "review", label: "AI 审核" },
  { id: "connection", label: "MCP 连接" },
  { id: "sources", label: "知识源" },
  { id: "evaluation", label: "评测集" },
  { id: "toolchains", label: "工具链" },
];

export function resolveRoute(hash: string) {
  const route = hash.replace(/^#/, "");
  if (route === "demo") return "agent";
  if (route === "settings/transfers") return "transfers";
  if (route === "connection") return "settings/connection";
  const [page, section] = route.split("/");
  if (page === "claude" || page === "agent")
    return section && /^[0-9a-f]{32}$/.test(section)
      ? `agent/${section}`
      : "agent";
  if (page === "settings")
    return `settings/${settingsTabs.some((tab) => tab.id === section) ? section : "model"}`;
  return navigation.some((item) => item.id === page) ? page : "agent";
}
