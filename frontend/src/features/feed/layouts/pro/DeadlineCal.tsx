/** 截止日历：deadline 未来前 4 + effective_date 未来前 3，与 DateBento 同源取数；中文摘要行内展示。 */
import type { Item } from "../../../../api/types";
import { daysUntil, extraStr, mdDate } from "./shared";

function rows(items: Item[] | undefined, key: "deadline" | "effective_date", limit: number) {
  return (items ?? [])
    .map((item) => ({ item, date: extraStr(item.extra, key) }))
    .filter((row) => row.date && daysUntil(row.date) >= 0)
    .slice(0, limit);
}

export function DeadlineCal({
  deadlineItems,
  effectiveItems,
}: {
  deadlineItems?: Item[];
  effectiveItems?: Item[];
}) {
  const deadlines = rows(deadlineItems, "deadline", 4);
  const effectives = rows(effectiveItems, "effective_date", 3);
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
    <section aria-label="截止日历" className="glass min-w-0 p-4">
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">截止日历</h2>
      {deadlines.map(({ item, date }) => row(item, date!, "deadline"))}
      {effectives.map(({ item, date }) => row(item, date!, "effective"))}
      {deadlines.length + effectives.length === 0 && (
        <p className="py-5 text-center text-sm text-sub">暂无日期</p>
      )}
    </section>
  );
}
