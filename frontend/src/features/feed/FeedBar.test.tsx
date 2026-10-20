import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FeedBar } from "./FeedBar";

describe("FeedBar 工具行（TC-P1-19）", () => {
  it("排序两钮：on 态随 props，点击回调 onChange", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<FeedBar order="heat" minImportance={null} starred={false} unread={false} total={23} onChange={onChange} />);
    expect(screen.getByRole("button", { name: "热度" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "最新" })).toHaveAttribute("aria-pressed", "false");
    await user.click(screen.getByRole("button", { name: "最新" }));
    expect(onChange).toHaveBeenCalledWith({ order: "time" });
  });

  it("★4 toggle 勾选回调与 aria-pressed 翻转", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<FeedBar order="heat" minImportance={4} starred={false} unread={false} total={5} onChange={onChange} />);
    const tog = screen.getByRole("button", { name: /仅看 ★4 以上/ });
    expect(tog).toHaveAttribute("aria-pressed", "true");
    await user.click(tog);
    expect(onChange).toHaveBeenCalledWith({ min_importance: undefined });
  });

  it("仅收藏/未读 toggle 回调", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<FeedBar order="heat" minImportance={null} starred={false} unread={false} total={5} onChange={onChange} />);
    await user.click(screen.getByRole("button", { name: "仅收藏" }));
    expect(onChange).toHaveBeenCalledWith({ starred: true });
    await user.click(screen.getByRole("button", { name: "未读" }));
    expect(onChange).toHaveBeenCalledWith({ unread: true });
  });

  it("「显示 N 条」计数", () => {
    render(<FeedBar order="heat" minImportance={null} starred={false} unread={false} total={23} onChange={vi.fn()} />);
    expect(screen.getByText(/显示/).closest("span")).toHaveTextContent("显示");
    expect(screen.getByText("23")).toBeInTheDocument();
  });
});
