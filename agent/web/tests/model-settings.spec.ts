import { test, expect } from "@playwright/test";

test("configure provider, import exports and select a model without exposing saved keys", async ({
  page,
}) => {
  await page.goto("/#settings");
  await expect(page).toHaveURL(/#settings\/model$/);
  await page.getByLabel("接口模式", { exact: true }).selectOption("openai");
  await page
    .getByLabel("API 地址", { exact: true })
    .fill("https://provider.invalid/v1");
  await page.getByLabel("模型 API Key").fill("ui-only-secret");
  await page.route("**/api/model-service/models", (route) =>
    route.fulfill({
      json: { models: ["model-a", "model-b"] },
    }),
  );
  await page.route("**/api/model-service/test", (route) =>
    route.fulfill({
      json: { ok: true, latency_ms: 15 },
    }),
  );
  await page.getByRole("button", { name: "获取模型", exact: true }).click();
  await expect(page.locator("datalist option")).toHaveCount(2);
  await page.getByLabel("模型名称", { exact: true }).fill("model-b");
  await page.getByRole("button", { name: "检查连接", exact: true }).click();
  await expect(page.getByText("连接成功 · 15 ms")).toBeVisible();
  await page.getByRole("button", { name: "保存配置" }).click();
  await expect(page.getByText("已保存，下次任务生效")).toBeVisible();
  await expect(page.getByLabel("模型 API Key")).toHaveValue("");
  await page.reload();
  await expect(page.getByLabel("模型名称", { exact: true })).toHaveValue(
    "model-b",
  );
  await expect(page.getByLabel("模型 API Key")).toHaveValue("");
  const response = await page.request.get("/api/model-service/config");
  expect(await response.text()).not.toContain("ui-only-secret");
  await page.getByText("从命令配置导入", { exact: true }).click();
  await page
    .getByLabel("环境变量配置")
    .fill(
      'export ANTHROPIC_BASE_URL="https://provider.invalid/anthropic"\n' +
        'export ANTHROPIC_AUTH_TOKEN="imported-ui-secret"\n' +
        'export ANTHROPIC_MODEL="imported-model"',
    );
  await page.getByRole("button", { name: "填入配置", exact: true }).click();
  await expect(page.getByLabel("接口模式", { exact: true })).toHaveValue(
    "anthropic",
  );
  await expect(page.getByLabel("模型名称", { exact: true })).toHaveValue(
    "imported-model",
  );
  await expect(page.getByLabel("环境变量配置")).toHaveValue("");
  await page
    .getByLabel("模型名称", { exact: true })
    .fill("selected-after-import");
  await page.getByRole("button", { name: "保存配置" }).click();
  await expect(page.getByLabel("模型 API Key")).toHaveValue("");
  await page.reload();
  await expect(page.getByLabel("模型名称", { exact: true })).toHaveValue(
    "selected-after-import",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
});
