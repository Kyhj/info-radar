/** 日期提醒：deadline/effective_date 最近两条，过期不入列；天数按墙钟日差；中文摘要行内展示。 */
import type { Item } from "../../../../api/types";
import { daysUntil, extraStr, mdDate } from "./shared";

export function DateBento({
  deadlineItems,
  effectiveItems,
}: {
  deadlineItems?: Item[];
  effectiveItems?: Item[];
}) {
  const deadlines = (deadlineItems ?? [])
    .map((item) => ({ item, date: extraStr(item.extra, "deadline") }))
    .filter((row) => row.date && daysUntil(row.date) >= 0)
    .slice(0, 2);
  const effectives = (effectiveItems ?? [])
    .map((item) => ({ item, date: extraStr(item.extra, "effective_date") }))
    .filter((row) => row.date && daysUntil(row.date) >= 0)
    .slice(0, 2);

  const row = (item: Item, date: string, kind: "deadline" | "effective") => {
    const days = daysUntil(date);
    return (
      <div
        key={`${kind}-${item.id}`}
        className="border-b border-surface/50 py-2 text-[13px] last:border-b-0"
      >
        <div className="flex min-w-0 items-center justify-between gap-2">
          <span className="truncate">{item.title}</span>
          <b
            className={`num shrink-0 text-[12px] ${kind === "deadline" ? "text-[var(--warn)]" : "text-em-ink"}`}
          >
            {mdDate(date)} · {days}天
          </b>
        </div>
        {item.summary_zh && (
          <p className="mt-0.5 line-clamp-2 text-[12px] leading-relaxed text-sub">
            {item.summary_zh}
          </p>
        )}
      </div>
    );
  };

  return (
    <section aria-label="日期提醒" className="glass h-full min-w-0 p-4">
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">日期提醒</h2>
      {deadlines.map(({ item, date }) => row(item, date!, "deadline"))}
      {effectives.map(({ item, date }) => row(item, date!, "effective"))}
      {deadlines.length + effectives.length === 0 && (
        <p className="py-5 text-center text-sm text-sub">暂无日期</p>
      )}
    </section>
  );
}
