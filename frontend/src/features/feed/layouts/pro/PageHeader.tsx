/** d18 PageHeader：R 标 + 标题 + 本地日期 + 三档时间窗（168 是 geo 专属，不配置）。 */
import type { TimeWindow } from "../../../../lib/filters";
import { isoDay } from "./shared";

const WINDOWS: { label: string; value: TimeWindow }[] = [
  { label: "近 24 小时", value: "24" },
  { label: "近 3 天", value: "72" },
  { label: "全部", value: "all" },
];

export function PageHeader({
  h,
  onChange,
}: {
  h: TimeWindow;
  onChange: (patch: { h: TimeWindow }) => void;
}) {
  const weekday = ["日", "一", "二", "三", "四", "五", "六"][new Date().getDay()]!;
  return (
    <header className="flex flex-wrap items-center gap-x-3.5 gap-y-2.5">
      <span
        aria-hidden
        className="grid h-[30px] w-[30px] shrink-0 place-items-center rounded-lg bg-teal-bright text-[15px] font-extrabold text-white"
      >
        R
      </span>
      <h1 className="text-[20px] leading-tight font-extrabold">跨境支付 · 情报看板</h1>
      <time dateTime={isoDay(0)} className="num text-xs text-sub">
        {isoDay(0)} 周{weekday}
      </time>
      <div
        role="group"
        aria-label="时间窗"
        className="ml-auto flex overflow-hidden rounded-[9px] border border-surface/70 text-[12.5px]"
      >
        {WINDOWS.map((w) => (
          <button
            key={w.value}
            type="button"
            aria-pressed={h === w.value}
            className={
              h === w.value
                ? "bg-teal-bright px-3.5 py-1.5 font-bold text-white"
                : "px-3.5 py-1.5 text-sub hover:bg-surface-strong"
            }
            onClick={() => onChange({ h: w.value })}
          >
            {w.label}
          </button>
        ))}
      </div>
    </header>
  );
}
