// Run against tests/serve_console.py with QIMING_UI_TEST=1.
// Legacy PTY protocol coverage remains in tests/test_claude_pty.py.
import { test, expect } from "@playwright/test";

test("workspace opens directly without credentials or canned events", async ({
  page,
}) => {
  await page.goto("/#demo");
  await expect(page).toHaveURL(/#agent$/);
  await expect(page).toHaveTitle("启明");
  await expect(
    page.getByRole("heading", { name: "启明", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("面向复杂网络环境的自主漏洞挖掘与风险验证智能体", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "比赛中心", exact: true }),
  ).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(
    /TSecBench|比赛 Token|星\s*云\s*智\s*巡|XINGYUN|让智能有形|每一次探索/,
  );
  await page.goto("/#competition");
  await expect(page).toHaveURL(/#agent$/);
  await expect(page.getByLabel("访问令牌")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "退出工作空间" })).toHaveCount(
    0,
  );
  await expect(page.locator("body")).not.toContainText(
    /演示|预览|示例|DEMO|PREVIEW|Claude|Anthropic/i,
  );
  await expect(page.getByLabel("任务指令")).toBeEnabled();
  await expect(page.getByRole("log")).toContainText("等待任务指令");
  await expect(page.locator("body")).not.toContainText(
    /演示|预览|示例|DEMO|PREVIEW|Claude|Anthropic/i,
  );
  await page.getByRole("button", { name: "展开数字人" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "退出数字人全屏" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("branded task streams events, replays after reload and accepts follow-up", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("任务指令").fill("网页集成测试");
  await page.getByRole("button", { name: "发送任务" }).click();
  await expect(page).toHaveURL(/#agent\/[a-f0-9]{32}$/);
  await expect(page.getByText("本轮任务已完成", { exact: true })).toBeVisible({
    timeout: 20000,
  });
  await expect(
    page.getByRole("img", { name: "启明数字人：提交成功" }),
  ).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/Claude|Anthropic/i);
  const before = page.url();
  await page.reload();
  await expect(page.getByText("Flag 校验通过", { exact: true })).toBeVisible();
  await page.getByLabel("任务指令").fill("补充结果说明");
  await page.getByRole("button", { name: "发送任务" }).click();
  await expect(page).not.toHaveURL(before);
  await expect(page.getByText("本轮任务已完成", { exact: true })).toBeVisible({
    timeout: 20000,
  });
});

test("cancel is explicit and narrow screens do not overflow", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("任务指令").fill("wait");
  await page.getByRole("button", { name: "发送任务" }).click();
  await page.getByRole("button", { name: "停止", exact: true }).click();
  await page.getByRole("button", { name: "确认停止" }).click();
  await expect(page.getByText("已取消", { exact: true }).first()).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: "开启悬浮伙伴" }).click();
  await expect(
    page.getByRole("button", { name: "关闭悬浮伙伴" }),
  ).toBeVisible();
});
