/** 信息流 e2e（TC-P1-23~28）。SUT=127.0.0.1:5173 → proxy → web:8000 开发库实况数据（细化 §5，
 *  不做数据隔离）：断言只写结构与「页面显示值 = 同参 API 返回值」的相对一致性，不写绝对条数——
 *  库冷或库满都应绿。 */
import { expect, test } from "@playwright/test";

/** FeedBar「显示 N 条」的 N。 */
async function shownCount(page: import("@playwright/test").Page): Promise<number> {
  const t = await page.getByText(/显示 \d+ 条/).innerText();
  return Number(t.match(/显示 (\d+) 条/)![1]);
}

/** 后端同参 total（同一 proxy、同一参数串），数据驱动断言用。 */
async function apiTotal(page: import("@playwright/test").Page, query: string): Promise<number> {
  return page.evaluate(
    (q) =>
      fetch(`/api/ui/ai/items${q}`).then((r) => r.json()).then((j) => j.data.total as number),
    query,
  );
}

/** 取当前分类名前 k 个（/counts 与分类 chips 同源渲染）——数据驱动，
 *  分类是 taxonomy.yaml 运行时配置，写死名字=36kr 事件重演（TC-P1-24 教训）。 */
async function firstCategories(
  page: import("@playwright/test").Page,
  k = 2,
): Promise<string[]> {
  return page.evaluate(
    (n) =>
      fetch("/api/ui/ai/counts").then((r) => r.json()).then(
        (j) => (j.data.categories as { name: string }[]).slice(0, n).map((c) => c.name),
      ),
    k,
  );
}

/** 等数据落定（「加载中…」占位消失）后的「显示 N 条」。 */
async function settledCount(page: import("@playwright/test").Page): Promise<number> {
  await expect(page.getByText("加载中…")).toHaveCount(0);
  return shownCount(page);
}

/** 列表首卡标题；空态时 null。先等加载占位消失（isPending 的 li 无 heading，不可当卡片），
 *  再等「空态或首卡」二者之一。 */
async function firstCardTitle(page: import("@playwright/test").Page): Promise<string | null> {
  await expect(page.getByText("加载中…")).toHaveCount(0);
  const empty = page.getByText("当前筛选条件下没有内容");
  const heading = page.getByRole("listitem").first().getByRole("heading");
  await expect(empty.or(heading)).toBeVisible();
  if (await empty.isVisible()) return null;
  return heading.innerText();
}

