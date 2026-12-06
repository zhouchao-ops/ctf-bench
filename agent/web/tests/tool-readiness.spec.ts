import { expect, test } from "@playwright/test";

test("missing tools explain the dependency and cannot be run", async ({
  page,
  request,
}) => {
  const name = "e2e_missing_binary";
  try {
    const created = await request.post("/api/tools", {
      data: {
        name,
        title: "依赖检查",
        description: "检查不可用程序",
        command: "qiming_missing_binary",
      },
    });
    expect(created.status()).toBe(201);
    await page.goto("/#tools");
    await page.getByLabel("搜索工具").fill(name);
    await expect(page.getByText("缺少依赖", { exact: true })).toHaveAttribute(
      "title",
      "缺少程序：qiming_missing_binary",
    );
    await expect(
      page.getByLabel("运行 依赖检查", { exact: true }),
    ).toBeDisabled();
    await page.getByRole("button", { name: `依赖检查 ${name}` }).click();
    await page.getByLabel("名称", { exact: true }).fill("依赖检查已编辑");
    await page.getByRole("button", { name: "保存工具", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(
      page.getByLabel("运行 依赖检查已编辑", { exact: true }),
    ).toBeDisabled();
  } finally {
    await request.delete(`/api/tools/${name}`);
  }
});
