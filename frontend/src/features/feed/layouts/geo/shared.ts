/** geo 布局共享常量与纯函数（细化 §1.6）：七分组映射（定案 #2，日韩归其他、
 *  非洲卢旺达置顶）、辖区中文/类别简称查表（TC-M4-05）、pcat 取色（坑 13）、
 *  倒计时色档（TC-M4-04）。全部纯函数/常量，无副作用。 */
import type { RegionGroup } from "../../../../lib/filters";

export interface GeoGroup {
  /** region URL 参数值（分组键，M4-T3）；单码组 key 即辖区码（API 直传） */
  key: RegionGroup;
  /** 面板徽章码 */
  code: string;
  name: string;
  en: string;
  /** 多码组成员（缺省 = 单码组） */
  codes?: string[];
}

export const GEO_GROUPS: GeoGroup[] = [
  { key: "CN", code: "CN", name: "中国", en: "国内扶持与管制" },
  { key: "US", code: "US", name: "美国", en: "United States" },
  { key: "EU", code: "EU", name: "欧盟", en: "European Union" },
  { key: "AF", code: "AF", name: "非洲", en: "Africa", codes: ["RW", "ET", "KE", "ZA", "NG"] },
  { key: "SEA", code: "SEA", name: "东南亚", en: "Southeast Asia", codes: ["VN", "TH", "ID", "MY"] },
  { key: "ME", code: "ME", name: "中东", en: "Middle East", codes: ["SA", "AE"] },
  // 其他=多码组（含 OTHER 自身与未归组码；未打标条目经 groupOf 兜底进入，API 不带 region）
  {
    key: "OTHER", code: "OT", name: "其他", en: "Others",
    codes: ["AR", "BR", "KZ", "PK", "RU", "IN", "INT", "JP", "KR", "OTHER"],
  },
];

export const REGION_CN: Record<string, string> = {
  CN: "国内", US: "美国", EU: "欧盟", RW: "卢旺达", ET: "埃塞俄比亚", KE: "肯尼亚",
  ZA: "南非", NG: "尼日利亚", VN: "越南", TH: "泰国", ID: "印尼", MY: "马来西亚",
  SA: "沙特", AE: "阿联酋", AR: "阿根廷", BR: "巴西", KZ: "哈萨克斯坦", PK: "巴基斯坦",
  RU: "俄罗斯", IN: "印度", INT: "国际组织", JP: "日本", KR: "韩国", OTHER: "其他",
};

/** 必读 why 标签类别简称（taxonomy.yaml 六类长名 → 短标） */
const CAT_SHORT: Record<string, string> = {
  出海扶持与补贴: "扶持", 关税与贸易壁垒: "关税", 出口管制与制裁: "管制",
  海外合规与准入: "合规", 协定与自贸区: "协定", 跨境电商专项: "电商",
};

/** why 标签：{辖区中文} {类别简称}，未打标辖区兜底「其他」（TC-M4-05） */
export function whyLabel(region: string | undefined, category: string): string {
  return `${region ? REGION_CN[region] ?? "其他" : "其他"} ${CAT_SHORT[category] ?? category}`;
}

const PCAT: Record<string, string> = {
  出海扶持与补贴: "--color-pcat-support", 关税与贸易壁垒: "--color-pcat-tariff",
  出口管制与制裁: "--color-pcat-control", 海外合规与准入: "--color-pcat-compliance",
  协定与自贸区: "--color-pcat-pact", 跨境电商专项: "--color-pcat-ecom",
};

/** policy 六类取色走 pcat 令牌（坑 13：勿混 format.ts catColor——那是 AI 七类） */
export function pcatColor(category: string): string {
  return PCAT[category] ? `var(${PCAT[category]})` : "var(--color-faint)";
}

/** extra 字符串安全读取（LLM 子集可能缺键） */
export function extraStr(extra: Record<string, unknown> | undefined, key: string): string | undefined {
  const v = extra?.[key];
  return typeof v === "string" && v ? v : undefined;
}

/** 七分组撞色（面板徽章/头部着色；值=index.css --geo-* 双主题定义，OTHER 兜底） */
export function geoAccent(key: string): string {
  return `var(--geo-${key.toLowerCase()}, var(--geo-ot))`;
}

/** 条目辖区码 → 分组（未打标/未知码兜底「其他」） */
export function groupOf(region: string | undefined): GeoGroup {
  if (region) {
    const g = GEO_GROUPS.find((x) => (x.codes ? x.codes.includes(region) : x.key === region));
    if (g) return g;
  }
  return GEO_GROUPS[GEO_GROUPS.length - 1];
}

/** ISO 日期(时间)串 → MM-DD（面板/徽标展示口径） */
export function mdDate(iso: string): string {
  return iso.slice(5, 10);
}

/** 距今天数（墙钟日差；deadline naive ISO 按本地解释） */
export function daysUntil(iso: string, now: Date = new Date()): number {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  const a = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const b = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((a - b) / 86400000);
}

/** 倒计时色档：≤7 红 / ≤14 黄 / 其余灰（含过期负值归红） */
export function cdTone(days: number): "hot" | "soon" | "calm" {
  return days <= 7 ? "hot" : days <= 14 ? "soon" : "calm";
}
