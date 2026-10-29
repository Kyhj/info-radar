/** geo 简报头（效果图 F .lede）：日期 + 综述模板拼接（今日新收/升温 top2/最近截止，
 *  数字来自 overview+stats，非 LLM）+ 扫描信息。 */
import type { RegionStat } from "../../../../api/types";
import { mdDate, REGION_CN } from "./shared";

const WEEK = ["日", "一", "二", "三", "四", "五", "六"];

export function LedeHeader({
  captured,
  hot,
  nearest,
  sources,
}: {
  captured?: number;
  hot: RegionStat[];
  nearest: { date: string; title: string } | null;
  sources: number;
}) {
  const now = new Date();
  const scan = `${now.getMonth() + 1}月${now.getDate()}日 星期${WEEK[now.getDay()]} ｜ 扫描 ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")} ｜ 覆盖 ${sources} 个信源`;
  const hot2 = hot
    .filter((r) => r.n > r.prev_n)
    .sort((a, b) => b.n - b.prev_n - (a.n - a.prev_n))
    .slice(0, 2)
    .map((r) => `${REGION_CN[r.region] ?? r.region} +${r.n - r.prev_n}`);
  return (
    <header className="lede">
      <h1 className="flex flex-wrap items-baseline gap-x-3.5 gap-y-2 pt-1.5 text-[22px] leading-tight font-extrabold">
        地缘雷达
        <span className="text-[13px] font-normal text-sub">按辖区跟踪涉华政策动态</span>
        <span className="num ml-auto text-xs font-normal text-faint">{scan}</span>
      </h1>
      <p className="mt-2.5 border-l-[3px] border-[var(--navy)] pl-3 text-sm leading-relaxed text-sub">
        今日新收 <b className="num text-ink">{captured ?? "—"}</b> 条。
        {hot2.length > 0 && <>本周升温：{hot2.join("、")}。</>}
        {nearest && (
          <>最近申报截止 <b className="num text-[var(--danger)]">{mdDate(nearest.date)}</b>（{nearest.title}）。</>
        )}
      </p>
    </header>
  );
}
