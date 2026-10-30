/** geo「筛选」浮层（细化定案 #3/Q1-A）：信源 listbox + 时间窗 seg 收进浮层，
 *  交互复用 FilterRail 先例（外点/ESC 关闭、SourceSelect）。 */
import { useEffect, useRef, useState } from "react";
import type { Filters } from "../../../../lib/filters";
import type { SourceRef } from "../../../../api/types";
import { SourceSelect } from "../../FilterRail";

export function FilterPopover({
  sources,
  filters,
  onChange,
}: {
  sources: SourceRef[];
  filters: Filters;
  onChange: (patch: Partial<Filters>) => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  /* geo 缺省时间窗=近 7 天（布局层注入 h=168，与辖区 chips 同窗；hotfix 2026-10-30） */
  const h = filters.h ?? "168";
  const dirty = !!filters.source || h !== "168";
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] ${
          dirty
            ? "border-teal-bright/60 bg-surface-strong font-bold text-ink"
            : "border-surface/55 bg-surface/38 text-sub hover:text-ink"
        }`}
      >
        筛选{dirty ? " ·" : ""}
        <svg width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true">
          <path d="M2.5 4.5L6 8l3.5-3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div className="glass absolute top-full right-0 z-30 mt-1.5 flex flex-col gap-2.5 rounded-2xl p-3">
          <SourceSelect
            sources={sources}
            current={sources.find((s) => s.id === filters.source)?.name ?? "全部信源"}
            onPick={(id) => onChange({ source: id })}
          />
          <div className="inline-flex overflow-hidden rounded-[10px]" role="group" aria-label="时间窗">
            {([["24", "近 24 小时"], ["72", "近 3 天"], ["168", "近 7 天"], ["all", "全部"]] as const).map(([v, label], i) => (
              <button
                key={v}
                aria-pressed={h === v}
                className={`px-3 py-1 text-[13px] ${
                  h === v ? "bg-surface-strong font-bold text-ink" : "text-sub hover:text-ink"
                } ${i > 0 ? "border-l border-surface/70" : ""}`}
                onClick={() => onChange({ h: v, d: undefined })}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
