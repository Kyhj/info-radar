/** M1-T2 布局注册表与 FeedPage 分发（TC-M1-04；B3 防呆回退 / B4 布局自治取数）。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Counts, Item, ItemsPage, Overview, SectionRef } from "../../../api/types";
import { FeedPage } from "../FeedPage";
import { LAYOUTS, resolveLayout } from "./index";

vi.mock("../../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../../api/client");

const item: Item = {
  id: 1,
  title: "开源 32B 推理模型发布",
  hook: "MIT 协议、单机 8 卡可跑",
  summary_zh: "训练全程消耗不足十分之一算力。",
  category: "模型发布",
  importance: 3,
  heat_score: 2.5,
  published_at: new Date().toISOString(),
  url: "https://example.com/a",
  source: "36kr",
  starred: false,
  read_at: null,
};
const itemsPage: ItemsPage = { total: 1, page: 1, page_size: 20, items: [item] };
const counts: Counts = {
  total: 1,
  categories: [{ name: "模型发布", n: 1 }],
  importance: [
    { star: 5, n: 0 },
    { star: 4, n: 0 },
    { star: 3, n: 1 },
    { star: 2, n: 0 },
    { star: 1, n: 0 },
  ],
};
const overview: Overview = { captured: 9, merged: 2, kept: 1, sources: 3 };

function renderFeed(path: string, sections: SectionRef[]) {
  vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
    const url = String(p);
    if (url.includes("/sections")) return Promise.resolve(sections);
    if (url.includes("/items")) return Promise.resolve(itemsPage);
    if (url.includes("/sources")) return Promise.resolve([]);
    if (url.includes("/counts")) return Promise.resolve(counts);
    if (url.includes("/overview")) return Promise.resolve(overview);
    if (url.includes("/me")) return Promise.resolve({ authenticated: false });
    return Promise.reject(new Error(`unexpected ${url}`));
  }) as typeof apiFetch);
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/s/:slug" element={<FeedPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("布局注册表（TC-M1-04）", () => {
  it("未注册值回退 DefaultLayout 并 console.warn；default/缺省/geo_action 不告警", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(resolveLayout("nonexistent_layout")).toBe(LAYOUTS.default);
    expect(warn).toHaveBeenCalledTimes(1);
    expect(resolveLayout("default")).toBe(LAYOUTS.default);
    expect(resolveLayout("geo_action")).toBe(LAYOUTS.geo_action); // M4 起已注册
    expect(resolveLayout("pro_dashboard")).toBe(LAYOUTS.pro_dashboard); // v2.5 M2-T3
    expect(resolveLayout(undefined)).toBe(LAYOUTS.default);
    expect(warn).toHaveBeenCalledTimes(1);
    warn.mockRestore();
  });
});

describe("FeedPage 分发（B3/B4）", () => {
  it("B4 default：布局自治取数，卡片流与筛选区上屏", async () => {
    renderFeed("/s/ai", [{ slug: "ai", name: "AI 情报", layout: "default" }]);
    expect(
      await screen.findByRole("heading", { name: "开源 32B 推理模型发布" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "分类筛选" })).toBeInTheDocument();
    expect(screen.getByRole("complementary")).toBeInTheDocument();
  });

  it("B3 未注册 layout（手误值）：warn + 回退默认布局不白屏", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    renderFeed("/s/policy", [{ slug: "policy", name: "出海政策", layout: "nonexistent_layout" }]);
    expect(
      await screen.findByRole("heading", { name: "开源 32B 推理模型发布" }),
    ).toBeInTheDocument();
    expect(warn).toHaveBeenCalled();
    warn.mockRestore();
  });

  it("sections 未返回 layout 字段（旧后端）：静默走 default", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    renderFeed("/s/ai", [{ slug: "ai", name: "AI 情报" } as SectionRef]);
    expect(
      await screen.findByRole("heading", { name: "开源 32B 推理模型发布" }),
    ).toBeInTheDocument();
    expect(warn).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it("搜索态 counts 不透传 region 分组键（多码组会 400；v2.3 M4 review-3）", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
      const url = String(p);
      if (url.includes("/sections"))
        return Promise.resolve([{ slug: "policy", name: "出海政策", layout: "geo_action" }]);
      if (url.includes("/search")) return Promise.resolve({ total: 0, page: 1, items: [] });
      if (url.includes("/counts")) return Promise.resolve(counts);
      if (url.includes("/me")) return Promise.resolve({ authenticated: false });
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <MemoryRouter initialEntries={["/s/policy?region=AF&q=agent"]}>
          <Routes>
            <Route path="/s/:slug" element={<FeedPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await vi.waitFor(() => {
      const countsCalls = vi
        .mocked(apiFetch)
        .mock.calls.map((c) => String(c[0]))
        .filter((u) => u.includes("/counts"));
      expect(countsCalls.length).toBeGreaterThan(0);
      for (const u of countsCalls) expect(u).not.toContain("region=");
    });
  });
});
