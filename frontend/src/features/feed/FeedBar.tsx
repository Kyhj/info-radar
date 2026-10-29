/** 工具行：排序 seg + ★4/仅收藏/未读 toggle + 显示 N 条（N 原型 .toolbar；现版 feed-bar 语义）。 */
import type { Filters } from "../../lib/filters";

export function FeedBar({
  order,
  minImportance,
  starred,
  unread,
  total,
  onChange,
}: {
  order: "heat" | "time";
  minImportance: number | null;
  starred: boolean;
  unread: boolean;
  total: number;
  onChange: (patch: Partial<Filters>) => void;
}) {
  const tog = (on: boolean) =>
    `rounded-full border px-3 py-0.5 text-[13px] stack:py-1 ${
      on
        ? "border-teal-bright/60 bg-surface-strong font-bold text-ink shadow-[0_0_0_2px_rgba(13,168,152,.45)]"
        : "border-surface/60 bg-surface/35 text-sub hover:text-ink"
    }`;
  return (
    <div className="glass flex flex-wrap items-center gap-3.5 px-4 py-2.5">
      <span className="text-xs text-sub">排序</span>
      <div className="inline-flex overflow-hidden rounded-[10px]" role="group" aria-label="排序">
        {(["heat", "time"] as const).map((o) => (
          <button
            key={o}
            aria-pressed={order === o}
            className={`px-3.5 py-1 text-[13px] stack:py-1.5 ${
              order === o
                ? "bg-surface-strong font-bold text-ink"
                : "text-sub hover:text-ink"
            } ${o === "time" ? "border-l border-surface/70" : ""}`}
            onClick={() => onChange({ order: o })}
          >
            {o === "heat" ? "热度" : "最新"}
          </button>
        ))}
      </div>
      <button
        className={tog(minImportance === 4)}
        aria-pressed={minImportance === 4}
        onClick={() =>
          onChange({ min_importance: minImportance === 4 ? undefined : 4 })
        }
      >
        仅看 ★4 以上
      </button>
      <button
        className={tog(starred)}
        aria-pressed={starred}
        onClick={() => onChange({ starred: starred ? undefined : true })}
      >
        仅收藏
      </button>
      <button
        className={tog(unread)}
        aria-pressed={unread}
        onClick={() => onChange({ unread: unread ? undefined : true })}
      >
        未读
      </button>
      <span className="ml-auto text-xs text-sub">
        显示 <b className="text-ink num">{total}</b> 条
      </span>
    </div>
  );
}
