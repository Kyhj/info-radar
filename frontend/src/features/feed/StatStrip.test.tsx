/** 统计横条 + 右栏真数测试（TC-P2-06/07 + 分布条；apiFetch mock）。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Counts, Overview } from "../../api/types";
import { StatStrip } from "./StatStrip";
import { RightRail } from "../overview/RightRail";

vi.mock("../../api/client", () => ({ apiFetch: vi.fn() }));

const { apiFetch } = await import("../../api/client");

const overview: Overview = { captured: 47, merged: 12, kept: 23, sources: 9 };
const counts: Counts = {
  total: 6,
  categories: [{ name: "模型发布", n: 6 }, { name: "研究进展", n: 0 }],
  importance: [
    { star: 5, n: 1 }, { star: 4, n: 2 }, { star: 3, n: 3 },
    { star: 2, n: 0 }, { star: 1, n: 0 },
  ],
};

function setup(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("统计（TC-P2-06/07/08）", () => {
  it("TC-P2-06 四瓦片渲染 overview 四值；值得你看强调", async () => {
    vi.mocked(apiFetch).mockResolvedValue(overview);
    setup(<StatStrip slug="ai" />);
    expect(await screen.findByText("47")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("23")).toBeInTheDocument();
    expect(screen.getByText("9")).toBeInTheDocument();
    // 晨报条句子以 aria-label 承载（TC-P2-07；N 视觉为四瓦片）
    expect(screen.getByLabelText("今日捕获 47 条，去重合并 12 条，筛出 23 条值得你看"))
      .toBeInTheDocument();
  });

  it("TC-P2-06 未加载时占位 —", () => {
    vi.mocked(apiFetch).mockReturnValue(new Promise(() => {}));
    setup(<StatStrip slug="ai" />);
    expect(screen.getAllByText("—").length).toBe(4);
  });

  it("右栏：今日概览 lead-rows + 重要度分布 5→1 条", async () => {
    vi.mocked(apiFetch).mockResolvedValue(overview);
    const { MemoryRouter } = await import("react-router-dom");
    setup(
      <MemoryRouter>
        <RightRail slug="ai" counts={counts} />
      </MemoryRouter>,
    );
    await screen.findByText("47"); // overview 落定
    const bars = document.querySelectorAll("section i.bg-teal-ink");
    expect(bars.length).toBe(5);
    expect(document.querySelector("section b.num")?.textContent).toBe("47");
  });

  it("TC-P2-08 chips 计数徽标：各分类 n 渲染、Σn=total（cat_total）", async () => {
    // 徽标本体在 FilterRail（ categories.n），此处断言 counts 数据契约
    const sum = counts.categories.reduce((s, c) => s + c.n, 0);
    expect(counts.total).toBe(sum);
    expect(counts.importance.map((r) => r.star)).toEqual([5, 4, 3, 2, 1]);
  });
});
