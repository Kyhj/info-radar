/** 今日分类构成 vs 昨日：条形按占比，delta 只在昨日有发布数据时计算。 */
import type { CSSProperties } from "react";
import type { Counts } from "../../../../api/types";
import { paycatColor } from "./shared";

export function CatBars({
  today,
  yesterday,
  active,
  onPick,
}: {
  today?: Counts;
  yesterday?: Counts;
  active?: string;
  onPick: (category: string | undefined) => void;
}) {
  const rows = today?.categories ?? [];
  const total = today?.total || rows.reduce((sum, c) => sum + c.n, 0);
  const yesterdayTotal = yesterday?.categories.reduce((sum, c) => sum + c.n, 0) ?? 0;
  const yesterdayByName = new Map((yesterday?.categories ?? []).map((c) => [c.name, c.n]));

  return (
    <section aria-label="分类构成" className="glass h-full min-w-0 p-4">
      <div className="flex items-center gap-2">
        <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">分类构成</h2>
        {active && (
          <button
            type="button"
            className="ml-auto text-[11px] font-semibold text-teal-ink"
            onClick={() => onPick(undefined)}
          >
            清分类筛选
          </button>
        )}
      </div>
      <div className="mt-2 flex flex-col">
        {rows.map((row) => {
          const prev = yesterdayTotal > 0 ? (yesterdayByName.get(row.name) ?? 0) : null;
          const delta = prev === null ? null : row.n - prev;
          const selected = active === row.name;
          return (
            <button
              key={row.name}
              type="button"
              aria-pressed={selected}
              style={{ "--cat-color": paycatColor(row.name) } as CSSProperties}
              className={`grid min-w-0 grid-cols-[160px_minmax(48px,1fr)_34px_44px] items-center gap-2 border-b border-surface/50 py-1.5 text-left last:border-b-0 ${selected ? "bg-surface-strong" : ""}`}
              onClick={() => onPick(selected ? undefined : row.name)}
            >
              <span className="flex min-w-0 items-center gap-1.5 text-[12.5px] font-semibold">
                <i
                  className="h-2.5 w-2.5 shrink-0 rounded-[3px]"
                  style={{ backgroundColor: "var(--cat-color)" }}
                />
                <span className="whitespace-nowrap">{row.name}</span>
              </span>
              <span className="h-1.5 min-w-0 overflow-hidden rounded bg-ink/10">
                <span
                  className="block h-full rounded"
                  style={{
                    backgroundColor: "var(--cat-color)",
                    width: total ? `${(row.n / total) * 100}%` : "0%",
                  }}
                />
              </span>
              <b className="num text-right text-[12.5px]">{row.n}</b>
              <span className="num text-right text-[11.5px] text-em-ink">
                {delta === null ? "—" : delta >= 0 ? `▲+${delta}` : `▼${delta}`}
              </span>
            </button>
          );
        })}
        {rows.length === 0 && <p className="py-5 text-center text-sm text-sub">暂无分类数据</p>}
      </div>
    </section>
  );
}
