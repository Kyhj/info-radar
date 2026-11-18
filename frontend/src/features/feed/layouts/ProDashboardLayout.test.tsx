/** M2 ProDashboardLayout（TC-M2-03/05/12 第一批）：布局自治取数、PageHeader
 *  时间窗、KPI 导出口径与必读 top1。断言走 role/文案/请求串，不锚 glass 类名。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Counts, Item, ItemsPage, Overview, SourceHealth, Trend } from "../../../api/types";
import type { Filters } from "../../../lib/filters";
import { fetchProItems, ProDashboardLayout } from "./ProDashboardLayout";

vi.mock("../../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../../api/client");

const isoDay = (offset: number) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};
// 契约锚：/trend 与 /sources/health 的 data 均为裸数组（apps/api/api.py M1 测试同锚）。
const trend: Trend = [
  { date: isoDay(-6), captured: 200, merged: 190, kept: 10 },
  { date: isoDay(-5), captured: 220, merged: 205, kept: 15 },
  { date: isoDay(-4), captured: 180, merged: 172, kept: 8 },
  { date: isoDay(-3), captured: 210, merged: 200, kept: 10 },
  { date: isoDay(-2), captured: 190, merged: 180, kept: 10 },
  { date: isoDay(-1), captured: 232, merged: 219, kept: 13 },
  { date: isoDay(0), captured: 250, merged: 237, kept: 13 },
];
const health: SourceHealth[] = [
  { id: 1, name: "PYMNTS", status: "ok", last_run_at: null, note: "英文面主力", today_count: 32 },
  {
    id: 2,
    name: "CoinDesk",
    status: "disabled",
    last_run_at: null,
    note: "云端被墙禁用",
    today_count: 0,
  },
  {
    id: 3,
    name: "Cointelegraph",
    status: "failing",
    last_run_at: null,
    note: "稳定币面",
    today_count: 8,
  },
];
const overview: Overview = { captured: 250, merged: 237, kept: 13, sources: 3 };
const categories = [
  { name: "中国跨境支付监管", n: 5 },
  { name: "海外监管与市场准入", n: 4 },
  { name: "卡组织与银行合规", n: 2 },
  { name: "稳定币与数字资产支付", n: 1 },
  { name: "支付机构与产品", n: 1 },
  { name: "清算与基础设施", n: 0 },
];
const counts: Counts = {
  total: 13,
  categories,
  importance: [
    { star: 5, n: 1 },
    { star: 4, n: 3 },
    { star: 3, n: 5 },
    { star: 2, n: 3 },
    { star: 1, n: 1 },
  ],
};
const mustItem: Item = {
  id: 11,
  title: "美参议院就 GENIUS 法案举行听证",
  hook: "",
  summary_zh: "中文摘要：GENIUS 法案进入听证阶段。",
  category: "海外监管与市场准入",
  importance: 5,
  heat_score: 9.8,
  published_at: new Date().toISOString(),
  url: "https://example.com/must",
  source: "PYMNTS",
  starred: false,
  read_at: null,
  extra: { deadline: `${isoDay(29)}T23:59:59` },
};
const mustItems: Item[] = [
  mustItem,
  ...Array.from({ length: 4 }, (_, i) => ({
    ...mustItem,
    id: 12 + i,
    title: `必读轮播${i + 2}`,
    summary_zh: `中文摘要${i + 2}`,
  })),
];
const feedPage: ItemsPage = { total: 1, page: 1, page_size: 100, items: [mustItem] };
const dateItem = (
  id: number,
  title: string,
  offset: number,
  key: "deadline" | "effective_date",
): Item => ({
  id,
  title,
  hook: "",
  summary_zh: "",
  category: "稳定币与数字资产支付",
  importance: 5,
  heat_score: 8,
  published_at: new Date().toISOString(),
  url: `https://example.com/${id}`,
  source: "PYMNTS",
  starred: false,
  read_at: null,
  extra: { [key]: `${isoDay(offset)}T23:59:59` },
});
const deadlineItems: Item[] = [
  dateItem(21, "香港稳定币指引意见", 18, "deadline"),
  dateItem(22, "PSD3 三方谈判窗口", 29, "deadline"),
  dateItem(23, "旧窗口", -2, "deadline"),
];
const effectiveItems: Item[] = [
  dateItem(31, "央行便利化新规", 3, "effective_date"),
  dateItem(32, "新加坡牌照新规", 46, "effective_date"),
  dateItem(33, "已施行旧规", -3, "effective_date"),
];

function mockApi() {
  vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
    const url = String(p);
    if (url.includes("/me")) return Promise.resolve({ authenticated: false });
    if (url.includes("/trend")) return Promise.resolve(trend);
    if (url.includes("/sources/health")) return Promise.resolve(health);
    if (url.includes("/overview")) return Promise.resolve(overview);
    if (url.includes("/counts")) {
      if (url.includes("unread=1") && url.includes("min_importance=5"))
        return Promise.resolve({ ...counts, total: 1 });
      if (url.includes("unread=1")) return Promise.resolve({ ...counts, total: 5 });
      if (url.includes(`d=${isoDay(0)}`)) return Promise.resolve({ ...counts, categories });
      if (url.includes(`d=${isoDay(-1)}`))
        return Promise.resolve({
          ...counts,
          total: 9,
          categories: categories.map((c, i) => ({ ...c, n: i === 0 ? 3 : c.n })),
        });
      return Promise.resolve(counts);
    }
    if (url.includes("min_importance=5")) {
      return Promise.resolve({ total: 5, page: 1, page_size: 5, items: mustItems });
    }
    if (url.includes("order=deadline"))
      return Promise.resolve({ total: 3, page: 1, page_size: 4, items: deadlineItems });
    if (url.includes("order=effective_date"))
      return Promise.resolve({ total: 3, page: 1, page_size: 3, items: effectiveItems });
    if (url.includes("order=deadline"))
      return Promise.resolve({ total: 3, page: 1, page_size: 4, items: deadlineItems });
    if (url.includes("order=effective_date"))
      return Promise.resolve({ total: 3, page: 1, page_size: 3, items: effectiveItems });
    if (url.includes("/items")) return Promise.resolve(feedPage);
    return Promise.reject(new Error(`unexpected ${url}`));
  }) as typeof apiFetch);
}

function renderPro(filters: Filters = { h: "72" }, onChange = vi.fn()) {
  mockApi();
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <ProDashboardLayout slug="payment" filters={filters} onChange={onChange} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TC-M2-03/05/12 第一批：骨架与导出口径", () => {
  it("PageHeader 渲染时间窗三档，点击走 URL 参数管道", async () => {
    const onChange = vi.fn();
    renderPro({ h: "72" }, onChange);
    expect(await screen.findByRole("heading", { name: /跨境支付 · 情报看板/ })).toBeInTheDocument();
    const seg = screen.getByRole("group", { name: "时间窗" });
    expect(within(seg).getByRole("button", { name: "近 3 天" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await userEvent.click(within(seg).getByRole("button", { name: "全部" }));
    expect(onChange).toHaveBeenCalledWith({ h: "all" });
  });

  it("KpiRow：今日入库/判重收敛/同窗筛出+昨日 delta+已读进度/未读含必读", async () => {
    renderPro({ h: "72" });
    const kpis = screen.getByRole("list", { name: "关键指标" });
    await screen.findByText("250");
    expect(within(kpis).getByText("今日入库")).toBeInTheDocument();
    expect(within(kpis).getByText("250")).toBeInTheDocument();
    expect(within(kpis).getByText("信源 1/3 在线")).toBeInTheDocument();
    expect(within(kpis).getByText("判重收敛")).toBeInTheDocument();
    expect(within(kpis).getByText("237")).toBeInTheDocument();
    expect(within(kpis).getByText("筛出")).toBeInTheDocument();
    expect(within(kpis).getByText("13")).toBeInTheDocument();
    expect(within(kpis).getByText("▲ 较昨日 +4 · 已读 8/13")).toBeInTheDocument();
    expect(within(kpis).getByRole("progressbar", { name: "已读进度" })).toHaveAttribute(
      "aria-valuenow",
      "62",
    );
    expect(within(kpis).getByText("未读")).toBeInTheDocument();
    expect(within(kpis).getAllByText("5").length).toBeGreaterThan(0);
    expect(within(kpis).getByText("含必读 1 条")).toBeInTheDocument();
  });

  it("MustBento：取 ★5 热度 top5，渲染中文摘要并显示轮播圆点", async () => {
    renderPro({ h: "72" });
    const section = screen.getByRole("region", { name: "今日必读" });
    await within(section).findByRole("heading", { name: /美参议院/ });
    expect(within(section).getByRole("heading", { name: /美参议院/ })).toBeInTheDocument();
    expect(within(section).getAllByText(/海外监管与市场准入/)[0]).toBeInTheDocument();
    expect(within(section).getByText("中文摘要：GENIUS 法案进入听证阶段。")).toBeInTheDocument();
    expect(within(section).getAllByRole("button", { name: /第 \d+ 条必读/ })).toHaveLength(5);
    const urls = vi.mocked(apiFetch).mock.calls.map(([u]) => String(u));
    const mustUrl = urls.find((u) => u.includes("/items") && u.includes("min_importance=5"))!;
    expect(mustUrl).toContain("order=heat");
    expect(mustUrl).toContain("h=all");
    expect(mustUrl).toContain("page_size=5");
    expect(vi.mocked(apiFetch).mock.calls.some(([u]) => String(u).includes(`d=${isoDay(0)}`))).toBe(
      true,
    );
    expect(
      vi.mocked(apiFetch).mock.calls.some(([u]) => String(u).includes(`d=${isoDay(-1)}`)),
    ).toBe(true);
    expect(
      vi
        .mocked(apiFetch)
        .mock.calls.some(
          ([u]) =>
            String(u).includes("/counts") &&
            String(u).includes("unread=1") &&
            String(u).includes("min_importance=5"),
        ),
    ).toBe(true);
  });
});

describe("TC-M2-04/06/07/08 第二批：图表与状态块", () => {
  it("CatBars：今日占比 + 昨日 delta，点击/清除走 category URL 管道", async () => {
    const onChange = vi.fn();
    renderPro({ h: "72", category: "中国跨境支付监管" }, onChange);
    await screen.findByText("中国跨境支付监管");
    const section = screen.getByRole("region", { name: "分类构成" });
    const first = (await within(section).findAllByRole("button")).find((b) =>
      b.textContent?.startsWith("中国跨境支付监管"),
    )!;
    expect(first.textContent).toContain("▲+2");
    expect(first.getAttribute("style")).toContain("var(--color-paycat-1)");
    await userEvent.click(first);
    expect(onChange).toHaveBeenCalledWith({ category: undefined });
    await userEvent.click(within(section).getByRole("button", { name: "清分类筛选" }));
    expect(onChange).toHaveBeenCalledWith({ category: undefined });
  });

  it("CatBars 昨日无数据时 delta 显示 —，不硬造 0", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
      const url = String(p);
      if (url.includes("/me")) return Promise.resolve({ authenticated: false });
      if (url.includes("/trend")) return Promise.resolve(trend);
      if (url.includes("/sources/health")) return Promise.resolve(health);
      if (url.includes("/overview")) return Promise.resolve(overview);
      if (url.includes("/counts")) {
        if (url.includes(`d=${isoDay(0)}`)) return Promise.resolve({ ...counts, categories });
        if (url.includes(`d=${isoDay(-1)}`))
          return Promise.resolve({
            ...counts,
            total: 0,
            categories: categories.map((c) => ({ ...c, n: 0 })),
          });
        return Promise.resolve(counts);
      }
      if (url.includes("order=deadline"))
        return Promise.resolve({ total: 0, page: 1, page_size: 4, items: [] });
      if (url.includes("order=effective_date"))
        return Promise.resolve({ total: 0, page: 1, page_size: 3, items: [] });
      if (url.includes("min_importance=5"))
        return Promise.resolve({ total: 0, page: 1, page_size: 1, items: [] });
      if (url.includes("/items"))
        return Promise.resolve({ total: 0, page: 1, page_size: 100, items: [] });
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <MemoryRouter>
          <ProDashboardLayout slug="payment" filters={{ h: "72" }} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByText("中国跨境支付监管");
    const section = screen.getByRole("region", { name: "分类构成" });
    expect(within(section).getAllByText("—").length).toBeGreaterThan(0);
  });

  it("TrendBars：7 柱纯 CSS + 末柱高亮 + caption 前端派生", async () => {
    renderPro({ h: "72" });
    const section = await screen.findByRole("region", { name: "近 7 日走势" });
    const bars = await within(section).findAllByRole("img");
    expect(bars).toHaveLength(7);
    expect(bars.at(-1)).toHaveAttribute("data-today", "true");
    expect(section.textContent).toContain("入库 232 → 250 · 筛出周均 11，今 13");
  });

  it("SourceHealth：ok/disabled/failing 三态 + 今日数如实展示", async () => {
    renderPro({ h: "72" });
    const section = screen.getByRole("region", { name: "信源健康" });
    await within(section).findByText("PYMNTS");
    expect(within(section).getByText("PYMNTS")).toBeInTheDocument();
    expect(within(section).getByText("英文面主力")).toBeInTheDocument();
    expect(within(section).getByText("正常 · 32")).toBeInTheDocument();
    expect(within(section).getByText("CoinDesk")).toBeInTheDocument();
    expect(within(section).getByText("禁用 · 0")).toBeInTheDocument();
    expect(within(section).getByText("云端被墙禁用")).toBeInTheDocument();
    expect(within(section).getByText("Cointelegraph")).toBeInTheDocument();
    expect(within(section).getByText("异常 · 8")).toBeInTheDocument();
  });

  it("DateBento：deadline/effective_date 最近两条并按未来过滤", async () => {
    renderPro({ h: "72" });
    const section = screen.getByRole("region", { name: "日期提醒" });
    await within(section).findByText("香港稳定币指引意见");
    expect(within(section).getByText("香港稳定币指引意见")).toBeInTheDocument();
    expect(within(section).getByText("PSD3 三方谈判窗口")).toBeInTheDocument();
    expect(within(section).getByText("央行便利化新规")).toBeInTheDocument();
    expect(within(section).getByText("新加坡牌照新规")).toBeInTheDocument();
    expect(within(section).queryByText("旧窗口")).toBeNull();
    expect(within(section).queryByText("已施行旧规")).toBeNull();
    expect(within(section).getAllByText(/天/).length).toBeGreaterThanOrEqual(4);
  });
});

describe("TC-M2-07 无 Pager 补拉", () => {
  it("total 超单页时补拉剩余页并拼接；>1000 封顶第 10 页", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
      const url = String(p);
      const page = Number(new URL(url, "https://x").searchParams.get("page") ?? 1);
      return Promise.resolve({
        total: 1200,
        page,
        page_size: 100,
        items: [{ ...mustItem, id: page, title: `第${page}页` }],
      });
    }) as typeof apiFetch);
    const page = await fetchProItems("payment", { h: "all" });
    expect(page.items).toHaveLength(10);
    expect(page.items.at(-1)?.title).toBe("第10页");
    const pages = vi
      .mocked(apiFetch)
      .mock.calls.map(([u]) =>
        Number(new URL(String(u), "https://x").searchParams.get("page") ?? 1),
      );
    expect(pages).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    expect(pages).not.toContain(11);
  });
  it("热度并列导致分页边界重复时按 id 去重（e2e 实测 3 条重叠）", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
      const page = Number(new URL(String(p), "https://x").searchParams.get("page") ?? 1);
      const rows =
        page === 1
          ? [mustItem, { ...mustItem, id: 12 }]
          : [
              { ...mustItem, id: 12 },
              { ...mustItem, id: 13 },
            ];
      return Promise.resolve({ total: 4, page, page_size: 2, items: rows });
    }) as typeof apiFetch);
    const page = await fetchProItems("payment", { h: "all" });
    expect(page.items.map((item) => item.id)).toEqual([11, 12, 13]);
  });
});

describe("pro 卡片风格统一（TC-UI-glass）", () => {
  it("卡片用 glass 基元与其他版块统一，不再有 bg-surface 实心卡片", async () => {
    const { container } = renderPro({}, vi.fn());
    await screen.findByText("分类构成");

    // 实心卡片基元（bg-surface + rounded-xl）必须为 0：surface-strong 选中态不在检查范围。
    const solidCards = Array.from(container.querySelectorAll("*")).filter((el) => {
      const cls = el.className;
      return (
        typeof cls === "string" &&
        cls.includes("rounded-xl") &&
        /(?:^|\s)bg-surface(?:\s|$)/.test(cls)
      );
    });
    expect(solidCards).toHaveLength(0);

    // 代表性卡片带 glass（半透白 + blur + 白描边 + 内高光）。
    const must = screen.getByRole("region", { name: "今日必读" });
    const cats = screen.getByRole("region", { name: "分类构成" });
    expect(must).toHaveClass("glass");
    expect(cats).toHaveClass("glass");
  });
});
