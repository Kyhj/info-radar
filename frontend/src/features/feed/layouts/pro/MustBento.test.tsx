/** TC-M2-03：今日必读多条轮播；摘要只展示中文字段，空摘要不回退英文内容。 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Item } from "../../../../api/types";
import { MustBento } from "./MustBento";

const item = (id: number, summary = `中文摘要${id}`): Item => ({
  id,
  title: `必读标题${id}`,
  hook: `English hook ${id}`,
  summary_zh: summary,
  category: "海外监管与市场准入",
  importance: 5,
  heat_score: 10 - id,
  published_at: "2026-11-18T08:00:00Z",
  url: `https://example.com/${id}`,
  source: "PYMNTS",
  starred: false,
  read_at: null,
});

afterEach(() => {
  vi.useRealTimers();
});

const renderMust = (items: Item[]) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MustBento slug="payment" items={items} />
    </QueryClientProvider>,
  );

describe("MustBento 多条轮播", () => {
  it("展示中文摘要，圆点点击切换第 2 条", () => {
    renderMust([item(1), item(2)]);
    const section = screen.getByRole("region", { name: "今日必读" });

    expect(within(section).getByText("必读标题1")).toBeInTheDocument();
    expect(within(section).getByText("中文摘要1")).toBeInTheDocument();
    expect(within(section).queryByText("必读标题2")).not.toBeVisible();

    const dots = within(section).getAllByRole("button", { name: /第 \d+ 条必读/ });
    expect(dots).toHaveLength(2);
    expect(dots[0]).toHaveAttribute("aria-current", "true");

    fireEvent.click(dots[1]!);
    expect(within(section).getByText("必读标题2")).toBeInTheDocument();
    expect(within(section).getByText("中文摘要2")).toBeInTheDocument();
    expect(dots[1]).toHaveAttribute("aria-current", "true");
    expect(dots[0]).toHaveAttribute("aria-current", "false");
  });

  it("每 5 秒自动轮播下一条", async () => {
    vi.useFakeTimers();
    renderMust([item(1), item(2), item(3)]);

    expect(screen.getByText("必读标题1")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    expect(screen.getByText("必读标题2")).toBeInTheDocument();
  });

  it("单条不渲染圆点，自动轮播不越界", async () => {
    vi.useFakeTimers();
    renderMust([item(1)]);
    expect(screen.queryByRole("button", { name: /第 \d+ 条必读/ })).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(screen.getByText("必读标题1")).toBeInTheDocument();
  });

  it("仅标题跳转，摘要和 meta 不在链接内", () => {
    renderMust([item(1), item(2)]);
    const title = screen.getByText("必读标题1");
    const summary = screen.getByText("中文摘要1");
    const meta = screen.getAllByText(/海外监管与市场准入/)[0]!;

    expect(title.closest("a")).not.toBeNull();
    expect(summary.closest("a")).toBeNull();
    expect(meta.closest("a")).toBeNull();
  });

  it("轮播层平滑过渡，非当前层不响应鼠标", () => {
    renderMust([item(1), item(2)]);
    const active = screen.getByText("中文摘要1").closest("[data-slide]");
    const inactive = screen.getByText("中文摘要2").closest("[data-slide]");

    expect(active).toHaveAttribute("data-active", "true");
    expect(active).toHaveClass("transition");
    expect(active).toHaveClass("duration-500");
    expect(active).toHaveClass("translate-x-0");
    // Tailwind v4 的 translate-x-* 走 CSS translate 属性，transition-property 必须包含 translate。
    expect(active).toHaveStyle({ "transition-property": "opacity, translate, visibility" });
    expect(inactive).toHaveAttribute("data-active", "false");
    expect(inactive).toHaveClass("transition");
    expect(inactive).toHaveClass("duration-500");
    expect(inactive).toHaveClass("translate-x-full");
    expect(inactive).toHaveClass("pointer-events-none");
  });

  it("移动端：slides 用 grid 同格叠层撑开容器高度，不用 absolute（修复单列塌陷空白）", () => {
    renderMust([item(1), item(2)]);
    const slides = screen.getAllByText(/中文摘要\d/).map((el) => el.closest("[data-slide]"));

    for (const slide of slides) {
      expect(slide).toHaveClass("col-start-1");
      expect(slide).toHaveClass("row-start-1");
      expect(slide).not.toHaveClass("absolute");
    }
  });

  it("鼠标悬停暂停轮播，移出后恢复", async () => {
    vi.useFakeTimers();
    renderMust([item(1), item(2)]);
    const section = screen.getByRole("region", { name: "今日必读" });

    fireEvent.mouseEnter(section);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(screen.getByText("必读标题1")).toBeVisible();

    fireEvent.mouseLeave(section);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    expect(screen.getByText("必读标题2")).toBeVisible();
  });

  it("空中文摘要显示占位，不显示英文 hook", () => {
    renderMust([item(1, "")]);
    expect(screen.getByText("暂无中文摘要")).toBeInTheDocument();
    expect(screen.queryByText("English hook 1")).not.toBeInTheDocument();
  });
});
