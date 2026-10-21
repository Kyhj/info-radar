import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Filters } from "../../lib/filters";
import { FilterRail } from "./FilterRail";

const categories = [
  { name: "模型发布", n: 6 },
  { name: "研究进展", n: 0 },
];
const sources = [
  { id: 1, name: "36kr" },
  { id: 2, name: "arXiv" },
];

describe("FilterRail 分类行（TC-P1-20）", () => {
  it("分类高亮随筛选 on；点击回调", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    const filters: Filters = { category: "模型发布" };
    render(
      <FilterRail categories={categories} sources={sources} filters={filters} onChange={onChange} />,
    );
    expect(screen.getByRole("button", { name: /模型发布/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /研究进展/ })).toHaveAttribute("aria-pressed", "false");
    await user.click(screen.getByRole("button", { name: /研究进展/ }));
    expect(onChange).toHaveBeenCalledWith({ category: "研究进展" });
  });

  it("信源下拉含「全部信源」与 enabled 信源，选中回调（自制玻璃 listbox）", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(
      <FilterRail categories={categories} sources={sources} filters={{}} onChange={onChange} />,
    );
    await user.click(screen.getByRole("button", { name: /按信源筛选/ }));
    const opts = screen.getAllByRole("option").map((o) => o.textContent);
    expect(opts).toContain("全部信源");
    expect(opts).toContain("36kr");
    await user.click(screen.getByRole("option", { name: "36kr" }));
    expect(onChange).toHaveBeenCalledWith({ source: 1 });
  });

  it("时间组三钮 + 日期输入 max=今天；d 与 h 互斥回调", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    const today = new Date();
    const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    render(
      <FilterRail categories={categories} sources={sources} filters={{ h: "72" }} onChange={onChange} />,
    );
    expect(screen.getByRole("button", { name: "近 24 小时" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "近 3 天" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "全部" })).toBeInTheDocument();
    const date = screen.getByLabelText(/按日期查看/) as HTMLInputElement;
    expect(date).toHaveAttribute("max", iso);
    fireEvent.change(date, { target: { value: iso } });
    expect(onChange).toHaveBeenCalledWith({ d: iso, h: undefined });
    await user.click(screen.getByRole("button", { name: "全部" }));
    expect(onChange).toHaveBeenCalledWith({ h: "all", d: undefined });
  });

  it("日期空值：自绘「按日期筛选」浮层 + 原生占位置透明（夸克/UC 等自绘壳与 Firefox/Chrome 原生提示不一致，2026-10-21 真机坑）；有值：浮层隐藏恢复原色", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <FilterRail categories={categories} sources={sources} filters={{ h: "24" }} onChange={onChange} />,
    );
    const date = screen.getByLabelText(/按日期查看/);
    expect(date).toHaveClass("text-transparent");
    expect(screen.getByText("按日期筛选")).toBeInTheDocument();
    rerender(
      <FilterRail categories={categories} sources={sources} filters={{ d: "2026-10-21" }} onChange={onChange} />,
    );
    expect(date).not.toHaveClass("text-transparent");
    expect(screen.queryByText("按日期筛选")).not.toBeInTheDocument();
  });
});