test("TC-P1-23 首屏默认态：三栏结构 + 默认 24h", async ({ page }) => {
  await page.goto("/s/ai/");
  await expect(page.getByRole("navigation", { name: "主导航" })).toBeVisible();
  await expect(page.getByRole("group", { name: "分类筛选" })).toBeVisible();
  await expect(page.getByText("今日捕获")).toBeVisible();
  await expect(page.getByRole("complementary")).toBeVisible();
  await expect(page.getByText(/显示 \d+ 条/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "近 24 小时", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
});

test("TC-P1-24 分类筛选：URL + 列表 + 高亮迁移", async ({ page }) => {
  await page.goto("/s/ai?h=all");
  // 等数据落定（显示数 = 同参 API total）再取基线，避免读到首屏 0
  await expect(page.getByText(`显示 ${(await apiTotal(page, "?h=all"))} 条`)).toBeVisible();
  const before = await shownCount(page);
  const [cat, other] = await firstCategories(page);   // 分类名不写死（36kr 同病）
  // chips 可访问名带计数后缀（「模型发布 122」）：起始锚定正则——exact 匹配不上、
  // 裸子串会前缀撞名（「AI」vs「AI 监管」）
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const catBtn = page.getByRole("button", { name: new RegExp(`^${esc(cat)}(\\s|$)`) });
  const otherBtn = page.getByRole("button", { name: new RegExp(`^${esc(other)}(\\s|$)`) });
  await catBtn.click();
  expect(decodeURIComponent(page.url())).toContain(`category=${cat}`);
  await expect(catBtn).toHaveAttribute("aria-pressed", "true");
  await expect(otherBtn).toHaveAttribute("aria-pressed", "false");
  await expect(
    page.getByText(`显示 ${(await apiTotal(page, `?h=all&category=${encodeURIComponent(cat)}`))} 条`),
  ).toBeVisible();
  expect(await shownCount(page)).toBeLessThanOrEqual(before);
});

test("TC-P1-25 信源与时间窗：URL h= 同步", async ({ page }) => {
  await page.goto("/s/ai?h=all");
  // 信源名不写死（36kr 已停用后超时实证）——取当前列表首个，与 apiTotal 同款数据驱动
  const srcName: string = await page.evaluate(
    () => fetch("/api/ui/ai/sources").then((r) => r.json()).then((j) => j.data[0].name as string),
  );
  await page.getByRole("button", { name: "按信源筛选" }).click();
  await page.getByRole("option", { name: srcName, exact: true }).click();
  await expect(page).toHaveURL(/source=\d+/);
  const srcId = new URL(page.url()).searchParams.get("source");
  await expect(
    page.getByText(`显示 ${(await apiTotal(page, `?h=all&source=${srcId}`))} 条`),
  ).toBeVisible();
  await page.getByRole("button", { name: "近 24 小时", exact: true }).click();
  await expect(page).not.toHaveURL(/[?&]h=/);
  await page.getByRole("button", { name: "近 3 天", exact: true }).click();
  await expect(page).toHaveURL(/[?&]h=72/);
  await page.getByRole("button", { name: "全部", exact: true }).click();
  await expect(page).toHaveURL(/[?&]h=all/);
});

test("TC-P1-26 排序与 ★4：URL 同步", async ({ page }) => {
  await page.goto("/s/ai?h=all");
  await page.getByRole("button", { name: "最新", exact: true }).click();
  await expect(page).toHaveURL(/[?&]order=time/);
  await expect(
    page.getByRole("button", { name: "最新", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "热度", exact: true }).click();
  // 终审 #2 后显式设置的 order 一律出参（heat 也可写），收藏页排序依赖此行为
  await expect(page).toHaveURL(/[?&]order=heat/);
  await page.getByRole("button", { name: "仅看 ★4 以上" }).click();
  await expect(page).toHaveURL(/[?&]min_importance=4/);
  await expect(page.getByRole("button", { name: "仅看 ★4 以上" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("TC-P1-27 分页：页码推进 + URL page= 同步", async ({ page }) => {
  await page.goto("/s/ai?h=all");
  const pager = page.getByText(/第 \d+ \/ \d+ 页/);
  await expect(pager).toBeVisible();
  await expect(page.getByRole("button", { name: /下一页/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /上一页/ })).toHaveCount(0);
  await page.getByRole("button", { name: /下一页/ }).click();
  await expect(pager).toHaveText(/第 2 \/ \d+ 页/);
  await expect(page).toHaveURL(/[?&]page=2/);
  await expect(page.getByRole("button", { name: /上一页/ })).toBeVisible();
  await page.getByRole("button", { name: /上一页/ }).click();
  await expect(pager).toHaveText(/第 1 \/ \d+ 页/);
  expect(new URL(page.url()).searchParams.has("page")).toBe(false);
});

test("TC-P1-28 旧链直达：尾斜杠渲染等价", async ({ page }) => {
  await page.goto("/s/ai");                            // 先落应用源再取数（fetch 需同源）
  const [cat] = await firstCategories(page, 1);         // 分类名不写死（36kr 同病）
  const q = `?category=${encodeURIComponent(cat)}&order=time`;
  await page.goto(`/s/ai/${q}`);
  const c1 = await settledCount(page);
  const t1 = await firstCardTitle(page);
  await page.goto(`/s/ai${q}`);
  const c2 = await settledCount(page);
  const t2 = await firstCardTitle(page);
  expect(c2).toBe(c1);
  expect(t2).toBe(t1);
});
