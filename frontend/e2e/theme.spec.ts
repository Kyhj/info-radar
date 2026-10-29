/** 暗色主题 e2e（TC-M2-05）：localStorage 预置 ir-theme=dark 加载两版块——
 *  FOUC 属性即暗、meta theme-color 随暗、关键元素可见、全站无 bg-white 残留类
 *  （M2-T3 收编后「无 bg-white 类」即类名契约；视觉可读性归真机 TC-M2-06）。 */
import { expect, test } from "@playwright/test";

for (const slug of ["ai", "policy"]) {
  test(`TC-M2-05 暗色加载 /s/${slug}：属性/meta/可见性/无白类残留`, async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("ir-theme", "dark"));
    await page.goto(`/s/${slug}?h=all`);
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute("content", "#0F141B");
    await expect(page.getByRole("navigation", { name: "主导航" })).toBeVisible();
    await expect(page.getByRole("group", { name: "分类筛选" })).toBeVisible();
    await expect(page.getByRole("button", { name: "切换主题" })).toHaveAttribute("aria-pressed", "true");
    // 版块布局差异（v2.3 M4-T4：policy=geo_action 无 FeedBar）：关键数据面锚各取其一
    if (slug === "ai") {
      await expect(page.getByText(/显示 \d+ 条/)).toBeVisible();
    } else {
      await expect(page.getByRole("heading", { name: /地缘雷达/ })).toBeVisible();
    }
    expect(await page.locator('[class*="bg-white"]').count()).toBe(0);
    // 日报页（digest-md 暗色版在此页面族）也无残留
    await page.goto(`/s/${slug}/digests`);
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    expect(await page.locator('[class*="bg-white"]').count()).toBe(0);
  });
}
