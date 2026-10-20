import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Pager } from "./Pager";

describe("Pager 分页（TC-P1-21）", () => {
  it("第 1 页无 prev，页码文案", () => {
    render(<Pager page={1} pages={3} onChange={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /上一页/ })).toBeNull();
    expect(screen.getByText("第 1 / 3 页")).toBeInTheDocument();
  });

  it("末页无 next", () => {
    render(<Pager page={3} pages={3} onChange={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /下一页/ })).toBeNull();
    expect(screen.getByRole("button", { name: /上一页/ })).toBeInTheDocument();
  });

  it("点击翻页回调目标页", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<Pager page={1} pages={3} onChange={onChange} />);
    await user.click(screen.getByRole("button", { name: /下一页/ }));
    expect(onChange).toHaveBeenCalledWith(2);
  });
});
