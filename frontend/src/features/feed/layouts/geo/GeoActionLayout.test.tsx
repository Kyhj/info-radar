/// <reference types="node" /> <!-- 撞色令牌锚直读 index.css 用 fs（tsconfig 未列 node 类型） -->
/** M4 geo 布局组件（TC-M4-02/04/05；mock apiFetch）。分组/色档/why 标签口径 =
 *  细化 §1.6 + 定案 #2（7 分组，效果图 F 旧「日韩/五分组」已被定案取代）。
 *  断言口径（坑 10）：跨元素文案用容器 textContent；role 只锚语义角色。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { readFileSync } from "node:fs";
import { MemoryRouter } from "react-router-dom";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Counts, Item, Overview, SourceRef, Stats } from "../../../../api/types";
import { REGION_GROUPS } from "../../../../lib/filters";
import { GEO_GROUPS } from "./shared";
import { GeoActionLayout } from "../GeoActionLayout";

vi.mock("../../../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../../../api/client");

const p2 = (n: number) => String(n).padStart(2, "0");
const day = (n: number) => {
  const t = new Date();
  t.setDate(t.getDate() + n);
  return `${t.getFullYear()}-${p2(t.getMonth() + 1)}-${p2(t.getDate())}`;
};
const md = (iso: string) => iso.slice(5, 10);

function mk(id: number, over: Partial<Item> = {}): Item {
  return {
    id,
    title: `条目${id}`,
    hook: "",
    summary_zh: "",
    category: "出海扶持与补贴",
    importance: 4,
    heat_score: 1,
    published_at: new Date().toISOString(),
    url: `https://example.com/${id}`,
    source: "测试源",
    starred: false,
    read_at: null,
    ...over,
  };
}

/* 主列表：CN×2（1 收藏 1 已读）/US/EU/VN/无 region（→其他）；US 条带未来 deadline 出状态章 */
const mainItems: Item[] = [
  mk(1, { extra: { region: "CN", level: "国家", issuer: "商务部", doc_number: "商务部令2026年第6号", effective_date: day(30) }, starred: true }),
  mk(2, { extra: { region: "CN", level: "国家", issuer: "商务部" }, category: "出口管制与制裁", read_at: new Date().toISOString() }),
  mk(3, { extra: { region: "US", level: "外国/国际", issuer: "BIS", doc_number: "90 FR 85123", deadline: `${day(4)}T23:59:59` }, category: "出口管制与制裁" }),
  mk(4, { extra: { region: "EU", level: "外国/国际", issuer: "欧盟委员会", doc_number: "C(2026) 6421", effective_date: day(45) }, category: "海外合规与准入" }),
  mk(5, { extra: { region: "VN", level: "外国/国际", issuer: "越南工贸部" }, category: "关税与贸易壁垒" }),
  mk(6, { extra: { level: "国家" } }),
];
/* OTHER 组选中时服务端返回的成员（JP∈OTHER 组码表）；未打标条目 6 不在其列 */
const jpItem = mk(7, { title: "日本新规", extra: { region: "JP", level: "外国/国际", issuer: "METI" } });
/* 倒计时：+4/+12/+20/+34 天 + 1 过期（不展示）；TC-M4-04 色档 hot/soon/calm/calm */
const ddItems: Item[] = [
  mk(21, { title: "粤港澳申报通知", extra: { region: "CN", deadline: `${day(4)}T23:59:59` } }),
  mk(22, { title: "丝路电商试点", extra: { region: "CN", deadline: `${day(12)}T23:59:59` } }),
  mk(23, { title: "开放措施申报", extra: { region: "CN", deadline: `${day(20)}T23:59:59` } }),
  mk(24, { title: "退税申报", extra: { region: "CN", deadline: `${day(34)}T23:59:59` } }),
  mk(25, { title: "已过期申报", extra: { region: "CN", deadline: `${day(-2)}T23:59:59` } }),
];
/* 必读：US 管制 + CN 管制 + US 关税 + CN 扶持（why 标签 + tile hint 分布）；TC-M4-05 */
const mustItems: Item[] = [
  mk(31, { title: "实体清单扩容", importance: 5, category: "出口管制与制裁", extra: { region: "US", issuer: "BIS", doc_number: "90 FR 85123" } }),
  mk(32, { title: "两用物项管制", importance: 5, category: "出口管制与制裁", extra: { region: "CN", issuer: "商务部" } }),
  mk(33, { title: "301 复审结果", importance: 5, category: "关税与贸易壁垒", extra: { region: "US", issuer: "USTR" } }),
  mk(34, { title: "开放若干措施", importance: 5, category: "出海扶持与补贴", extra: { region: "CN", issuer: "商务部" } }),
];
/* 即将施行：2 过期（不展示）+ 3 未来 */
const effItems: Item[] = [
  mk(41, { extra: { region: "CN", effective_date: day(-10) } }),
  mk(42, { extra: { region: "CN", effective_date: day(-5) } }),
  mk(43, { title: "开放措施", extra: { region: "CN", effective_date: day(3), doc_number: "商务部发〔2026〕38号" } }),
  mk(44, { title: "海外仓退税", extra: { region: "CN", effective_date: day(30) } }),
  mk(45, { title: "强迫劳动指引", extra: { region: "EU", effective_date: day(45) } }),
];

