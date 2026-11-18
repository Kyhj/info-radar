/** TC-M2-08：行情排除线 = include_irrelevant 双请求 total 差。 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Counts } from "../../../../api/types";
import { ExclusionNote } from "./ExclusionNote";

const base: Counts = {
  total: 13,
  categories: [],
  importance: [
    { star: 5, n: 0 },
    { star: 4, n: 0 },
    { star: 3, n: 0 },
    { star: 2, n: 0 },
    { star: 1, n: 0 },
  ],
};

describe("TC-M2-08 ExclusionNote", () => {
  it("拦截数 = include_irrelevant.total − 默认 total", () => {
    render(<ExclusionNote included={{ ...base, total: 51 }} base={base} />);
    expect(screen.getByText("今日拦截价格播报 38 条，只收事实与变化。")).toBeInTheDocument();
  });

  it("任一请求未就绪显示占位，不硬造数字", () => {
    render(<ExclusionNote base={base} />);
    expect(screen.getByText("今日拦截价格播报 — 条，只收事实与变化。")).toBeInTheDocument();
  });
});
