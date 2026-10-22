/** TopBar 搜索测试（owner 2026-10-20：搜索收进 topbar，默认图标、点击/Ctrl-K 展开）。 */
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { TopBar } from "./TopBar";

function renderBar(onSearch = vi.fn(), q?: string) {
  const on = onSearch as (q: string) => void;
  render(
    <MemoryRouter initialEntries={[q ? `/s/ai?h=72&q=${q}` : "/s/ai"]}>
      <TopBar q={q} onSearch={on} />
    </MemoryRouter>,
  );
  return on;
}

describe("TopBar 搜索（收进 topbar）", () => {
  it("默认只有图标；点击展开 searchbox，输入回车回调", async () => {
    const on = renderBar();
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "搜索" }));
    const box = screen.getByRole("searchbox");
    await userEvent.type(box, "agent{Enter}");
    expect(on).toHaveBeenCalledWith("agent");
  });

  it("Ctrl-K 展开并聚焦；Escape 收起；失焦自动收起（均带退出动画延迟卸载）", async () => {
    renderBar();
    await userEvent.keyboard("{Control>}k");
    expect(screen.getByRole("searchbox")).toHaveFocus();
    await userEvent.type(screen.getByRole("searchbox"), "{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("searchbox")).not.toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "搜索" }));
    fireEvent.blur(screen.getByRole("searchbox"));
    await vi.waitFor(() => expect(screen.queryByRole("searchbox")).not.toBeInTheDocument());
  });

  it("q 激活时默认展开回显；未传 onSearch 不渲染搜索", () => {
    renderBar(vi.fn(), "deepseek");
    expect(screen.getByRole("searchbox")).toHaveValue("deepseek");
    render(
      <MemoryRouter>
        <TopBar />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: "搜索" })).not.toBeInTheDocument();
  });

  it("下滚收缩（仅非移动档类名生效）：品牌文字/占位版块加 ≥860 hidden，rail 档 300px 同宽锚；回顶恢复；搜索展开期间不收缩", async () => {
    renderBar();
    Object.defineProperty(window, "scrollY", { value: 400, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByText("资讯雷达")).toHaveClass("min-[53.75rem]:hidden");
    expect(screen.getByText("出海政策 · 规划中")).toHaveClass("min-[53.75rem]:hidden");
    expect(screen.getByRole("banner")).toHaveClass("rail:w-[300px]");
    // 搜索展开期间不收缩：浮层/内联条需要整行
    await userEvent.click(screen.getByRole("button", { name: "搜索" }));
    expect(screen.getByRole("banner")).not.toHaveClass("rail:w-[300px]");
    // 回滚到顶恢复
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByText("资讯雷达")).not.toHaveClass("hidden");
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  });
});
