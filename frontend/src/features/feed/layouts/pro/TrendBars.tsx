/** 近 7 日入库/筛出走势：纯 CSS div 柱（无 SVG/图表库），kept 决定柱高。 */
import type { TrendDay } from "../../../../api/types";
import { mdDate } from "./shared";

export function TrendBars({ trend }: { trend?: TrendDay[] }) {
  const days = trend ?? [];
  const max = Math.max(...days.map((d) => d.kept), 1);
  const last = days.at(-1);
  const prev = days.at(-2);
  const avg = days.length
    ? Math.round(days.reduce((sum, d) => sum + d.kept, 0) / days.length)
    : null;
  return (
    <section aria-label="近 7 日走势" className="glass h-full min-w-0 p-4">
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">近 7 日走势</h2>
      <div className="mt-3 flex h-[86px] items-end gap-1.5" aria-hidden>
        {days.map((d, i) => (
          <span
            key={d.date}
            data-today={i === days.length - 1 ? "true" : undefined}
            className="min-w-0 flex-1 rounded-t-[3px]"
            style={{
              height: `${Math.max((d.kept / max) * 100, 4)}%`,
              backgroundColor:
                i === days.length - 1
                  ? "var(--color-teal-bright)"
                  : "color-mix(in srgb, var(--color-teal-bright) 45%, transparent)",
            }}
          />
        ))}
      </div>
      <div className="mt-1 flex gap-1.5 text-[10px] text-faint" aria-hidden>
        {days.map((d, i) => (
          <span
            key={d.date}
            className={`min-w-0 flex-1 truncate text-center ${i === days.length - 1 ? "font-bold text-teal-ink" : ""}`}
          >
            {i === days.length - 1 ? "今" : mdDate(d.date).slice(3, 5)}
          </span>
        ))}
      </div>
      {/* 双 role=img：柱本体可供屏幕阅读器读数；日期刻度保持视觉层。 */}
      <div className="sr-only">
        {days.map((d) => (
          <span
            key={d.date}
            role="img"
            aria-label={`${mdDate(d.date)} 筛出 ${d.kept}`}
            data-today={d === last ? "true" : undefined}
          />
        ))}
      </div>
      <p className="num mt-1.5 text-xs text-sub">
        {prev && last
          ? `入库 ${prev.captured} → ${last.captured} · 筛出周均 ${avg}，今 ${last.kept}`
          : "暂无走势数据"}
      </p>
    </section>
  );
}
