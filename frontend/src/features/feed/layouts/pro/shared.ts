/** payment/pro 布局纯工具：paycat 映射与 extra 安全读取。三套分类令牌互不混用
 *  （paycat=payment；pcat=policy；format.catColor=AI）。 */
export const PAYCAT_CATEGORIES = [
  "中国跨境支付监管",
  "海外监管与市场准入",
  "卡组织与银行合规",
  "稳定币与数字资产支付",
  "支付机构与产品",
  "清算与基础设施",
] as const;

export function paycatColor(category: string): string {
  const i = PAYCAT_CATEGORIES.indexOf(category as (typeof PAYCAT_CATEGORIES)[number]);
  return i >= 0 ? `var(--color-paycat-${i + 1})` : "var(--color-faint)";
}

export function extraStr(
  extra: Record<string, unknown> | undefined,
  key: string,
): string | undefined {
  const value = extra?.[key];
  return typeof value === "string" && value ? value : undefined;
}

export function isoDay(offset = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function daysUntil(iso: string, now: Date = new Date()): number {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  const a = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const b = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((a - b) / 86400000);
}

export function mdDate(iso: string): string {
  return iso.slice(5, 10);
}
