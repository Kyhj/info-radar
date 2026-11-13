/** URL 参数 ⇄ 筛选对象编解码（参数名与现版逐一相同；h/d 语义镜像 _read_filters，
 *  views.py:38-61：h∈{24,72,168,all} 默认 24（168=近 7 天，hotfix 2026-10-30 geo 用）；
 *  d=YYYY-MM-DD 优先且与 h 互斥；非法回默认）。
 *  新增 starred/unread（v2.0）。编码只写非默认值，保证往返无损。 */

export type TimeWindow = "24" | "72" | "168" | "all";

/** geo 布局辖区分组键（2026-11-13 owner 重定 11 组 + 全部=无参）。
 *  组键（EU/PAC/SEA/SAS/ME/EA/LAM/AF/GLB）后端直认（api.py REGION_GROUP_CODES
 * 展开成 region__in），单/多码组统一直传 API。 */
export const REGION_GROUPS = ["CN", "US", "EU", "PAC", "SEA", "SAS", "ME", "EA", "LAM", "AF", "GLB"] as const;
export type RegionGroup = (typeof REGION_GROUPS)[number];

export interface Filters {
  h?: TimeWindow;
  d?: string;
  order?: "heat" | "time";
  category?: string;
  source?: number;
  min_importance?: 4;
  starred?: true;
  unread?: true;
  page?: number;
  /** geo 主列表用（100，取满一周分组量）；仅 items 请求查询串消费，URL 态不写。 */
  page_size?: number;
  q?: string;
  /** 搜索态时间范围（近 7/30 天/全部 seg → days=7/30/9999）；仅 q 态消费。 */
  days?: 7 | 30 | 9999;
  /** 辖区分组键（geo 布局消费）；非法值 parse 层丢弃。 */
  region?: RegionGroup;
}

function normalize(f: Filters): Filters {
  const out: Filters = {};
  if (f.h && f.h !== "24") out.h = f.h;
  // 显式设置的 order 一律出参（终审 #2：收藏页缺省是 time，heat 被吞会让 seg 失效；
  // 信息流不点排序时 URL 仍不带 order，缺省语义不变）
  if (f.order) out.order = f.order;
  if (f.category) out.category = f.category;
  if (f.source) out.source = f.source;
  if (f.min_importance) out.min_importance = 4;
  if (f.starred) out.starred = true;
  if (f.unread) out.unread = true;
  if (f.page && f.page > 1) out.page = f.page;
  if (f.page_size) out.page_size = f.page_size;
  if (f.q) out.q = f.q;
  if (f.days && f.days !== 30) out.days = f.days; // 30=搜索缺省，不落 URL
  if (f.d) out.d = f.d; // d 有效时 h 互斥不出现在 out
  if (f.region) out.region = f.region;
  return out;
}

export function parseFilters(search: string | URLSearchParams): Filters {
  const p = search instanceof URLSearchParams ? search : new URLSearchParams(search);
  const f: Filters = {};
  const rawH = p.get("h");
  if (rawH === "24" || rawH === "72" || rawH === "168" || rawH === "all") f.h = rawH;
  const rawD = p.get("d") ?? "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(rawD)) f.d = rawD;
  if (f.d) {
    delete f.h; // d 优先于 h（互斥）
  }
  const rawOrder = p.get("order");
  if (rawOrder === "heat" || rawOrder === "time") f.order = rawOrder;
  if (p.get("category")) f.category = p.get("category")!;
  const rawSrc = p.get("source");
  if (rawSrc && Number.isInteger(Number(rawSrc))) f.source = Number(rawSrc);
  if (p.get("min_importance") === "4") f.min_importance = 4;
  if (p.get("starred") === "1") f.starred = true;
  if (p.get("unread") === "1") f.unread = true;
  const rawPage = p.get("page");
  const pageNum = Number(rawPage);
  if (rawPage && Number.isInteger(pageNum) && pageNum > 0) f.page = pageNum;
  const rawPageSize = p.get("page_size");
  if (rawPageSize && /^\d+$/.test(rawPageSize)) f.page_size = Number(rawPageSize);
  if (p.get("q")) f.q = p.get("q")!;
  const rawDays = Number(p.get("days"));
  if (rawDays === 7 || rawDays === 30 || rawDays === 9999) f.days = rawDays;
  const rawRegion = p.get("region");
  if (rawRegion && (REGION_GROUPS as readonly string[]).includes(rawRegion)) f.region = rawRegion as RegionGroup;
  return normalize(f);
}

export function toQuery(f: Filters): string {
  const n = normalize(f);
  const p = new URLSearchParams();
  if (n.h) p.set("h", n.h);
  if (n.d) p.set("d", n.d);
  if (n.order) p.set("order", n.order);
  if (n.category) p.set("category", n.category);
  if (n.source) p.set("source", String(n.source));
  if (n.min_importance) p.set("min_importance", "4");
  if (n.starred) p.set("starred", "1");
  if (n.unread) p.set("unread", "1");
  if (n.page) p.set("page", String(n.page));
  if (n.page_size) p.set("page_size", String(n.page_size));
  if (n.q) p.set("q", n.q);
  if (n.days) p.set("days", String(n.days));
  if (n.region) p.set("region", n.region);
  const s = p.toString();
  return s ? `?${s}` : "";
}