const stats: Stats = {
  regions: [
    { region: "US", n: 3, prev_n: 1 },
    { region: "CN", n: 5, prev_n: 5 },
    { region: "EU", n: 2, prev_n: 2 },
  ],
  nearest_deadline: { date: day(4), title: "粤港澳申报通知" },
};
const overview: Overview = { captured: 7, merged: 1, kept: 5, sources: 3 };
const sources: SourceRef[] = [
  { id: 1, name: "商务部" },
  { id: 2, name: "BIS 联邦公报" },
  { id: 3, name: "欧委会" },
];
const counts: Counts = {
  total: 6,
  categories: [
    { name: "出海扶持与补贴", n: 2 },
    { name: "出口管制与制裁", n: 2 },
    { name: "海外合规与准入", n: 1 },
    { name: "关税与贸易壁垒", n: 1 },
  ],
  importance: [
    { star: 5, n: 4 }, { star: 4, n: 2 }, { star: 3, n: 0 },
    { star: 2, n: 0 }, { star: 1, n: 0 },
  ],
};

function mockApi() {
  vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
    const url = String(p);
    if (url.includes("/me")) return Promise.resolve({ authenticated: false });
    if (url.includes("/stats")) return Promise.resolve(stats);
    if (url.includes("/overview")) return Promise.resolve(overview);
    if (url.includes("/sources")) return Promise.resolve(sources);
    if (url.includes("/counts")) {
      if (url.includes("unread=1")) return Promise.resolve({ ...counts, total: 13 });
      return Promise.resolve(counts);
    }
    if (url.includes("order=deadline")) {
      return Promise.resolve({ total: ddItems.length, page: 1, page_size: 8, items: ddItems });
    }
    if (url.includes("order=effective_date")) {
      return Promise.resolve({ total: effItems.length, page: 1, page_size: 100, items: effItems });
    }
    if (url.includes("min_importance=5")) {
      return Promise.resolve({ total: mustItems.length, page: 1, page_size: 4, items: mustItems });
    }
    if (url.includes("/items")) {
      if (url.includes("region=AF"))
        return Promise.resolve({ total: 0, page: 1, page_size: 100, items: [] }); // 服务端组过滤空集
      if (url.includes("region=PAC"))
        return Promise.resolve({ total: 1, page: 1, page_size: 100, items: [jpItem] });
      return Promise.resolve({ total: mainItems.length, page: 1, page_size: 100, items: mainItems });
    }
    return Promise.reject(new Error(`unexpected ${url}`));
  }) as typeof apiFetch);
}

