import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { Item } from "../../api/types";
import { ItemCard } from "./ItemCard";

vi.mock("../../api/client", () => ({ apiFetch: vi.fn() }));
const { apiFetch } = await import("../../api/client");

vi.mocked(apiFetch).mockImplementation(((p: unknown) => {
  if (String(p).includes("/me")) return Promise.resolve({ authenticated: false });
  return Promise.reject(new Error(`unexpected ${String(p)}`));
}) as typeof apiFetch);

function renderCard(ui: React.ReactElement) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const base: Item = {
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

describe("ItemCard 渲染（TC-P1-18）", () => {
  it("分类色签取色、星级与时间文案、外链安全属性", () => {
    const { container } = renderCard(<ItemCard item={base} />);
    const dot = container.querySelector<HTMLElement>("[data-cat-dot]");
    expect(dot).toHaveStyle({ backgroundColor: "#1B7F4E" }); // 模型发布
    expect(screen.getByTitle("重要度 3/5")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /开源 32B/ })).toHaveAttribute(
      "rel",
      "noopener",
    );
    expect(screen.getByRole("link", { name: /开源 32B/ })).toHaveAttribute(
      "target",
      "_blank",
    );
    expect(screen.getByText("36kr")).toBeInTheDocument();
  });

  it("未收录分类退兜底灰", () => {
    const odd = { ...base, category: "不存在的分类" };
    const { container } = renderCard(<ItemCard item={odd} />);
    expect(container.querySelector<HTMLElement>("[data-cat-dot]")).toHaveStyle({
      backgroundColor: "#A8A29E",
    });
  });

  it("摘要点击收起/展开切换（默认展开）", async () => {
    const user = userEvent.setup();
    renderCard(<ItemCard item={base} />);
    const tog = screen.getByRole("button", { name: "收起摘要" });
    expect(tog).toHaveAttribute("aria-expanded", "true");
    await user.click(tog);
    expect(screen.getByRole("button", { name: "展开摘要" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    await user.click(screen.getByRole("button", { name: "展开摘要" }));
    expect(screen.getByRole("button", { name: "收起摘要" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("已读卡片带已读淡化标记", () => {
    const read = { ...base, read_at: new Date().toISOString() };
    const { container } = renderCard(<ItemCard item={read} />);
    expect(container.firstElementChild).toHaveAttribute("data-read", "true");
  });

  it("星标按钮反映 item.starred 状态", () => {
    renderCard(<ItemCard item={{ ...base, starred: true }} />);
    expect(screen.getByRole("button", { name: "已收藏" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});

describe("ItemCard 已读转化（TC-P2-19）", () => {
  it("已登录点外链：先 read PATCH 后 window.open", async () => {
    const order: string[] = [];
    const open = vi.spyOn(window, "open").mockImplementation(() => {
      order.push("open");
      return null;
    });
    vi.mocked(apiFetch).mockImplementation((p, init) => {
      const path = String(p);
      if (path.includes("/me")) {
        order.push("me");
        return Promise.resolve({ authenticated: true });
      }
      if (init?.method === "PATCH") {
        order.push("patch");
        return Promise.resolve({ read_at: new Date().toISOString() });
      }
      return Promise.reject(new Error(`unexpected ${path}`));
    });
    const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ItemCard slug="ai" item={{ ...base, id: 99 }} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await waitFor(() => expect(order).toContain("me")); // me 已加载
    await user.click(screen.getByRole("link", { name: /原文/ }));
    await waitFor(() => expect(order).toContain("open"));
    expect(open).toHaveBeenCalledWith(base.url, "_blank", "noopener");
    expect(order.indexOf("patch")).toBeLessThan(order.indexOf("open")); // 先 read 再开窗
    open.mockRestore();
  });
});
