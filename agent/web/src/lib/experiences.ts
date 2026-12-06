export type Experience = {
  id?: string;
  title: string;
  problem: string;
  solution: string;
  scope: string;
  evidence: string[];
  tags: string[];
  tool: string | null;
  revision: string | null;
  expires_at: string | null;
  updated_at?: string;
  verified_at?: string;
  status?: string;
  merged_into?: string;
  review?: { state: string; note?: string; scores?: Record<string, number> };
};

export const experienceLabels: Record<string, string> = {
  pending: "待审核",
  verified: "已生效",
  invalid: "未生效",
  merged: "已合并",
};

export const experienceSorts: Record<string, string> = {
  topic: "按主题",
  updated: "最近更新",
  title: "标题排序",
  quality: "质量优先",
  relevance: "内容相关",
};

const collator = new Intl.Collator("zh-CN", {
  numeric: true,
  sensitivity: "base",
});
export const compareText = (a: string, b: string) => collator.compare(a, b);
// Presentation categories only: source tags and stored experiences stay editable.
const topics: [string, RegExp][] = [
  [
    "逆向与调试",
    /reverse.engineer|cross.architecture|(?:^|\s)elf(?:\s|$)|elf.loading|x86|unicorn|qemu|gdb|radare|capstone|bytecode|逆向|跨架构|反汇编|模拟执行/i,
  ],
  [
    "验证与协作",
    /multi.agent|evidence.grad|positive.control|independent.review|测试有效性|验证方法|阳性判据|多代理|协作/i,
  ],
  [
    "网络与服务",
    /hydra|brute.force|wordlist|fuzzing|web.exploit|port.scan|network|ssh|http|fastcgi|数据库|协议|端口|网络/i,
  ],
  [
    "工具与环境",
    /container|timeout|stdout|long.running|python.run|tool.selection|容器|工具|超时|环境|输出|路径/i,
  ],
];
export function topicOf(item: Experience) {
  const tags = item.tags.join(" ");
  return (
    topics.find(([, pattern]) => pattern.test(tags))?.[0] ||
    topics.find(([, pattern]) =>
      pattern.test(`${item.title} ${item.problem}`),
    )?.[0] ||
    "其他经验"
  );
}
const updated = (item: Experience) =>
  Date.parse(item.updated_at || item.verified_at || "") || 0;
export const qualityOf = (item: Experience) => {
  const scores = [
    "generality",
    "correctness",
    "usefulness",
    "actionability",
  ].map((key) => item.review?.scores?.[key]);
  return scores.every(
    (score) => typeof score === "number" && Number.isFinite(score),
  )
    ? (scores as number[]).reduce((sum, score) => sum + score, 0) /
        scores.length
    : -1;
};

export function selectExperiences(
  items: Experience[],
  filters: { search: string; status: string; tag: string; sort: string },
) {
  const terms = filters.search
    .trim()
    .toLocaleLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  const relevance = (item: Experience) =>
    terms.reduce(
      (sum, term) =>
        sum +
        (
          [
            [item.title, 8],
            [item.tags.join(" "), 6],
            [item.problem, 3],
            [item.solution, 1],
          ] as const
        ).reduce(
          (score, [value, weight]) =>
            score + (value.toLocaleLowerCase().includes(term) ? weight : 0),
          0,
        ),
      0,
    );
  return items
    .filter((item) => {
      const content = [
        item.title,
        item.problem,
        item.solution,
        ...item.tags,
        item.tool || "",
        item.scope,
      ]
        .join(" ")
        .toLocaleLowerCase();
      return (
        (filters.status === "all" || item.status === filters.status) &&
        (!filters.tag || item.tags.includes(filters.tag)) &&
        terms.every((term) => content.includes(term))
      );
    })
    .sort((a, b) => {
      let order = 0;
      if (filters.sort === "topic") {
        const left = topicOf(a),
          right = topicOf(b);
        order =
          Number(left === "其他经验") - Number(right === "其他经验") ||
          compareText(left, right);
      }
      if (filters.sort === "updated") order = updated(b) - updated(a);
      if (filters.sort === "quality")
        order = qualityOf(b) - qualityOf(a) || updated(b) - updated(a);
      if (filters.sort === "relevance")
        order = relevance(b) - relevance(a) || updated(b) - updated(a);
      return (
        order ||
        compareText(a.title, b.title) ||
        compareText(a.id || "", b.id || "")
      );
    });
}
