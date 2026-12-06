export const severityLabels = {
  unknown: "未评级",
  low: "低危",
  medium: "中危",
  high: "高危",
  critical: "严重",
};
export const sourceLabels = {
  reference: "参考",
  manual: "手工",
  agent: "Agent",
};
export const statusLabels = {
  discovered: "已发现",
  exploited: "已利用",
  verified: "已验证",
};
export type Severity = keyof typeof severityLabels;
export type CveSource = keyof typeof sourceLabels;
export type CveStatus = keyof typeof statusLabels;
export type CveInput = {
  cve_id: string;
  title: string;
  description: string;
  products: string[];
  affected_versions: string;
  severity: Severity;
  cvss_score: number | null;
  published_date: string | null;
  remediation: string;
  references: string[];
  tags: string[];
  source: CveSource;
  status: CveStatus;
  task_id: string;
  evidence: string;
};
export type CveRecord = CveInput & { created_at: string; updated_at: string };
export type CveSummary = Omit<
  CveRecord,
  "description" | "remediation" | "references" | "created_at"
> & { summary: string };
export type CveResults = {
  items: CveSummary[];
  total: number;
  limit: number;
  offset: number;
};
export const emptyCve: CveInput = {
  cve_id: "",
  title: "",
  description: "",
  products: [],
  affected_versions: "",
  severity: "unknown",
  cvss_score: null,
  published_date: null,
  remediation: "",
  references: [],
  tags: [],
  source: "manual",
  status: "discovered",
  task_id: "",
  evidence: "",
};
