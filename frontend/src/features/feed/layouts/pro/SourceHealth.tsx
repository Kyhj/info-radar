/** 信源健康：ok/failing/disabled 三态全量展示，运行态字段直接来自 M1 端点。 */
import type { SourceHealth as SourceHealthRow } from "../../../../api/types";

export function SourceHealthBlock({ sources }: { sources?: SourceHealthRow[] }) {
  return (
    <section aria-label="信源健康" className="glass h-full min-w-0 p-4">
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">信源健康</h2>
      <div className="mt-1 flex flex-col">
        {(sources ?? []).map((source) => (
          <div
            key={source.id}
            className={`flex min-w-0 items-center justify-between gap-2 border-b border-surface/50 py-2 text-[13px] last:border-b-0 ${source.status === "disabled" ? "text-faint" : ""}`}
          >
            <span className="min-w-0">
              <span className="flex min-w-0 items-center gap-1.5">
                <i
                  aria-hidden
                  className={`font-bold ${source.status === "ok" ? "text-em-ink" : source.status === "failing" ? "text-[var(--danger)]" : ""}`}
                >
                  {source.status === "ok" ? "●" : source.status === "failing" ? "▲" : "✕"}
                </i>
                <span className="truncate font-semibold">{source.name}</span>
              </span>
              {source.note && (
                <span className="mt-0.5 block truncate text-[11px] text-faint">{source.note}</span>
              )}
            </span>
            <b className="num shrink-0 text-[12px]">
              {source.status === "ok" && `正常 · ${source.today_count}`}
              {source.status === "failing" && `异常 · ${source.today_count}`}
              {source.status === "disabled" && `禁用 · ${source.today_count}`}
            </b>
          </div>
        ))}
        {sources?.length === 0 && <p className="py-5 text-center text-sm text-sub">暂无信源</p>}
      </div>
    </section>
  );
}
