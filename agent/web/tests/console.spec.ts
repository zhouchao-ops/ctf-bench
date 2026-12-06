import { test, expect } from "@playwright/test";

const headers = {};

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "工具", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "工具", exact: true }),
  ).toBeVisible();
});

test("tool create, edit, run, copy, disable and delete", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  try {
    await page.getByRole("button", { name: "添加工具", exact: true }).click();
    await page.getByLabel("名称", { exact: true }).fill("界面测试工具");
    await page.getByLabel("标识", { exact: true }).fill("e2e_tool");
    await page.getByLabel("工具描述").fill("界面测试");
    await page.getByRole("tab", { name: "执行命令" }).click();
    await page.getByLabel("可执行程序").fill("uname");
    await page.getByRole("button", { name: "添加参数", exact: true }).click();
    await page.getByLabel("命令参数 1", { exact: true }).fill("-s");
    await page.getByRole("button", { name: "保存工具", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await page.getByRole("button", { name: "界面测试工具 e2e_tool" }).click();
    await page.getByLabel("名称", { exact: true }).fill("编辑完成");
    await page.getByRole("button", { name: "保存工具", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await page.getByLabel("运行 编辑完成", { exact: true }).click();
    await page.getByRole("button", { name: "运行工具", exact: true }).click();
    await expect(page.getByText("成功", { exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByLabel("管理 编辑完成", { exact: true }).click();
    await page.getByRole("menuitem", { name: "复制为新工具" }).click();
    await expect(page.getByLabel("标识", { exact: true })).toBeEnabled();
    await page.getByRole("button", { name: "保存工具", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await page.getByLabel("启用 编辑完成", { exact: true }).click();
    await expect(
      page.getByLabel("运行 编辑完成", { exact: true }),
    ).toBeDisabled();
    await page.getByLabel("管理 编辑完成", { exact: true }).click();
    await page.getByRole("menuitem", { name: "删除工具", exact: true }).click();
    await page.getByRole("button", { name: "删除", exact: true }).click();
    await expect(page.getByRole("alertdialog")).toBeHidden();
    expect(errors).toEqual([]);
  } finally {
    for (const name of ["e2e_tool", "e2e_tool_copy"])
      await request.delete(`/api/tools/${name}`, { headers });
  }
});

test("toolset and knowledge configuration are editable", async ({
  page,
  request,
}) => {
  try {
    await page.getByRole("button", { name: "工具集", exact: true }).click();
    await page.getByRole("button", { name: "新建工具集", exact: true }).click();
    await page.getByLabel("名称", { exact: true }).fill("测试集合");
    await page.getByLabel("标识", { exact: true }).fill("e2e_set");
    await page.getByRole("checkbox", { name: /系统信息/ }).check();
    await page.getByRole("button", { name: "保存工具集", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(
      page.getByRole("button", { name: "测试集合", exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "测试集合", exact: true }).click();
    await page.getByLabel("名称", { exact: true }).fill("修改后的集合");
    await page.getByRole("button", { name: "保存工具集", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await page.getByRole("button", { name: "设置", exact: true }).click();
    await page.getByRole("tab", { name: "知识源", exact: true }).click();
    await page.getByRole("button", { name: "添加知识源", exact: true }).click();
    await page.getByLabel("名称", { exact: true }).fill("项目文档");
    await page.getByLabel("标识", { exact: true }).fill("e2e_knowledge");
    await page
      .getByLabel("配置", { exact: true })
      .fill('{"collection":"documents"}');
    await page.getByRole("button", { name: "保存知识源", exact: true }).click();
    await expect(page.getByText("待接入", { exact: true })).toBeVisible();
    await page.getByLabel("编辑 项目文档").click();
    await expect(page.getByLabel("配置", { exact: true })).toContainText(
      "documents",
    );
    await expect(page.getByLabel("启用检索")).toBeDisabled();
    await page.keyboard.press("Escape");
  } finally {
    await request.delete("/api/toolsets/e2e_set", { headers });
    await request.delete("/api/knowledge/e2e_knowledge", { headers });
  }
});

test("desktop and mobile layout; search and connection", async ({ page }) => {
  await page.screenshot({
    path: "../artifacts/console-desktop.png",
    fullPage: true,
  });
  await page.getByLabel("搜索工具", { exact: true }).fill("反汇编");
  await expect(
    page.getByRole("button", { name: "反汇编 disassemble" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "WHOIS 查询 whois_lookup" }),
  ).toBeHidden();
  await page.getByLabel("搜索工具", { exact: true }).clear();
  await page.getByRole("button", { name: "设置", exact: true }).click();
  await page.getByRole("tab", { name: "MCP 连接", exact: true }).click();
  await expect(
    page.getByText("Bearer ${KALI_MCP_TOKEN}", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "检查服务" }).click();
  await expect(page.getByRole("button", { name: "服务在线" })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("打开导航").click();
  await page.getByRole("button", { name: "工具", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "工具", exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "../artifacts/console-mobile.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
