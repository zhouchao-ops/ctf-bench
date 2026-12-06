import { test, expect } from "@playwright/test";

const headers = {};
const id = "CVE-2099-99001";

test("CVE empty state, CRUD, filters and JSON import on desktop and mobile", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByRole("button", { name: "CVE 库", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "CVE 库", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("暂无 CVE，可添加记录或导入 JSON 文件"),
  ).toBeVisible();
  await page.screenshot({
    path: "../artifacts/cves-empty.png",
    fullPage: true,
  });
  try {
    await page.getByRole("button", { name: "添加 CVE", exact: true }).click();
    await page.getByLabel("CVE 编号", { exact: true }).fill(id);
    await page.getByLabel("标题", { exact: true }).fill("界面回归测试记录");
    await page
      .getByLabel("漏洞描述", { exact: true })
      .fill("仅存在于临时测试库中的说明");
    await page.getByLabel("影响产品", { exact: true }).fill("示例产品");
    await page.getByLabel("影响版本", { exact: true }).fill("示例版本范围");
    await page.getByLabel("CVSS 分数", { exact: true }).fill("7.5");
    await page
      .getByLabel("参考链接", { exact: true })
      .fill("https://example.com/advisory");
    await page.getByRole("button", { name: "保存", exact: true }).click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await page
      .getByRole("button", { name: /CVE-2099-99001.*界面回归测试记录/ })
      .click();
    await expect(
      page.getByRole("link", { name: "https://example.com/advisory" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "编辑", exact: true }).click();
    await expect(page.getByLabel("CVE 编号", { exact: true })).toBeDisabled();
    await page.getByLabel("标题", { exact: true }).fill("更新后的测试记录");
    await page.getByRole("button", { name: "保存", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "更新后的测试记录" }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByLabel("筛选产品").fill("不存在的产品");
    await expect(page.getByText("没有匹配的 CVE")).toBeVisible();
    await page.getByLabel("筛选产品").fill("示例产品");
    await expect(
      page.getByRole("button", { name: /CVE-2099-99001.*更新后的测试记录/ }),
    ).toBeVisible();
    await page.getByRole("button", { name: "导入", exact: true }).click();
    await page.getByLabel("记录数组").fill(
      JSON.stringify([
        {
          cve_id: "CVE-2099-99002",
          title: "导入测试记录",
          products: ["示例产品"],
          severity: "high",
        },
      ]),
    );
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "导入", exact: true })
      .click();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page.getByText("共 2 条")).toBeVisible();
    await page.screenshot({
      path: "../artifacts/cves-desktop.png",
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(
      page.getByRole("button", { name: "添加 CVE", exact: true }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBeTruthy();
    await page.screenshot({
      path: "../artifacts/cves-mobile.png",
      fullPage: true,
    });
    await page
      .getByRole("button", { name: /CVE-2099-99001.*更新后的测试记录/ })
      .click();
    await page.getByRole("button", { name: "删除", exact: true }).click();
    await page
      .getByRole("alertdialog")
      .getByRole("button", { name: "删除", exact: true })
      .click();
    await expect(page.getByRole("alertdialog")).toBeHidden();
    await expect(page.getByText("共 1 条")).toBeVisible();
    expect(errors).toEqual([]);
  } finally {
    for (const value of [id, "CVE-2099-99002"])
      await request.delete(`/api/cves/${value}`, { headers });
  }
});
