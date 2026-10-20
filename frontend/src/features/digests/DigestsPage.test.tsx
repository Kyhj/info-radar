/** 日报页测试（TC-P3-05~07）：列表卡渲染、Markdown 渲染与 script 文本化、阅读视图结构。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { DigestsPage } from "./DigestsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../../api/client")>();
  return { ...mod, apiFetch: vi.fn() };
});

const { apiFetch } = await import("../../api/client");

const list = {
  total: 1,
  page: 1,
  page_size: 20,
  items: [
    {
      id: 9, period: "daily" as const, period_key: "2026-10-19",
      title: "AI 情报雷达日报 · 2026-10-19", lead: "今日导读一段",
      item_count: 15, pushed_channels: ["feishu", "email"],
    },
  ],
};

const detail = {
  ...list.items[0],
  content_md:
    "## 模型发布\n\n1. [开源 32B 模型](https://e.com/a) — 权重公开\n\n**加粗要点** 与 <script>alert(1)</script> 文本",
};

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/s/ai/digests"]}>
        <Routes>
          <Route path="/s/:slug/digests" element={<DigestsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("DigestsPage（TC-P3-05~07）", () => {
  it("TC-P3-05 列表卡：期标题/导读/入选数/推送 chip", async () => {
    vi.mocked(apiFetch).mockResolvedValue(list);
    setup();
    await screen.findByText("AI 情报雷达日报 · 2026-10-19");
    expect(screen.getByText("今日导读一段")).toBeInTheDocument();
    expect(screen.getByText(/15 条入选/)).toBeInTheDocument();
    expect(screen.getByText("已推飞书")).toBeInTheDocument();
    expect(screen.getByText("已推邮件")).toBeInTheDocument();
  });

  it("TC-P3-06/07 阅读视图：kicker/lead 框/Markdown 排版；script 纯文本；条目新标签", async () => {
    vi.mocked(apiFetch).mockImplementation((p) => {
      if (String(p).includes("/digests/9")) return Promise.resolve(detail);
      return Promise.resolve(list);
    });
    setup();
    const user = userEvent.setup();
    await user.click(await screen.findByText("阅读全文 ↓"));
    await screen.findByText("AI 情报 · 日报"); // kicker
    // lead 出现两次：列表卡 + 详情 lead 框
    expect(screen.getAllByText("今日导读一段").length).toBe(2);
    await waitFor(() => expect(screen.getByRole("heading", { name: "模型发布" })).toBeInTheDocument());
    const link = screen.getByRole("link", { name: "开源 32B 模型" });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener");
    expect(screen.getByText(/alert\(1\)/)).toBeInTheDocument(); // script 文本化
    expect(document.querySelector(".digest-md script")).toBeNull();
  });
});
