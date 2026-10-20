/** 搜索态组件测试（TC-P2-01~05；测试用例 §2.1）。apiFetch mock，不触网。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import type { SearchPage } from "../../api/types";
import type { Filters } from "../../lib/filters";
import { SearchResults } from "./SearchResults";

vi.mock("../../api/client", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../../api/client")>();
  return { ...mod, apiFetch: vi.fn() };
});

const { apiFetch } = await import("../../api/client");

const categories = [
  { name: "模型发布" },
  { name: "研究进展" },
  { name: "产品动态" },
  { name: "观点讨论" },
];

const page: SearchPage = {
  total: 2,
  page: 1,
  items: [
    {
      id: 1, title: "Agent 框架 2.0", hook: "h", summary_zh: "正文",
      category: "产品动态", importance: 4, heat_score: 1,
      published_at: "2026-10-19T10:05:00Z", url: "http://e.com/1",
      source: "机器之心", starred: false, read_at: null,
      highlight: { title: "Agent <em>框架</em> 2.0", summary_zh: "三个主流 <em>agent 框架</em> 宣布兼容" },
    },
    {
      id: 2, title: "带 script 的条目", hook: "h", summary_zh: "正文",
      category: "研究进展", importance: 3, heat_score: 1,
      published_at: "2026-10-18T22:40:00Z", url: "http://e.com/2",
      source: "arXiv", starred: false, read_at: null,
      highlight: { title: "手写 <em>框架</em> <script>alert(1)</script>" },
    },
  ],
};

function setup(filters: Filters) {
  const onChange = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/s/ai?q=x"]}>
        <SearchResults slug="ai" filters={filters} categories={categories} onChange={onChange} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onChange };
}

describe("SearchResults（TC-P2-01~05）", () => {
  it("TC-P2-01 数据流：q 进请求 → 结果渲染", async () => {
    vi.mocked(apiFetch).mockResolvedValue(page);
    setup({ q: "agent 框架" });
    await waitFor(() =>
      expect(vi.mocked(apiFetch)).toHaveBeenCalledWith(
        expect.stringContaining("/api/ui/ai/search?q=agent+%E6%A1%86%E6%9E%B6"),
      ),
    );
    await screen.findByText(/的搜索结果/);
    const cards = await screen.findAllByRole("listitem");
    const text = cards.map((c) => c.textContent).join("");
    expect(text).toContain("Agent 框架 2.0"); // 高亮分段拆元素，textContent 拼回
    expect(screen.getByText(/找到/)).toHaveTextContent(/2/);
  });

  it("TC-P2-02 高亮：标题/摘要 em 分段；script 全文本化", async () => {
    vi.mocked(apiFetch).mockResolvedValue(page);
    setup({ q: "框架" });
    await screen.findByText(/的搜索结果/);
    const ems = await screen.findAllByText("框架", { selector: "em" });
    expect(ems.length).toBe(2); // 标题 + 摘要
    expect(screen.queryByText(/alert\(1\)/)).not.toBeNull(); // 文本化渲染
    expect(document.querySelector("script")).toBeNull(); // 不进 DOM
  });

  it("TC-P2-03 503 横幅：code 5000 → 横幅 + 空列表不白屏", async () => {
    vi.mocked(apiFetch).mockRejectedValue(new ApiError(5000, "搜索暂不可用"));
    setup({ q: "agent" });
    await screen.findByText("搜索暂不可用，请稍后再试");
    expect(screen.queryByText(/的搜索结果/)).not.toBeInTheDocument();
  });

  it("TC-P2-04 空态：0 条 → 逐字文案", async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...page, total: 0, items: [] });
    setup({ q: "不存在" });
    await screen.findByText("没有找到与「不存在」相关的条目");
  });

  it("TC-P2-05 与筛选共存：q + category/days 参数齐全；切筛选回调不掉 q", async () => {
    vi.mocked(apiFetch).mockResolvedValue(page);
    const { onChange } = setup({ q: "agent", category: "模型发布", days: 7 });
    await waitFor(() =>
      expect(vi.mocked(apiFetch)).toHaveBeenCalledWith(
        expect.stringContaining("category="),
      ),
    );
    const path = vi.mocked(apiFetch).mock.calls.map((c) => String(c[0])).find((p) => p.includes("/search"))!;
    expect(path).toContain("q=agent");
    expect(path).toContain("days=7");
    expect(path).toContain("category=");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /研究进展/ }));
    expect(onChange).toHaveBeenCalledWith({ category: "研究进展" });
    // days seg：days=7 → 近 7 天 on
    expect(screen.getByRole("button", { name: "近 7 天" })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "全部" }));
    expect(onChange).toHaveBeenCalledWith({ days: 9999 });
  });

  it("终审 #1：点下一页显式保页（resetPage=false）", async () => {
    vi.mocked(apiFetch).mockResolvedValue({ ...page, total: 25 });
    const { onChange } = setup({ q: "agent" });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /下一页/ }));
    expect(onChange).toHaveBeenCalledWith({ page: 2 }, false);
  });
});