function renderGeo() {
  mockApi();
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <GeoActionLayout slug="policy" filters={{}} onChange={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** 等首个数据落定（面板出现）再断言，避免读到 pending 态 */
async function renderGeoReady() {
  renderGeo();
  await screen.findByRole("heading", { name: "中国" });
}

describe("TC-M4-02 布局骨架（B14）", () => {
  it("简报头：日期 + 综述（今日新收/升温/最近截止）+ 扫描信息", async () => {
    await renderGeoReady();
    const lede = screen.getByRole("heading", { name: /地缘雷达/ }).closest("header")!;
    expect(lede.textContent).toContain("今日新收 7 条");
    expect(lede.textContent).toContain("美国 +2"); // 升温 top2（US delta+2；CN delta 0 不入）
    expect(lede.textContent).toContain(`最近申报截止 ${md(day(4))}`);
    expect(lede.textContent).toContain("覆盖 3 个信源");
  });

  it("行动 tiles ×4：数字与提示（截止/施行/必读分布/未读）", async () => {
    await renderGeoReady();
    const tiles = screen.getByRole("list", { name: "今日行动概览" });
    expect(within(tiles).getByText("临近申报截止")).toBeInTheDocument();
    expect(within(tiles).getByText("即将施行")).toBeInTheDocument();
    expect(within(tiles).getByText(/今日必读/)).toBeInTheDocument();
    expect(within(tiles).getByText("未读动态")).toBeInTheDocument();
    expect(within(tiles).getAllByText("4")).toHaveLength(2); // 截止未来 4 条 + 必读 4 条
    expect(within(tiles).getAllByText("3")).toHaveLength(1); // 施行未来 3 条
    expect(within(tiles).getAllByText("13")).toHaveLength(1); // 未读 counts
    expect(within(tiles).getByText(new RegExp(`最近 ${md(day(4))}（剩 4 天）`))).toBeInTheDocument();
    expect(within(tiles).getByText("美国 2 / 国内 2")).toBeInTheDocument();
    expect(within(tiles).getByText("今日新收 7 条")).toBeInTheDocument();
  });

  it("升温条：仅 delta>0 辖区（美国 +2；中国 delta 0 不出现）", async () => {
    await renderGeoReady();
    const strip = screen.getByText("本周升温").closest("p")!;
    expect(strip.textContent).toContain("美国 +2");
    expect(strip.textContent).not.toContain("中国 +");
  });

  it("辖区条 12 chips（2026-11-13 owner 11 组 + 全部）带近 7 天计数", async () => {
    await renderGeoReady();
    const bar = screen.getByRole("navigation", { name: "辖区筛选" });
    const labels = within(bar)
      .getAllByRole("button")
      .map((b) => b.textContent);
    expect(labels).toEqual([
      "全部10", "中国5", "美国3", "欧洲2", "日韩·澳0", "东南亚0", "南亚·印度0",
      "中东·海湾0", "俄罗斯·中亚0", "拉美0", "非洲0", "全球·多边0",
    ]);
    expect(within(bar).getByRole("button", { name: "全部10" })).toHaveAttribute("aria-pressed", "true");
  });

  it("组表前端双镜像锚：filters.REGION_GROUPS 与 geo/shared GEO_GROUPS 键集与顺序一致（2026-11-13，review 提出）", () => {
    expect(REGION_GROUPS).toEqual(GEO_GROUPS.map((g) => g.key));
  });

  it("撞色令牌镜像锚：每个组键在 index.css 明暗双主题均有 --geo-<key> 定义（2026-11-16：11-13 新组漏配致 PAC/LAM/GLB 同灰）", async () => {
    /* vitest 本配置下 css ?raw 恒空串，走 fs 直读（测试固定自 frontend 根跑，cwd=frontend） */
    const css = readFileSync("src/index.css", "utf8");
    expect(css.length, "index.css 读到空串——cwd 是否还是 frontend/？").toBeGreaterThan(0);
    const cut = css.indexOf(':root[data-theme="dark"] {'); // 带花括号锚 93 行令牌块（49 行 @custom-variant 亦含选择器串）
    const light = css.slice(0, cut);
    const dark = css.slice(cut);
    for (const g of GEO_GROUPS) {
      const tok = `--geo-${g.key.toLowerCase()}:`;
      expect(light, `亮主题缺 ${tok}`).toContain(tok);
      expect(dark, `暗主题缺 ${tok}`).toContain(tok);
    }
    expect(light).toContain("--geo-code-ink:");
    expect(dark).toContain("--geo-code-ink:");
  });

  it("分类 chips：pcat 令牌取色（坑 13）+ 计数徽标", async () => {
    await renderGeoReady();
    const chips = screen.getByRole("group", { name: "分类筛选" });
    const dot = within(chips).getByText("出海扶持与补贴").querySelector("i");
    expect(dot?.getAttribute("style")).toContain("--color-pcat-");
    expect(within(chips).getAllByText("2")).toHaveLength(2);
  });

  it("分组面板：7 组映射、空组不渲染、中国通栏、已读淡化、状态章", async () => {
    await renderGeoReady();
    // 空组（非洲/中东）不渲染；有值组齐备（无 region 的条目 6 兜底进末组「全球·多边」）
    expect(screen.getByRole("heading", { name: "中国" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "美国" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "欧洲" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "东南亚" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "全球·多边" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "非洲" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "中东" })).toBeNull();
    // 中国 2 条 + 通栏（CN 在瀑布流容器之外满宽）
    const cnPanel = screen.getByRole("heading", { name: "中国" }).closest("section")!;
    expect(cnPanel.textContent).toContain("2 条动态");
    expect(cnPanel.parentElement?.className).not.toContain("columns-2");
    // 非 CN 组 CSS 多列瀑布流：面板不跨列拆断、容器双列（列高自均衡，短组后新组自动顶入）
    const usWrap = screen.getByRole("heading", { name: "美国" }).closest("section")!.parentElement!;
    expect(usWrap.className).toContain("break-inside-avoid");
    expect(usWrap.parentElement?.className).toContain("columns-2");
    // 2026-11-13 面板默认收起：展开中国/美国再验行内细节
    await userEvent.click(screen.getByRole("button", { name: "展开中国" }));
    await userEvent.click(screen.getByRole("button", { name: "展开美国" }));
    // 条目 2 已读淡化（data-read，ItemCard 同口径）
    expect(screen.getByText("条目2").closest("article")).toHaveAttribute("data-read", "true");
    // 状态章：US 条未来 deadline → 截止章；条目 1 未来 effective → 施行章
    expect(screen.getByText(`截止 ${md(day(4))}`)).toHaveAttribute("data-st", "deadline");
    expect(screen.getByText(`${md(day(30))} 施行`)).toHaveAttribute("data-st", "effective");
  });
});

describe("TC-M4-04 倒计时取数与色档（B9）", () => {
  it("请求 order=deadline&h=all&page_size=8；未来前 4 条、过期不展示；色档 hot/soon/calm", async () => {
    await renderGeoReady();
    const block = screen.getByRole("heading", { name: /申报倒计时/ }).closest("section")!;
    expect(block.textContent).toContain("4 项");
    const calls = vi.mocked(apiFetch).mock.calls.map((c) => String(c[0]));
    const ddUrl = calls.find((u) => u.includes("order=deadline"))!;
    expect(ddUrl).toContain("h=all");
    expect(ddUrl).toContain("page_size=8");
    const cd = within(block).getAllByText(/天剩余/);
    expect(cd).toHaveLength(4); // 过期项被滤掉
    expect(cd[0].textContent).toBe("4天剩余");
    expect(cd[0].getAttribute("data-tone")).toBe("hot");
    expect(cd[1].getAttribute("data-tone")).toBe("soon");
    expect(cd[2].getAttribute("data-tone")).toBe("calm");
    expect(cd[3].getAttribute("data-tone")).toBe("calm");
    expect(within(block).queryByText("已过期申报")).toBeNull();
  });
});

describe("TC-M4-03/06 region 筛选接线（B15）", () => {
  function urls() {
    return vi.mocked(apiFetch).mock.calls.map((c) => String(c[0]));
  }

  it("chip 点击走 onChange 管道：选组传键、选中态再点传 undefined 取消（URL 参数由此增删）", async () => {
    const onChange = vi.fn();
    mockApi();
    const view = (f: { region?: "US" }) => (
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={f} onChange={onChange} />
        </MemoryRouter>
      </QueryClientProvider>
    );
    const { rerender } = render(view({}));
    await screen.findByRole("heading", { name: "中国" });
    const bar = () => screen.getByRole("navigation", { name: "辖区筛选" });
    await userEvent.click(within(bar()).getByRole("button", { name: "美国3" }));
    expect(onChange).toHaveBeenCalledWith({ region: "US" });
    // 模拟 URL 已更新（active=US）：选中态再点 = 取消
    rerender(view({ region: "US" }));
    await userEvent.click(within(bar()).getByRole("button", { name: "美国3" }));
    expect(onChange).toHaveBeenLastCalledWith({ region: undefined });
    // 全部 chip 恒传 undefined
    await userEvent.click(within(bar()).getByRole("button", { name: "全部10" }));
    expect(onChange).toHaveBeenLastCalledWith({ region: undefined });
  });

  it("region=US（单码组）：items/counts 请求带 region=US（服务端过滤联动，TC-M4-06）", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{ region: "US" }} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByRole("heading", { name: "美国" });
    // 选组模式该组默认展开（2026-11-13 面板收起口径）
    expect(screen.getByRole("button", { name: "收起美国" })).toHaveAttribute("aria-expanded", "true");
    const mainUrl = urls().find((u) => u.includes("/items") && !u.includes("order="))!;
    expect(mainUrl).toContain("region=US");
    const countsUrls = urls().filter((u) => u.includes("/counts"));
    expect(countsUrls.every((u) => u.includes("region=US"))).toBe(true);
    expect(screen.queryByRole("heading", { name: "中国" })).toBeNull(); // 客户端仍按组过滤（US 面板 1 条）
  });

  it("辖区面板可收起/展开（2026-11-13 owner）：全部模式默认全收只显分组头计数，点组头展开出行、箭钮再收起", async () => {
    await renderGeoReady();
    await screen.findByRole("heading", { name: "中国" });
    const cnPanel = screen.getByRole("heading", { name: "中国" }).closest("section")!;
    // 默认全收：头部计数在、行链接无、箭钮 aria-expanded=false
    expect(cnPanel.textContent).toContain("2 条动态");
    expect(within(cnPanel).queryByRole("link")).toBeNull();
    expect(screen.getByRole("button", { name: "展开中国" })).toHaveAttribute("aria-expanded", "false");
    // 点组头（h2 冒泡到 header onClick）展开
    await userEvent.click(screen.getByRole("heading", { name: "中国" }));
    expect(within(cnPanel).getAllByRole("link").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "收起中国" })).toHaveAttribute("aria-expanded", "true");
    // 箭钮再收起：行卸载
    await userEvent.click(screen.getByRole("button", { name: "收起中国" }));
    expect(within(cnPanel).queryByRole("link")).toBeNull();
  });

  it("region=AF（多码组）：region=AF 直传服务端过滤；空集时空态（hotfix：不再前端拉全量客户端筛）", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{ region: "AF" }} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByText("当前筛选条件下没有内容");
    const mainUrl = urls().find((u) => u.includes("/items") && !u.includes("order="))!;
    expect(mainUrl).toContain("region=AF");
    expect(screen.queryByRole("heading", { name: "中国" })).toBeNull(); // 服务端只回 AF 成员（mock 空集）
  });

  it("region=PAC（多码组）：组键直传；未打标条目服务端排除，与 chips 口径一致（2026-11-13 起 OTHER 不再是组键）", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{ region: "PAC" }} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("heading", { name: "日韩·澳" })).toBeInTheDocument();
    const mainUrl = urls().find((u) => u.includes("/items") && !u.includes("order="))!;
    expect(mainUrl).toContain("region=PAC");
    expect(screen.getByText("日本新规")).toBeInTheDocument(); // JP∈PAC 组码表
    expect(screen.queryByText("条目6")).toBeNull(); // 未打标（extra 无 region）服务端排除——chips 计数本就不含 NULL
  });

  it("主列表缺省口径 h=168&page_size=100（geo=近 7 天，与辖区 chips region_stats 同窗；hotfix 回归锚）", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{}} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByRole("heading", { name: "中国" });
    const mainUrl = urls().find((u) => u.includes("/items") && !u.includes("order="))!;
    expect(mainUrl).toContain("h=168");
    expect(mainUrl).toContain("page_size=100");
  });

  it("全部模式补拉剩余页：total 超单页时低热度组不被热度序截断（2026-11-16 日韩·澳缺面板回归锚）", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
      const url = String(p);
      if (url.includes("/me")) return Promise.resolve({ authenticated: false });
      if (url.includes("/stats")) return Promise.resolve(stats);
      if (url.includes("/overview")) return Promise.resolve(overview);
      if (url.includes("/sources")) return Promise.resolve(sources);
      if (url.includes("/counts")) return Promise.resolve(counts);
      if (url.includes("order=deadline")) return Promise.resolve({ total: 0, page: 1, page_size: 8, items: [] });
      if (url.includes("order=effective_date")) return Promise.resolve({ total: 0, page: 1, page_size: 100, items: [] });
      if (url.includes("min_importance=5")) return Promise.resolve({ total: mustItems.length, page: 1, page_size: 4, items: mustItems });
      if (url.includes("/items")) {
        // 第 1 页只有中国 2 条，日韩·澳的 1 条在第 2 页（prod 实况：PAC 条目热度序 >100）
        if (url.includes("page=2")) return Promise.resolve({ total: 3, page: 2, page_size: 2, items: [jpItem] });
        return Promise.resolve({ total: 3, page: 1, page_size: 2, items: mainItems.slice(0, 2) });
      }
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{}} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("heading", { name: "日韩·澳" })).toBeInTheDocument();
    const mainUrls = vi.mocked(apiFetch).mock.calls
      .map((c) => String(c[0]))
      .filter((u) => u.includes("/items") && !u.includes("order="));
    expect(mainUrls.some((u) => u.includes("page=2"))).toBe(true);
  });

  it("筛选浮层时间窗 seg 四档：缺省近 7 天选中（geo 缺省口径）", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{}} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByRole("heading", { name: "中国" });
    await userEvent.click(screen.getByRole("button", { name: "筛选" }));
    const seg = screen.getByRole("group", { name: "时间窗" });
    const labels = within(seg).getAllByRole("button").map((b) => b.textContent);
    expect(labels).toEqual(["近 24 小时", "近 3 天", "近 7 天", "全部"]);
    expect(within(seg).getByRole("button", { name: "近 7 天" })).toHaveAttribute("aria-pressed", "true");
  });

  it("page 参数不透传主列表（geo 无 Pager，页码恒 1；review-5）", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{ page: 5 } as never} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByRole("heading", { name: "中国" });
    const mainUrl = urls().find((u) => u.includes("/items") && !u.includes("order="))!;
    expect(mainUrl).not.toContain("page=");
  });

  it("必读行点击走已读转化：先 read PATCH 后 window.open（review-4）", async () => {
    const open = vi.spyOn(window, "open").mockImplementation(() => {
      order.push("open");
      return null;
    });
    const order: string[] = [];
    vi.mocked(apiFetch).mockImplementation(((p: unknown, init?: RequestInit) => {
      const url = String(p);
      if (url.includes("/me")) { order.push("me"); return Promise.resolve({ authenticated: true }); }
      if (init?.method === "PATCH") { order.push("patch"); return Promise.resolve({ read_at: new Date().toISOString() }); }
      if (url.includes("/stats")) return Promise.resolve(stats);
      if (url.includes("/overview")) return Promise.resolve(overview);
      if (url.includes("/sources")) return Promise.resolve(sources);
      if (url.includes("/counts")) return Promise.resolve(counts);
      if (url.includes("order=deadline")) return Promise.resolve({ total: 0, page: 1, page_size: 8, items: [] });
      if (url.includes("order=effective_date")) return Promise.resolve({ total: 0, page: 1, page_size: 100, items: [] });
      if (url.includes("min_importance=5")) return Promise.resolve({ total: mustItems.length, page: 1, page_size: 4, items: mustItems });
      if (url.includes("/items")) return Promise.resolve({ total: mainItems.length, page: 1, page_size: 20, items: mainItems });
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <GeoActionLayout slug="policy" filters={{}} onChange={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    // 面板默认收起（2026-11-13）：先展开美国组再取行
    await screen.findByRole("heading", { name: "美国" });
    await userEvent.click(screen.getByRole("button", { name: "展开美国" }));
    const row = await screen.findByRole("link", { name: /实体清单扩容/ });
    await screen.findByRole("heading", { name: "中国" });
    await userEvent.click(row);
    await vi.waitFor(() => expect(order).toContain("open"));
    expect(order.indexOf("patch")).toBeLessThan(order.indexOf("open"));
    open.mockRestore();
  });
});

describe("TC-M4-05 why 标签映射（B14）", () => {
  it("必读行 why = 辖区中文 + 类别简称查表（美国 管制/国内 扶持…）", async () => {
    await renderGeoReady();
    expect(screen.getByRole("heading", { name: /今日必读/ })).toBeInTheDocument();
    const rail = screen.getByRole("heading", { name: /今日必读/ }).closest("aside")!;
    expect(within(rail).getByText("美国 管制")).toBeInTheDocument();
    expect(within(rail).getByText("国内 管制")).toBeInTheDocument();
    expect(within(rail).getByText("美国 关税")).toBeInTheDocument();
    expect(within(rail).getByText("国内 扶持")).toBeInTheDocument();
    // 2026-11-16 owner：必读 chip 对齐辖区组撞色（US 蓝/CN 红，以此类推）
    expect(within(rail).getByText("美国 管制").getAttribute("style")).toContain("var(--geo-us");
    expect(within(rail).getByText("国内 扶持").getAttribute("style")).toContain("var(--geo-cn");
    // 即将施行：未来前 3，过期 2 条不出现
    expect(screen.getByRole("heading", { name: /即将施行/ })).toBeInTheDocument();
    expect(within(rail).getByText(`${md(day(3))} 生效`)).toBeInTheDocument();
    expect(within(rail).getAllByText(/生效/)).toHaveLength(3);
    expect(within(rail).queryByText("条目41")).toBeNull();
    // Watch 计数来自 stats
    expect(screen.getByRole("heading", { name: /关注辖区/ })).toBeInTheDocument();
    expect(within(rail).getByText("US 美国")).toBeInTheDocument();
  });
});
