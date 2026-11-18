/** 截止日历：deadline 未来前 4 + effective_date 未来前 3，与 DateBento 同源取数；
 *  标题链接跳原文（openExternal），中文摘要默认收起可展开。 */
import { useState } from "react";
import type { Item } from "../../../../api/types";
import { useItemActions } from "../../useItemActions";
import { daysUntil, extraStr, mdDate } from "./shared";

function rows(items: Item[] | undefined, key: "deadline" | "effective_date", limit: number) {
  return (items ?? [])
    .map((item) => ({ item, date: extraStr(item.extra, key) }))
    .filter((row) => row.date && daysUntil(row.date) >= 0)
    .slice(0, limit);
}

function Row({
  slug,
  item,
  date,
  kind,
}: {
  slug: string;
  item: Item;
  date: string;
  kind: "deadline" | "effective";
}) {
  const [open, setOpen] = useState(false);
  const { openExternal } = useItemActions(slug);
  const days = daysUntil(date);
  return (
    <div className="border-b border-surface/50 py-2 text-[13px] last:border-b-0">
      <div className="flex min-w-0 items-center justify-between gap-2">
        <a
          href={item.url}
          target="_blank"
          rel="noopener"
          onClick={(e) => openExternal(e, item, item.url)}
          className="truncate transition-colors hover:text-teal-bright"
        >
          {item.title}
        </a>
        <b
          className={`num shrink-0 text-[12px] ${kind === "deadline" ? "text-[var(--warn)]" : "text-em-ink"}`}
        >
          {mdDate(date)} · {days}天
        </b>
      </div>
      {item.summary_zh && (
        <>
          <p
            className={`mt-0.5 text-[12px] leading-relaxed text-sub ${open ? "" : "line-clamp-2"}`}
          >
            {item.summary_zh}
          </p>
          <button
            type="button"
            aria-expanded={open}
            className="mt-0.5 text-[11px] font-semibold text-teal-ink"
            onClick={() => setOpen((v) => !v)}
          >
            {open ? "收起摘要" : "展开摘要"}
          </button>
        </>
      )}
    </div>
  );
}

export function DeadlineCal({
  slug,
  deadlineItems,
  effectiveItems,
}: {
  slug: string;
  deadlineItems?: Item[];
  effectiveItems?: Item[];
}) {
  const deadlines = rows(deadlineItems, "deadline", 4);
  const effectives = rows(effectiveItems, "effective_date", 3);
  return (
    <section aria-label="截止日历" className="glass min-w-0 p-4">
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">截止日历</h2>
      {deadlines.map(({ item, date }) => (
        <Row key={`deadline-${item.id}`} slug={slug} item={item} date={date!} kind="deadline" />
      ))}
      {effectives.map(({ item, date }) => (
        <Row key={`effective-${item.id}`} slug={slug} item={item} date={date!} kind="effective" />
      ))}
      {deadlines.length + effectives.length === 0 && (
        <p className="py-5 text-center text-sm text-sub">暂无日期</p>
      )}
    </section>
  );
}
