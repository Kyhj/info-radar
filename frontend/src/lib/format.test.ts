import { describe, expect, it } from "vitest";
import { formatTime, stars } from "./format";

describe("formatTime 时间文案", () => {
  const now = new Date(2026, 9, 19, 12, 0); // 2026-10-19 12:00 本地

  it("今天 → HH:MM", () => {
    expect(formatTime(new Date(2026, 9, 19, 9, 42), now)).toBe("09:42");
  });

  it("昨天 → 昨天 HH:MM", () => {
    expect(formatTime(new Date(2026, 9, 18, 21, 30), now)).toBe("昨天 21:30");
  });

  it("更早 → MM-DD HH:MM", () => {
    expect(formatTime(new Date(2026, 9, 16, 8, 5), now)).toBe("10-16 08:05");
  });
});

describe("stars 星级", () => {
  it("importance=3 → 3 实心 2 补位", () => {
    expect(stars(3)).toEqual({ on: 3, off: 2, title: "重要度 3/5" });
  });

  it("null → 0 实心 5 补位", () => {
    expect(stars(null)).toEqual({ on: 0, off: 5, title: "重要度 0/5" });
  });
});
