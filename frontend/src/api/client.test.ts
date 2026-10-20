import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { apiFetch, ApiError } from "./client";

function stubFetch(payload: unknown, status = 200) {
  return vi.fn().mockResolvedValue(
    new Response(JSON.stringify(payload), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn());
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiFetch 解信封", () => {
  it("code=0 返回 data", async () => {
    vi.stubGlobal("fetch", stubFetch({ code: 0, message: "ok", data: { hello: 1 } }));
    await expect(apiFetch("/api/ui/x")).resolves.toEqual({ hello: 1 });
  });

  it("code≠0 抛 ApiError 且携带 code/message", async () => {
    vi.stubGlobal("fetch", stubFetch({ code: 1001, message: "参数错误" }));
    const err = (await apiFetch("/api/ui/x").catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe(1001);
    expect(err.message).toBe("参数错误");
  });

  it("网络异常 → 统一错误对象", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network down")));
    const err = (await apiFetch("/api/ui/x").catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe(-1);
  });
});
