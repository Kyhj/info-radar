/** TC-M2-12：截止日历复用布局已取数，deadline 前 4 / effective 前 3 且过期不展示；
 *  标题跳原文（openExternal），中文摘要默认收起可展开。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Item } from "../../../../api/types";
import { DeadlineCal } from "./DeadlineCal";

vi.mock("../../../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../../../api/client");

const now = new Date().toISOString();
const day = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
};
const item = (id: number, n: number, key: "deadline" | "effective_date"): Item => ({
  id,
  title: `条目${id}`,
  hook: "",
  summary_zh: "",
  category: "稳定币与数字资产支付",
  importance: 5,
  heat_score: 1,
  published_at: now,
  url: `https://example.com/${id}`,
  source: "PYMNTS",
  starred: false,
  read_at: null,
  extra: { [key]: `${day(n)}T23:59:59` },
});

const renderCal = (deadlines: Item[], effectives: Item[]) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <DeadlineCal slug="payment" deadlineItems={deadlines} effectiveItems={effectives} />
    </QueryClientProvider>,
  );

describe("TC-M2-12 DeadlineCal", () => {
  it("deadline 未来前 4、effective 未来前 3，过期行不渲染", () => {
    const deadlines = [1, 2, 3, 4, -1].map((n, i) => item(i + 1, n, "deadline"));
    const effectives = [5, 6, 7, -2].map((n, i) => item(i + 11, n, "effective_date"));
    renderCal(deadlines, effectives);
    const section = screen.getByRole("region", { name: "截止日历" });
    expect(within(section).getAllByText(/^条目\d+$/)).toHaveLength(7);
    expect(within(section).queryByText("条目5")).toBeNull();
    expect(within(section).queryByText("条目14")).toBeNull();
  });

  it("标题为链接：先 read PATCH 再 window.open", async () => {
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
    renderCal([item(1, 3, "deadline")], []);
    await userEvent.click(screen.getByRole("link", { name: "条目1" }));
    await vi.waitFor(() => expect(order).toEqual(["patch", "open"]));
    open.mockRestore();
  });

  it("中文摘要默认收起，点击展开；空摘要行无展开按钮", async () => {
    vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
      const url = String(p);
      if (url.includes("/me")) return Promise.resolve({ authenticated: false });
      return Promise.reject(new Error(`unexpected ${url}`));
    }) as typeof apiFetch);
    const withSummary = { ...item(1, 3, "deadline"), summary_zh: "欧盟监管沙盒征求意见稿截止。" };
    renderCal([withSummary], [item(11, 5, "effective_date")]);
    const summary = screen.getByText("欧盟监管沙盒征求意见稿截止。");
    const toggle = screen.getByRole("button", { name: "展开摘要" });
    expect(summary.className).toContain("line-clamp-2");
    await userEvent.click(toggle);
    expect(screen.getByRole("button", { name: "收起摘要" })).toHaveAttribute("aria-expanded", "true");
    expect(summary.className).not.toContain("line-clamp-2");
    expect(screen.getAllByRole("button", { name: /展开摘要|收起摘要/ })).toHaveLength(1);
  });
});
