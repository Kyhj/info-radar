/** StarButton 乐观更新/失败回滚/未登录提示（TC-P2-16/17/18）。apiFetch mock 不触网。 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import type { Item } from "../../api/types";
import { StarButton } from "./StarButton";

vi.mock("../../api/client", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../../api/client")>();
  return { ...mod, apiFetch: vi.fn() };
});
const { apiFetch } = await import("../../api/client");

const item: Item = {
  id: 7, title: "t", hook: "h", summary_zh: "s", category: "模型发布",
  importance: 3, heat_score: 1, published_at: new Date().toISOString(),
  url: "http://e.com", source: "36kr", starred: false, read_at: null,
};

function setup(it: Item = item) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/s/ai?h=all"]}>
        <StarButton slug="ai" item={it} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { btn: screen.getByRole("button", { name: /收藏/ }), qc };
}

describe("StarButton（TC-P2-16/17/18）", () => {
  it("TC-P2-16 乐观更新：点击即翻转，resolve 后不回滚", async () => {
    let resolvePatch!: (v: unknown) => void;
    vi.mocked(apiFetch).mockImplementation((p, init) => {
      if (String(p).includes("/me")) return Promise.resolve({ authenticated: true });
      if (init?.method === "PATCH")
        return new Promise((r) => {
          resolvePatch = r;
        });
      return Promise.reject(new Error("unexpected"));
    });
    const { btn } = setup();
    await screen.findByRole("button", { name: /收藏/ });
    await waitFor(() => expect(vi.mocked(apiFetch)).toHaveBeenCalledWith("/api/ui/me"));
    const user = userEvent.setup();
    await user.click(btn);
    expect(btn).toHaveAttribute("aria-pressed", "true"); // PATCH 尚未 resolve
    await act(async () => {
      resolvePatch({ starred: true });
    });
    await waitFor(() => expect(btn).toHaveAttribute("aria-pressed", "true"));
  });

  it("TC-P2-17 失败回滚：PATCH 401 → 星标视觉回滚", async () => {
    let rejectPatch!: (e: unknown) => void;
    vi.mocked(apiFetch).mockImplementation((p, init) => {
      if (String(p).includes("/me")) return Promise.resolve({ authenticated: true });
      if (init?.method === "PATCH")
        return new Promise((_r, rej) => {
          rejectPatch = rej;
        });
      return Promise.reject(new Error("unexpected"));
    });
    const seeded: Item = { ...item, id: 9 };
    const key = ["items", "ai", {}] as const;
    const { btn, qc } = setup(seeded);
    qc.setQueryData(key, { total: 1, page: 1, page_size: 20, items: [seeded] });
    const user = userEvent.setup();
    await waitFor(() => expect(vi.mocked(apiFetch)).toHaveBeenCalledWith("/api/ui/me"));
    await user.click(btn);
    expect(
      (qc.getQueryData(key) as { items: Item[] }).items[0].starred,
    ).toBe(true); // 先乐观进缓存
    await act(async () => {
      rejectPatch(new ApiError(2001, "未登录"));
    });
    await waitFor(() => expect(btn).toHaveAttribute("aria-pressed", "false")); // 本地态回滚
    expect(
      (qc.getQueryData(key) as { items: Item[] }).items[0].starred,
    ).toBe(false); // 缓存快照回滚（渲染源）
  });

  it("TC-P2-18 未登录提示：点击出提示，链接 next=当前路径；不发 PATCH", async () => {
    vi.mocked(apiFetch).mockImplementation((p) => {
      if (String(p).includes("/me")) return Promise.resolve({ authenticated: false });
      return Promise.reject(new Error("PATCH 不应发出"));
    });
    const { btn } = setup();
    const user = userEvent.setup();
    await waitFor(() => expect(vi.mocked(apiFetch)).toHaveBeenCalledWith("/api/ui/me"));
    await user.click(btn);
    const link = await screen.findByRole("link", { name: /登录后可收藏/ });
    expect(link).toHaveAttribute("href", "/admin/login/?next=%2Fs%2Fai%3Fh%3Dall");
    expect(vi.mocked(apiFetch)).not.toHaveBeenCalledWith(
      expect.stringContaining("items/7"),
      expect.objectContaining({ method: "PATCH" }),
    );
  });
});
