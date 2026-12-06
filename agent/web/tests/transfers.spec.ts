import { test, expect } from "@playwright/test";

const headers = {};
const record = { cve_id: "CVE-2099-88001", title: "导入导出测试" };
const bundle = {
  format: "kali-toolbox",
  version: 1,
  module: "cves",
  records: [record],
};
const upload = (data: unknown) => ({
  name: "transfer.json",
  mimeType: "application/json",
  buffer: Buffer.from(JSON.stringify(data)),
});

test("module export and previewed import with duplicate policies", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await request.delete(`/api/cves/${record.cve_id}`, { headers });
  await page.goto("/#transfers");
  await expect(
    page.getByRole("heading", { name: "导入导出", exact: true }),
  ).toBeVisible();
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载 JSON" }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toContain("toolbox-tools-");
  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream!) chunks.push(chunk);
  const data = JSON.parse(Buffer.concat(chunks).toString());
  expect(data.module).toBe("tools");
  expect(data.records.length).toBeGreaterThan(0);
  await page.getByLabel("数据模块").click();
  await page.getByRole("option", { name: "CVE", exact: true }).click();
  try {
    await page.getByLabel("JSON 文件").setInputFiles(upload(data));
    await expect(page.getByRole("alert")).toContainText("文件不属于CVE模块");
    await expect(page.getByRole("button", { name: "确认导入" })).toBeDisabled();
    await page.getByLabel("JSON 文件").setInputFiles(upload(bundle));
    await page.getByRole("button", { name: "预览导入" }).click();
    await expect(page.getByLabel("导入预览")).toContainText("新增 1 条");
    await page.screenshot({
      path: "../artifacts/transfers-desktop.png",
      fullPage: true,
    });
    await page.getByRole("button", { name: "确认导入" }).click();
    await expect(
      page.getByText("导入完成：新增 1 条，覆盖 0 条，跳过 0 条"),
    ).toBeVisible();
    await page.getByLabel("JSON 文件").setInputFiles(upload(bundle));
    await page.getByRole("button", { name: "预览导入" }).click();
    await expect(page.getByLabel("导入预览")).toContainText("跳过 1 条");
    await expect(page.getByRole("button", { name: "确认导入" })).toBeDisabled();
    await page.getByLabel("重复记录").click();
    await page.getByRole("option", { name: "覆盖已有记录" }).click();
    await expect(page.getByLabel("导入预览")).toBeHidden();
    await page.getByRole("button", { name: "预览导入" }).click();
    await expect(page.getByLabel("导入预览")).toContainText("覆盖 1 条");
    await page.mouse.move(0, 0);
    await expect(
      page.getByText("导入完成：新增 1 条，覆盖 0 条，跳过 0 条"),
    ).toBeHidden({ timeout: 10000 });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBeTruthy();
    await page.screenshot({
      path: "../artifacts/transfers-mobile.png",
      fullPage: true,
    });
    // Concurrent changes must invalidate the preview rather than overwrite silently.
    await request.put(`/api/cves/${record.cve_id}`, {
      headers,
      data: { ...record, title: "并发修改" },
    });
    await page.getByRole("button", { name: "确认导入" }).click();
    await expect(page.getByRole("alert")).toContainText("请重新预览");
    await page.getByRole("button", { name: "预览导入" }).click();
    await page.getByRole("button", { name: "确认导入" }).click();
    await expect(
      page.getByText("导入完成：新增 0 条，覆盖 1 条，跳过 0 条"),
    ).toBeVisible();
    expect(
      (
        await (
          await request.get(`/api/cves/${record.cve_id}`, { headers })
        ).json()
      ).title,
    ).toBe(record.title);
    expect(errors).toEqual([]);
  } finally {
    await request.delete(`/api/cves/${record.cve_id}`, { headers });
  }
});
