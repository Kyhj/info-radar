/** TC v2.5 M2 补审：delta 方向语义 + 数据未就绪不渲染进度条/不硬造箭头。 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Counts, Overview, SourceHealth } from "../../../../api/types";
import { KpiRow } from "./KpiRow";

const overview: Overview = { captured: 9, merged: 4, kept: 5, sources: 2 };
const counts = (total: number): Counts => ({
  total,
  categories: [],
  importance: [5, 4, 3, 2, 1].map((star) => ({ star, n: 0 })),
});
const health: SourceHealth[] = [
  { id: 1, name: "源A", status: "ok", last_run_at: null, note: null, today_count: 1 },
  { id: 2, name: "源B", status: "failing", last_run_at: null, note: null, today_count: 0 },
];

describe("KpiRow delta 与就绪态", () => {
  it("delta 为正显示 ▲+N，已读进度按同窗 counts 派生", () => {
    render(
      <KpiRow
        overview={overview}
        sameCounts={counts(9)}
        today={counts(9)}
        yesterday={counts(5)}
        unread={counts(4)}
        mustUnread={counts(1)}
        health={health}
      />,
    );
    const kpis = screen.getByRole("list", { name: "关键指标" });
    expect(within(kpis).getByText("▲ 较昨日 +4 · 已读 5/9")).toBeInTheDocument();
  });

  it("delta 为负显示 ▼ 负值，不出现恒 ▲", () => {
    render(
      <KpiRow
        overview={overview}
        sameCounts={counts(3)}
        today={counts(3)}
        yesterday={counts(8)}
        unread={counts(1)}
        mustUnread={counts(0)}
        health={health}
      />,
    );
    expect(screen.getByText("▼ 较昨日 -5 · 已读 2/3")).toBeInTheDocument();
  });

  it("counts 未就绪：不渲染进度条，delta 显 — 且不带箭头", () => {
    render(<KpiRow overview={overview} health={health} />);
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.getByText("较昨日 —")).toBeInTheDocument();
    expect(screen.getByText("信源 1/2 在线")).toBeInTheDocument();
  });
});
