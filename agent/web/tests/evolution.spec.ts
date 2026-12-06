import { test, expect } from "@playwright/test";
const headers = {};
test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "运行概览", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "概览", exact: true }),
  ).toBeVisible();
});

test("overview actual status, navigation and mobile layout", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await expect(page.getByRole("heading", { name: "系统资源" })).toBeVisible();
  await expect(
    page.getByRole("img", { name: "最近 24 小时调用趋势" }),
  ).toBeVisible();
  await page.screenshot({
    path: "../artifacts/overview-desktop.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(
    page.getByRole("heading", { name: "概览", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "../artifacts/overview-mobile.png",
    fullPage: true,
  });
  await page.getByLabel("打开导航").click();
  await page.getByRole("button", { name: "进化", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "进化", exact: true }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("candidate review, publish, and rollback via panel", async ({
  page,
  request,
}) => {
  await page.getByRole("button", { name: "进化", exact: true }).click();
  await page.getByLabel("候选类型").click();
  await page.getByRole("option", { name: "Skill", exact: true }).click();
  await page.getByRole("button", { name: "添加候选", exact: true }).click();
  await page.getByLabel("添加候选").fill(
    JSON.stringify({
      kind: "skill",
      target: "ui_skill",
      title: "界面候选",
      reason: "验证发布流程",
      content: {
        markdown:
          "---\nname: ui_skill\ndescription: UI test skill\n---\nTest content.",
      },
      evidence: ["ui-test"],
    }),
  );
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await page.getByRole("button", { name: "界面候选 ui_skill" }).click();
  await page.getByRole("button", { name: "评测", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "发布", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "发布", exact: true }).click();
  await page.getByLabel("审核备注").fill("已审阅内容");
  await page.getByRole("button", { name: "确认", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "发布候选", exact: true }),
  ).toBeHidden();
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "发布", exact: true }).click();
  await page.getByRole("button", { name: "回滚", exact: true }).click();
  await page.getByLabel("审核备注").fill("界面回滚验证");
  await page.getByRole("button", { name: "确认", exact: true }).click();
  await expect(page.getByText("已回滚", { exact: true })).toBeVisible();
  const response = await request.get("/api/evolution/artifacts", { headers });
  expect(
    (await response.json()).filter(
      (a: { target: string }) => a.target === "ui_skill",
    ),
  ).toEqual([]);
});

test("experience create verify edit invalidates verification and delete", async ({
  page,
}) => {
  await page.getByRole("button", { name: "经验库", exact: true }).click();
  await page.getByRole("button", { name: "添加经验", exact: true }).click();
  await page.getByLabel("标题", { exact: true }).fill("界面经验");
  await page.getByLabel("问题", { exact: true }).fill("输入编码不一致");
  await page.getByLabel("解决方法", { exact: true }).fill("统一使用 Unicode");
  await page.getByLabel("证据", { exact: true }).fill("test:unicode");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await page.getByRole("button", { name: "验证", exact: true }).click();
  await page.getByLabel("审核备注").fill("测试通过");
  await page.getByRole("button", { name: "确认", exact: true }).click();
  await expect(
    page.locator("article").getByText("已验证", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "编辑", exact: true }).click();
  await page.getByLabel("解决方法", { exact: true }).fill("修改后的解决方法");
  await page.getByRole("button", { name: "保存", exact: true }).click();
  await expect(
    page.locator("article").getByText("待验证", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "删除", exact: true }).click();
  await page
    .getByRole("alertdialog")
    .getByRole("button", { name: "删除", exact: true })
    .click();
  await expect(page.getByText("暂无经验", { exact: true })).toBeVisible();
});
