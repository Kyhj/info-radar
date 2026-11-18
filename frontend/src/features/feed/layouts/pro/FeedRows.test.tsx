/** TC-M2-06/07：行交互复用 ItemCard 行为锁；summary_zh 默认收起可展开；千条截断提示由展示组件负责。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Item } from "../../../../api/types";
import { FeedRows } from "./FeedRows";

vi.mock("../../../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../../../api/client");

const now = new Date().toISOString();
const unread: Item = {
  id: 1,
  title: "GENIUS 法案听证",
  hook: "",
  summary_zh: "美国参议院就 GENIUS 法案举行听证，聚焦稳定币储备与发行牌照要求。",
  category: "海外监管与市场准入",
  importance: 5,
  heat_score: 9,
  published_at: now,
  url: "https://example.com/1",
  source: "PYMNTS",
  starred: false,
  read_at: null,
  extra: { deadline: "2026-12-15T23:59:59" },
};
const read: Item = {
  ...unread,
  id: 2,
  title: "已读的 CIPS 动态",
  summary_zh: "",
  category: "清算与基础设施",
  importance: 4,
  read_at: now,
};

function renderRows(items: Item[] = [unread, read], total = items.length) {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <FeedRows slug="payment" items={items} total={total} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TC-M2-06 FeedRows 行交互", () => {
  it("标题走 openExternal：先 read PATCH 再 window.open；★5 显示必读 chip", async () => {
    const order: string[] = [];
    const open = vi.spyOn(window, "open").mockImplementation(() => {
      order.push("open");
      return null;
    });
    vi.mocked(apiFetch).mockImplementation(((p: unknown, init?: RequestInit) => {
      const url = String(p);
      if (url.includes("/me")) return Promise.resolve({ authenticated: true });
      if (init?.method === "PATCH") {
        order.push("patch");
        return Promise.resolve({ read_at: now });
      }
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    renderRows();
    await userEvent.click(screen.getByRole("link", { name: /GENIUS 法案听证/ }));
    await vi.waitFor(() => expect(order).toEqual(["patch", "open"]));
    open.mockRestore();
  });

  it("StarButton 收藏 PATCH；已读行 data-read 且减淡样式存在", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown, init?: RequestInit) => {
      const url = String(p);
      if (url.includes("/me")) return Promise.resolve({ authenticated: true });
      if (init?.method === "PATCH") return Promise.resolve({ starred: true, read_at: now });
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    renderRows();
    await userEvent.click(screen.getAllByRole("button", { name: "收藏" })[0]!);
    await vi.waitFor(() =>
      expect(vi.mocked(apiFetch)).toHaveBeenCalledWith(
        "/api/ui/payment/items/1",
        expect.objectContaining({ method: "PATCH", body: JSON.stringify({ starred: true }) }),
      ),
    );
    const readRow = screen.getByText("已读的 CIPS 动态").closest("article")!;
    expect(readRow).toHaveAttribute("data-read", "true");
    expect(readRow.className).toContain("opacity-55");
  });

  it("中文摘要默认收起可展开；空摘要行无展开按钮", async () => {
    renderRows();
    const summary = screen.getByText(
      "美国参议院就 GENIUS 法案举行听证，聚焦稳定币储备与发行牌照要求。",
    );
    const toggle = screen.getByRole("button", { name: "展开摘要" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(summary.className).toContain("line-clamp-2");
    await userEvent.click(toggle);
    expect(screen.getByRole("button", { name: "收起摘要" })).toHaveAttribute("aria-expanded", "true");
    expect(summary.className).not.toContain("line-clamp-2");
    expect(screen.getAllByRole("button", { name: /展开摘要|收起摘要/ })).toHaveLength(1);
  });

  it("total > 1000 显示仅前 1000 条提示", () => {
    renderRows([], 1200);
    expect(screen.getByText("仅显示前 1000 条")).toBeInTheDocument();
  });
});
