import { describe, expect, it } from "vitest";
import { parseFilters, toQuery } from "./filters";

describe("filters 编解码", () => {
  it("URL 串 ⇄ 筛选对象往返无损", () => {
    const qs =
      "?h=72&order=time&category=%E6%A8%A1%E5%9E%8B%E5%8F%91%E5%B8%83&source=3&min_importance=4&starred=1&unread=1&page=2&q=agent";
    const f = parseFilters(qs);
    expect(f).toEqual({
      h: "72",
      order: "time",
      category: "模型发布",
      source: 3,
      min_importance: 4,
      starred: true,
      unread: true,
      page: 2,
      q: "agent",
    });
    expect(parseFilters(toQuery(f))).toEqual(f);
  });

  it("h=bogus 回默认 24（不出现在规范化对象）", () => {
    expect(parseFilters("?h=bogus")).toEqual({});
  });

  it("d 与 h 同给 d 胜", () => {
    const f = parseFilters("?d=2026-10-19&h=72");
    expect(f.d).toBe("2026-10-19");
    expect(f.h).toBeUndefined();
    expect(parseFilters(toQuery(f))).toEqual(f);
  });

  it("page 非数字回 1", () => {
    expect(parseFilters("?page=abc")).toEqual({});
  });

  it("显式设置的 order 双向保留（终审 #2：收藏页 heat 缺省不可吞）", () => {
    expect(toQuery({ order: "heat" })).toBe("?order=heat");
    expect(parseFilters("?order=heat")).toEqual({ order: "heat" });
    expect(toQuery({ order: "time" })).toBe("?order=time");
  });

  it("region 分组键往返无损（TC-M4-03）；非法值回默认丢弃", () => {
    for (const r of ["CN", "US", "EU", "PAC", "SEA", "SAS", "ME", "EA", "LAM", "AF", "GLB"]) {
      const qs = `?region=${r}`;
      const f = parseFilters(qs);
      expect(f.region).toBe(r);
      expect(toQuery(f)).toBe(qs);
    }
    expect(parseFilters("?region=XX")).toEqual({}); // 非分组键丢弃（不进 API，后端 400 防线前端先挡）
    expect(toQuery({ region: undefined })).toBe("");
  });

  it("h=168（geo 近 7 天窗，hotfix 2026-10-30）合法且往返无损", () => {
    expect(parseFilters("?h=168")).toEqual({ h: "168" });
    expect(toQuery({ h: "168" })).toBe("?h=168");
  });

  it("page_size 编解码（geo 主列表 100，仅 API 查询串消费）；非数字丢弃", () => {
    expect(parseFilters("?page_size=100")).toEqual({ page_size: 100 });
    expect(toQuery({ page_size: 100 })).toBe("?page_size=100");
    expect(parseFilters("?page_size=abc")).toEqual({});
  });
});
