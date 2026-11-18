/** TC-M2-04：分类构成分类名完整显示且柱形条起点对齐（固定名称列宽）。 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Counts } from "../../../../api/types";
import { CatBars } from "./CatBars";

const counts = {
  total: 12,
  importance: [],
  categories: [
    { name: "中国跨境支付监管", n: 5 },
    { name: "海外监管与市场准入", n: 4 },
    { name: "卡组织与银行合规", n: 2 },
    { name: "稳定币与数字资产支付", n: 1 },
  ],
} satisfies Counts;

describe("CatBars 分类名完整显示且对齐", () => {
  it("分类名不加 truncate，完整文本可见", () => {
    render(<CatBars today={counts} onPick={vi.fn()} />);
    const section = screen.getByRole("region", { name: "分类构成" });
    const nameSpans = within(section).getAllByText(
      /中国跨境支付监管|海外监管与市场准入|卡组织与银行合规|稳定币与数字资产支付/,
    );

    for (const span of nameSpans) {
      expect(span).not.toHaveClass("truncate");
      expect(span).toHaveTextContent(span.textContent!);
    }
    expect(within(section).getByText("中国跨境支付监管")).toBeInTheDocument();
    expect(within(section).getByText("海外监管与市场准入")).toBeInTheDocument();
  });

  it("所有行使用固定名称列宽，柱形条起点对齐", () => {
    render(<CatBars today={counts} onPick={vi.fn()} />);
    const section = screen.getByRole("region", { name: "分类构成" });
    const rows = within(section).getAllByRole("button");
    const gridTemplates = rows.map((row) => row.className.match(/grid-cols-\[[^\]]+\]/)?.[0]);
    const unique = new Set(gridTemplates);
    expect(unique.size).toBe(1);
    expect(gridTemplates[0]).toBe("grid-cols-[160px_minmax(48px,1fr)_34px_44px]");
  });

  it("柱形填充带分类色与占比宽度（回归：只有轨道没有填充）", () => {
    render(<CatBars today={counts} onPick={vi.fn()} />);
    const section = screen.getByRole("region", { name: "分类构成" });
    const fills = within(section)
      .getAllByRole("button")
      .map((row) => row.querySelector("span.block.h-full") as HTMLElement);
    expect(fills).toHaveLength(counts.categories.length);
    for (const fill of fills) {
      expect(fill.style.getPropertyValue("background-color")).toContain("--cat-color");
      expect(fill.style.width).toMatch(/%$/);
    }
  });
});
