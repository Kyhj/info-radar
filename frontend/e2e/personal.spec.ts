/** P2 视图 e2e（TC-P2-23~26）：登录态走 admin 表单（.env E2E_USERNAME/PASSWORD），
 *  断点/页脚/Ctrl-K 匿名可测。SUT 实况库口径同 feed.spec.ts（细化 §5）。 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

// 根 .env 手读（不引 dotenv 依赖）：E2E_USERNAME/E2E_PASSWORD
for (const line of readFileSync(join(process.cwd(), "../.env"), "utf8").split("\n")) {
  const m = line.match(/^(E2E_[A-Z_]+)=(.*)$/);
  if (m && !process.env[m[1]]) process.env[m[1]] = m[2].trim();
}

/** 经 :5173 代理走 admin 表单登录（同源会话），?next 弹回 SPA。 */
async function loginViaAdmin(page: import("@playwright/test").Page) {
  await page.goto("/admin/login/?next=/s/ai");
  await page.fill("#id_username", process.env.E2E_USERNAME!);
  await page.fill("#id_password", process.env.E2E_PASSWORD!);
  await page.click('input[type="submit"]');
  await expect(page).toHaveURL(/\/s\/ai/);
}

test.describe("TC-P2-23/24 登录态（写流）", () => {
  test("TC-P2-23 星标持久：星标 → reload → 仍亮", async ({ page }) => {
    await loginViaAdmin(page);
    const meLoaded = page.waitForResponse((r) => r.url().includes("/api/ui/me"));
    await page.goto("/s/ai?h=all");
    await meLoaded; // 未等 me 返回就点星会走未登录分支（只弹 tip 不发 PATCH）
    // 锚定第一个未收藏卡（星标后按钮改名「已收藏」，name 定位会漂——先取标题再按卡锚）
    const star = page.getByRole("button", { name: "收藏", exact: true }).first();
    // 列表已渲染（收藏/已收藏任一可见）——历次运行会把首页标满，先自清理拨回一枚
    await expect(
      page.getByRole("button", { name: /^(已)?收藏$/ }).first(),
    ).toBeVisible();
    if ((await star.count()) === 0) {
      await page.getByRole("button", { name: "已收藏", exact: true }).first().click();
    }
    await star.waitFor();
    const title = await star.locator("xpath=ancestor::li[1]").getByRole("heading").innerText();
    await star.click();
    const scoped = page.getByRole("listitem").filter({ hasText: title });
    await expect(
      scoped.getByRole("button", { name: "已收藏", exact: true }),
    ).toHaveAttribute("aria-pressed", "true");
    await page.reload();
    await expect(
      page
        .getByRole("listitem")
        .filter({ hasText: title })
        .getByRole("button", { name: "已收藏", exact: true }),
    ).toHaveAttribute("aria-pressed", "true");
    // 测后拨回（不留脏状态；否则历次运行星满首页后本用例前提消失）
    await page
      .getByRole("listitem")
      .filter({ hasText: title })
      .getByRole("button", { name: "已收藏", exact: true })
      .click();
  });

  test("TC-P2-24 已读外链：点原文 → read 请求发出 + 卡片淡化", async ({ page }) => {
    await loginViaAdmin(page);
    const meLoaded = page.waitForResponse((r) => r.url().includes("/api/ui/me"));
    await page.goto("/s/ai?h=all");
    await meLoaded;
    const card = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: /原文/ }) }).first();
    await card.getByRole("link", { name: /原文/ }).click();
    // 卡片淡化（缓存翻转）；新标签被拦截不追真网（细化 §5）
    await expect(card).toHaveAttribute("data-read", "true");
  });
});

test.describe("TC-P2-25/26 匿名（杂项对等）", () => {
  test("TC-P2-25 移动断点：1120 下右栏隐藏，860 单列；360 手机档顶栏不塌（2026-10-21 移动适配修复回归）", async ({
    page,
  }) => {
    await page.goto("/s/ai?h=all");
    await page.setViewportSize({ width: 1280, height: 900 });
    await expect(page.getByRole("complementary")).toBeVisible();
    const padWide = parseFloat(
      await page
        .locator("#root > div")
        .first()
        .evaluate((el) => getComputedStyle(el).paddingLeft),
    );
    expect(padWide).toBe(24); // 桌面 px-6
    await page.setViewportSize({ width: 1100, height: 900 });
    await expect(page.getByRole("complementary")).toBeHidden();
    await page.setViewportSize({ width: 860, height: 900 });
    await expect(page.getByRole("complementary")).toBeHidden();
    await page.screenshot({ path: "test-results/viewport-860.png", fullPage: true });
    await page.setViewportSize({ width: 1120, height: 900 });
    await expect(page.getByRole("complementary")).toBeVisible();
    // 手机档 360：容器 padding 收窄（原型 ≤860px 口径 14px）、版块 tab 不隐藏（nav 横滚兜底）、
    // 顶栏导航单行（flex 被压缩时中文逐字竖排，高度会翻倍以上）、整页无横向溢出
    await page.setViewportSize({ width: 360, height: 760 });
    await expect(page.getByRole("link", { name: "出海政策" })).toBeVisible();
    const navBox = await page
      .getByRole("link", { name: "AI 情报" })
      .boundingBox();
    expect(navBox!.height).toBeLessThan(36);
    const padNarrow = parseFloat(
      await page
        .locator("#root > div")
        .first()
        .evaluate((el) => getComputedStyle(el).paddingLeft),
    );
    expect(padNarrow).toBe(14);
    // 日期空态自绘提示（真机夸克空白坑回归锚点）
    await expect(page.getByText("按日期筛选")).toBeVisible();
    const overflow = await page.evaluate(
      () => document.scrollingElement!.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
    await page.screenshot({ path: "test-results/viewport-360.png", fullPage: true });
  });

  test("TC-P2-26 页脚 ICP 静态壳 + Ctrl-K 聚焦", async ({ page, request }) => {
    // 静态壳：SPA 的 index.html 原文含 ICP（无 JS 渲染）
    const html = await (await request.get("/s/ai/")).text();
    expect(html).toContain("粤ICP备2026157959号");
    await page.goto("/s/ai/");
    const icon = page.getByRole("button", { name: "搜索" });
    await icon.waitFor(); // React 挂载后快捷键监听才在，press 不重试
    await page.keyboard.press("Control+k");
    const box = page.getByRole("searchbox");
    await expect(box).toBeVisible();
    await expect(box).toBeFocused();
  });
});
