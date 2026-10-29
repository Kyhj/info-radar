/** TopBar 搜索测试（owner 2026-10-20：搜索收进 topbar，默认图标、点击/Ctrl-K 展开）。 */
import { fireEvent, render, screen, within } from "@testing-library/react";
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

  it("出海政策为真 tab：可点链接指向 /s/policy，与「AI 情报」同款 pill 样式类（TC-M4-01）", () => {
    renderBar();
    const tab = screen.getByRole("link", { name: "出海政策" });
    expect(tab).toHaveAttribute("href", "/s/policy");
    // 同款样式锚关键修饰符 rounded-[10px]（pill 底），AI 情报对照（坑 14：class 只锚关键修饰符）
    expect(tab.className).toContain("rounded-[10px]");
    expect(screen.getByRole("link", { name: "AI 情报" }).className).toContain("rounded-[10px]");
  });

  it("移动档不隐藏 + nav 横滚：tab 无 stack:hidden、有 shrink-0/nowrap；nav 含 overflow-x 与滚动条隐藏类（TC-M4-02）", () => {
    renderBar();
    const tab = screen.getByRole("link", { name: "出海政策" });
    expect(tab).not.toHaveClass("stack:hidden");
    expect(tab).toHaveClass("shrink-0", "whitespace-nowrap");
    const nav = screen.getByRole("navigation", { name: "主导航" });
    expect(nav).toHaveClass(
      "stack:overflow-x-auto",
      "stack:max-w-full",
      "[scrollbar-width:none]",
      "[&::-webkit-scrollbar]:hidden",
    );
  });

  it("AI 情报 tab 恒指 /s/ai 不随当前版块漂移；policy 页仅出海政策高亮（M4 双版块接口锚）", () => {
    render(
      <MemoryRouter initialEntries={["/s/policy"]}>
        <TopBar onSearch={vi.fn()} />
      </MemoryRouter>,
    );
    const ai = screen.getByRole("link", { name: "AI 情报" });
    expect(ai).toHaveAttribute("href", "/s/ai");
    expect(ai.className).not.toContain("font-bold");
    expect(screen.getByRole("link", { name: "出海政策" }).className).toContain("font-bold");
  });

  it("跨境支付第三 tab：nav 内版块 link 顺序 AI 情报 → 出海政策 → 跨境支付，/s/payment href 与同款 pill 样式（TC-M2-01/02）", () => {
    renderBar();
    const pay = screen.getByRole("link", { name: "跨境支付" });
    expect(pay).toHaveAttribute("href", "/s/payment");
    // 同款样式锚关键修饰符 rounded-[10px]（坑 14：class 只锚关键修饰符）
    expect(pay.className).toContain("rounded-[10px]");
    const nav = screen.getByRole("navigation", { name: "主导航" });
    expect(within(nav).getAllByRole("link").map((l) => l.textContent)).toEqual([
      "AI 情报",
      "出海政策",
      "跨境支付",
    ]);
  });

  it("ghost 无残留：无「规划中」文案、无 aria-disabled 占位 span（TC-M4-03）", () => {
    renderBar();
    expect(screen.queryByText(/规划中/)).not.toBeInTheDocument();
    expect(document.querySelector("span[aria-disabled=true]")).toBeNull();
  });

  it("下滚收缩（仅非移动档类名生效）：品牌文字加 ≥860 hidden，rail 档 336px 同宽锚；真 tab 不参与收缩；回顶恢复；搜索展开期间不收缩（TC-M4-04）", async () => {
    renderBar();
    Object.defineProperty(window, "scrollY", { value: 400, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByText("资讯雷达")).toHaveClass("min-[53.75rem]:hidden");
    expect(screen.getByRole("banner")).toHaveClass("rail:w-[336px]");
    // 真 tab 不参与收缩：收缩态仍在且不加 ≥860 hidden
    expect(screen.getByRole("link", { name: "出海政策" })).not.toHaveClass(
      "min-[53.75rem]:hidden",
    );
    // 搜索展开期间不收缩：浮层/内联条需要整行
    await userEvent.click(screen.getByRole("button", { name: "搜索" }));
    expect(screen.getByRole("banner")).not.toHaveClass("rail:w-[336px]");
    // 回滚到顶恢复
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByText("资讯雷达")).not.toHaveClass("hidden");
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  });

  it("收缩态单行收进 336 右栏列：搜索按钮 ≥860 隐藏（Ctrl-K/回顶可达）+ 收缩态间距内边距收紧——防 5 项 flex-wrap 双行压住右栏 sticky top-76（2026-10-29 重叠修复）", async () => {
    renderBar();
    Object.defineProperty(window, "scrollY", { value: 400, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByRole("banner")).toHaveClass(
      "min-[53.75rem]:gap-x-2",
      "min-[53.75rem]:px-3",
    );
    expect(screen.getByRole("button", { name: "搜索" })).toHaveClass(
      "min-[53.75rem]:hidden",
    );
    // 回顶恢复：按钮回来、间距还原
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByRole("button", { name: "搜索" })).not.toHaveClass(
      "min-[53.75rem]:hidden",
    );
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  });

  it("主题按钮（TC-M2-03）：☀/☾ 二选一可见、点击翻转 data-theme 与 aria-pressed、写记忆；docked 定宽 336（定案 #10）", async () => {
    document.documentElement.setAttribute("data-theme", "light");
    localStorage.removeItem("ir-theme");
    renderBar();
    const btn = screen.getByRole("button", { name: "切换主题" });
    expect(btn).toHaveAttribute("aria-pressed", "false");
    expect(btn.querySelector("svg")).toBeInTheDocument(); // ☀/☾ 单 svg，暗态换 ☾
    await userEvent.click(btn);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(btn).toHaveAttribute("aria-pressed", "true");
    expect(localStorage.getItem("ir-theme")).toBe("dark");
    // docked 收缩态仍可见 + 定宽 336（300 + 主题按钮 36）
    Object.defineProperty(window, "scrollY", { value: 400, configurable: true });
    fireEvent.scroll(window);
    expect(screen.getByRole("banner")).toHaveClass("rail:w-[336px]");
    document.documentElement.setAttribute("data-theme", "light");
    localStorage.removeItem("ir-theme");
  });
});
