/** 展示口径移植（现版 apps/dashboard/views.py）：时间文案、星级、分类色。 */

/** 时间文案：今天 HH:MM / 昨天 HH:MM / MM-DD HH:MM（本地时区，views.py:79-94 口径）。 */
export function formatTime(date: Date, now: Date = new Date()): string {
  const hm = `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  const day = (d: Date) => d.getFullYear() * 10000 + d.getMonth() * 100 + d.getDate();
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (day(date) === day(now)) return hm;
  if (day(date) === day(yesterday)) return `昨天 ${hm}`;
  return `${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")} ${hm}`;
}

/** 星级：实心×imp + 补位至 5；title 口径「重要度 n/5」（views.py:92）。 */
export function stars(imp: number | null): { on: number; off: number; title: string } {
  const on = imp ?? 0;
  return { on, off: 5 - on, title: `重要度 ${on}/5` };
}

/** 分类色：七类 + 兜底（细化 §1.3 N token 表；灰 #A8A29E 对齐原型弱色）。 */
export const CAT_COLORS: Record<string, string> = {
  模型发布: "#1B7F4E",
  研究进展: "#2E6BC4",
  产品动态: "#A87B14",
  行业融资: "#7E4FC0",
  政策监管: "#C13B2E",
  教程资源: "#0E86B8",
  观点讨论: "#C04680",
};

export function catColor(category: string | null | undefined): string {
  return (category && CAT_COLORS[category]) || "#A8A29E";
}
