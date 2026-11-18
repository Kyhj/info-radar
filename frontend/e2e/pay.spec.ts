/** v2.5 M2 ProDashboard e2e（TC-M2-09/10/12）：Tab/直链到达、URL 往返、
 *  明暗切换与 390/1280 溢出。实况库口径：结构/相对断言，不锁具体业务数字。 */
import { expect, test } from "@playwright/test";

const overflow = (page: import("@playwright/test").Page) =>
  page.evaluate(() => document.scrollingElement!.scrollWidth > window.innerWidth);

const expectSameRowHeight = async (cards: import("@playwright/test").Locator[]) => {
  const boxes = await Promise.all(cards.map((card) => card.boundingBox()));
  expect(boxes.every(Boolean)).toBe(true);
  for (let i = 1; i < boxes.length; i += 1) {
    expect(Math.abs(boxes[i]!.height - boxes[0]!.height)).toBeLessThanOrEqual(1);
  }
};

test("TC-M2-09 Tab 到达 payment：layout 全链路 + d18 模块结构", async ({ page }) => {
  await page.goto("/s/ai?h=all");
  await page
    .getByRole("navigation", { name: "主导航" })
    .getByRole("link", { name: "跨境支付" })
    .click();
  await expect(page).toHaveURL(/\/s\/payment/);
  const section = await page.evaluate(async () => {
    const rows = await fetch("/api/ui/sections")
      .then((r) => r.json())
      .then((j) => j.data as { slug: string; layout: string }[]);
    return rows.find((s) => s.slug === "payment");
  });
  expect(section?.layout).toBe("pro_dashboard");
  await expect(page.getByRole("heading", { name: /跨境支付 · 情报看板/ })).toBeVisible();
  // 契约回归锚（review C1）：趋势 data=裸数组且零填充 → 恒 7 柱；信源健康行数与端点一致。
  // 此前 mock 形状漂移导致两块静默空渲染，仅查 role 可见兜不住。
  const trend = page.getByRole("region", { name: "近 7 日走势" });
  await expect(trend.getByRole("img")).toHaveCount(7);
  const healthCount = await page.evaluate(() =>
    fetch("/api/ui/payment/sources/health")
      .then((r) => r.json())
      .then((j) => (j.data as unknown[]).length),
  );
  const health = page.getByRole("region", { name: "信源健康" });
  await expect(health.locator("i")).toHaveCount(healthCount);
  await expectSameRowHeight([
    page.getByRole("region", { name: "今日必读" }),
    page.getByRole("region", { name: "分类构成" }),
  ]);
  await expectSameRowHeight([trend, health, page.getByRole("region", { name: "日期提醒" })]);
  for (const name of [
    "关键指标",
    "今日必读",
    "分类构成",
    "近 7 日走势",
    "信源健康",
    "日期提醒",
    "信息流",
    "截止日历",
    "行情排除线",
  ]) {
    await expect(
      page.getByRole("region", { name }).or(page.getByRole("list", { name })),
    ).toBeVisible();
  }
});

test("TC-M2-12 时间窗与分类 URL 往返无损", async ({ page }) => {
  await page.goto("/s/payment?h=all");
  const seg = page.getByRole("group", { name: "时间窗" });
  await expect(seg.getByRole("button", { name: "全部" })).toHaveAttribute("aria-pressed", "true");
  await seg.getByRole("button", { name: "近 3 天" }).click();
  await expect(page).toHaveURL(/h=72/);
  await page.reload();
  await expect(seg.getByRole("button", { name: "近 3 天" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await seg.getByRole("button", { name: "近 24 小时" }).click();
  await expect(page).not.toHaveURL(/h=/);

  const cat = await page.evaluate(() => {
    const d = new Date();
    const p = (n: number) => String(n).padStart(2, "0");
    const day = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    return fetch(`/api/ui/payment/counts?d=${day}`)
      .then((r) => r.json())
      .then((j) => (j.data.categories as { name: string; n: number }[]).find((c) => c.n > 0)?.name);
  });
  if (!cat) return; // 实况库冷启动允许无分类，结构已由上一用例覆盖
  const esc = cat.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const row = page
    .getByRole("region", { name: "分类构成" })
    .getByRole("button", { name: new RegExp(`^${esc}(\\s|$)`) });
  await row.click();
  await expect(page).toHaveURL(new RegExp(`category=${encodeURIComponent(cat)}`));
  await page.reload();
  await expect(row).toHaveAttribute("aria-pressed", "true");
  await row.click();
  await expect(page).not.toHaveURL(/category=/);
});

test("TC-M2-09 明暗切换 reload 保持（pro 布局下）", async ({ page }) => {
  await page.goto("/s/payment?h=all");
  const btn = page.getByRole("button", { name: "切换主题" });
  await btn.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(btn).toHaveAttribute("aria-pressed", "true");
  await btn.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("TC-M2-10 1280/860/390 无横向溢出", async ({ page }) => {
  await page.goto("/s/payment?h=all");
  await page.getByRole("region", { name: "信息流" }).waitFor();
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByRole("region", { name: "截止日历" }).waitFor();
  expect(await overflow(page)).toBe(false);
  await page.screenshot({ path: "test-results/pay-1280.png", fullPage: true });
  await page.setViewportSize({ width: 860, height: 900 });
  await expect(page.getByRole("region", { name: "截止日历" })).toBeVisible();
  expect(await overflow(page)).toBe(false);
  await page.setViewportSize({ width: 390, height: 760 });
  await expect(page.getByRole("region", { name: "截止日历" })).toBeVisible();
  expect(await overflow(page)).toBe(false);
  await page.screenshot({ path: "test-results/pay-390.png", fullPage: true });
});
