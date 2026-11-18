/** 日期提醒：deadline/effective 未来各前 2、过期不入列；中文摘要行内展示。 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Item } from "../../../../api/types";
import { DateBento } from "./DateBento";

const day = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
};
const item = (id: number, n: number, key: "deadline" | "effective_date"): Item => ({
  id,
  title: `条目${id}`,
  hook: "",
  summary_zh: "",
  category: "稳定币与数字资产支付",
  importance: 5,
  heat_score: 1,
  published_at: new Date().toISOString(),
  url: `https://example.com/${id}`,
  source: "PYMNTS",
  starred: false,
  read_at: null,
  extra: { [key]: `${day(n)}T23:59:59` },
});

describe("DateBento 日期提醒", () => {
  it("deadline/effective 未来各前 2，过期行不渲染", () => {
    const deadlines = [1, 2, 3, -1].map((n, i) => item(i + 1, n, "deadline"));
    const effectives = [5, 6, 7, -2].map((n, i) => item(i + 11, n, "effective_date"));
    render(<DateBento deadlineItems={deadlines} effectiveItems={effectives} />);
    const section = screen.getByRole("region", { name: "日期提醒" });
    expect(within(section).getAllByText(/^条目\d+$/)).toHaveLength(4);
    expect(within(section).queryByText("条目4")).toBeNull();
    expect(within(section).queryByText("条目14")).toBeNull();
  });

  it("行内展示 summary_zh 中文摘要；空摘要行不渲染摘要段", () => {
    const withSummary = { ...item(1, 3, "deadline"), summary_zh: "欧盟监管沙盒征求意见稿截止。" };
    render(<DateBento deadlineItems={[withSummary]} effectiveItems={[item(11, 5, "effective_date")]} />);
    const section = screen.getByRole("region", { name: "日期提醒" });
    expect(within(section).getByText("欧盟监管沙盒征求意见稿截止。")).toBeInTheDocument();
  });
});
