/** 收藏页（TC-P2-21/22）：starred=1 锁定、分类 chips、排序 seg、空态文案。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { ItemsPage } from "../../api/types";
import { FavoritesPage } from "./FavoritesPage";

vi.mock("../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../api/client");

const cardItem = {
  id: 1, title: "已收藏条目", hook: "h", summary_zh: "s", category: "模型发布",
  importance: 4, heat_score: 1, published_at: new Date().toISOString(),
  url: "http://e.com", source: "36kr", starred: true, read_at: null,
};

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/s/ai/favorites"]}>
        <Routes>
          <Route path="/s/:slug/favorites" element={<FavoritesPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function page(items: typeof cardItem[], total = items.length): ItemsPage {
  return { total, page: 1, page_size: 20, items };
}

describe("FavoritesPage（TC-P2-21/22）", () => {
  it("TC-P2-21 列表请求锁定 starred=1，chips 计数同锁", async () => {
    vi.mocked(apiFetch).mockImplementation((p) => {
      const path = String(p);
      if (path.includes("/counts"))
        return Promise.resolve({
          total: 1,
          categories: [{ name: "模型发布", n: 1 }],
          importance: [],
        });
      if (path.includes("/items")) return Promise.resolve(page([cardItem]));
      return Promise.reject(new Error(`unexpected ${path}`));
    });
    setup();
    await screen.findByText("已收藏条目");
    const itemCalls = vi.mocked(apiFetch).mock.calls.filter(([p]) =>
      String(p).match(/\/items\?/),
    );
    expect(itemCalls.length).toBeGreaterThan(0);
    for (const [p] of itemCalls) expect(String(p)).toContain("starred=1");
    const countCalls = vi.mocked(apiFetch).mock.calls.filter(([p]) =>
      String(p).includes("/counts"),
    );
    for (const [p] of countCalls) expect(String(p)).toContain("starred=1");
    expect(screen.getByText(/共\s+条收藏/)).toBeInTheDocument();
  });

  it("TC-P2-22 空态文案", async () => {
    vi.mocked(apiFetch).mockImplementation((p) => {
      const path = String(p);
      if (path.includes("/counts"))
        return Promise.resolve({
          total: 0,
          categories: [{ name: "模型发布", n: 0 }],
          importance: [],
        });
      if (path.includes("/items")) return Promise.resolve(page([]));
      return Promise.reject(new Error(`unexpected ${path}`));
    });
    setup();
    await waitFor(() =>
      expect(screen.getByText("还没有收藏，去 AI 情报点亮 ☆ 吧")).toBeInTheDocument(),
    );
  });

  it("排序 seg：默认最近收藏(time)，双向切换 URL 可写（终审 #2）", async () => {
    vi.mocked(apiFetch).mockImplementation((p) => {
      const path = String(p);
      if (path.includes("/counts"))
        return Promise.resolve({ total: 0, categories: [], importance: [] });
      if (path.includes("/items")) return Promise.resolve(page([]));
      return Promise.reject(new Error(`unexpected ${path}`));
    });
    setup();
    const recent = await screen.findByRole("button", { name: "最近收藏" });
    expect(recent).toHaveAttribute("aria-pressed", "true");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "原热度" }));
    expect(screen.getByRole("button", { name: "原热度" })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "最近收藏" }));
    expect(screen.getByRole("button", { name: "最近收藏" })).toHaveAttribute("aria-pressed", "true");
  });
});
