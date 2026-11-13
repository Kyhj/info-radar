/** geo 布局 e2e（TC-M4-07）：/s/policy geo_action 上屏、region URL 可分享可还原、
 *  主题切换 reload 持久、断点 1120/860/360 无横向溢出、/s/ai 仍 default 结构锚。
 *  实况库口径（同 feed.spec）：断言只写结构与相对一致性，不锁库内具体值/条数。 */
import { expect, test } from "@playwright/test";

test("TC-M4-07 geo 布局上屏：简报头/辖区条/面板（结构锚）", async ({ page }) => {
  await page.goto("/s/policy?h=all");
  await expect(page.getByRole("heading", { name: /地缘雷达/ })).toBeVisible();
  const bar = page.getByRole("navigation", { name: "辖区筛选" });
  await expect(bar).toBeVisible();
  // 11 分组 chips + 全部（2026-11-13 owner 重定；结构锚，不锁计数）
  for (const name of ["全部", "中国", "美国", "欧洲", "日韩·澳", "东南亚", "南亚·印度",
                      "中东·海湾", "俄罗斯·中亚", "拉美", "非洲", "全球·多边"]) {
    await expect(bar.getByRole("button", { name: new RegExp(`^${name}( \\d+)?$`) })).toBeVisible();
  }
  // 面板（中国）或空态提示——实况库打标率未满时不锁具体组
  await expect(
    page.getByRole("heading", { name: "中国" }).or(page.getByText("当前筛选条件下没有内容")),
  ).toBeVisible();
});

test("TC-M4-07 region 筛选：落 URL、刷新还原、取消移除", async ({ page }) => {
  await page.goto("/s/policy?h=all");
  const bar = page.getByRole("navigation", { name: "辖区筛选" });
  await expect(bar).toBeVisible();
  await bar.getByRole("button", { name: /^中国( \d+)?$/ }).click();
  await expect(page).toHaveURL(/region=CN/);
  await page.reload();
  await expect(
    page.getByRole("navigation", { name: "辖区筛选" }).getByRole("button", { name: /^中国( \d+)?$/ }),
  ).toHaveAttribute("aria-pressed", "true");
  // 选中态再点 = 取消，参数移除
  await page
    .getByRole("navigation", { name: "辖区筛选" })
    .getByRole("button", { name: /^中国( \d+)?$/ })
    .click();
  await expect(page).not.toHaveURL(/region=/);
});

test("TC-M4-07 主题切换 reload 保持（geo 布局下）", async ({ page }) => {
  await page.goto("/s/policy?h=all");
  const btn = page.getByRole("button", { name: "切换主题" });
  await btn.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(btn).toHaveAttribute("aria-pressed", "true");
  // 拨回（不留脏 localStorage）
  await btn.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("TC-M4-07 断点 1120/860/360：无横向溢出 + 结构切换", async ({ page }) => {
  await page.goto("/s/policy?h=all");
  await page.getByRole("navigation", { name: "辖区筛选" }).waitFor();
  const overflow = () =>
    page.evaluate(() => document.scrollingElement!.scrollWidth > window.innerWidth);
  // rail：右栏三块
  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(page.getByRole("heading", { name: /今日必读/ })).toBeVisible();
  expect(await overflow()).toBe(false);
  await page.screenshot({ path: "test-results/geo-1280.png", fullPage: true });
  // desk（860~1120）：单列，右栏面板之后仍可见（细化 §1.6「移动端面板之后」）、无溢出
  await page.setViewportSize({ width: 860, height: 900 });
  await expect(page.getByRole("heading", { name: /今日必读/ })).toBeVisible();
  expect(await overflow()).toBe(false);
  await page.screenshot({ path: "test-results/geo-860.png", fullPage: true });
  // stack（360）：无溢出，右栏仍随文档流可见
  await page.setViewportSize({ width: 360, height: 760 });
  await expect(page.getByRole("heading", { name: /今日必读/ })).toBeVisible();
  expect(await overflow()).toBe(false);
  await page.screenshot({ path: "test-results/geo-360.png", fullPage: true });
});

test("TC-M4-07 /s/ai 仍 default 结构锚（B17 前置：布局切换不殃及 AI 版块）", async ({ page }) => {
  await page.goto("/s/ai?h=all");
  await expect(page.getByText(/显示 \d+ 条/)).toBeVisible(); // FeedBar 仅 default 布局有
  await expect(page.getByRole("complementary")).toBeVisible();
  await expect(page.getByRole("heading", { name: /地缘雷达/ })).toHaveCount(0);
});
