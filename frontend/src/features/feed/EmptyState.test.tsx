import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EmptyState } from "./EmptyState";

describe("空态两文案（TC-P1-22，B13 逐字对齐现版）", () => {
  it("搜索无结果文案带 q", () => {
    render(<EmptyState q="agent" />);
    expect(screen.getByText("没有找到与「agent」相关的条目")).toBeInTheDocument();
  });

  it("筛选为空文案", () => {
    render(<EmptyState />);
    expect(screen.getByText("当前筛选条件下没有内容")).toBeInTheDocument();
  });
});
