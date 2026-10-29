/** 分类 chips 行：分类筛选 + 信源下拉 + 时间窗 seg + 日期（N 原型 .cat-row）。
 *  计数徽标 P2-T2 补（细化澄清 #4）；d 与 h 互斥（d 优先，filters.ts normalize 保证）。
 *  2026-10-20 owner：信源下拉弃原生 select（弹层无法样式化、与玻璃风脱节），改自制 listbox。 */
import { useEffect, useRef, useState } from "react";
import type { Filters } from "../../lib/filters";
import { catColor } from "../../lib/format";
import type { SourceRef } from "../../api/types";

function todayISO(): string {
  const t = new Date();
  return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
}

/** 信源自绘 listbox（v2.3 M4 起 geo FilterPopover 复用；原 FilterRail 内部组件外提导出）。 */
export function SourceSelect({
  sources,
  current,
  onPick,
}: {
  sources: SourceRef[];
  current: string;
  onPick: (id: number | undefined) => void;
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
  const opts: { label: string; id?: number }[] = [
    { label: "全部信源" },
    ...sources.map((s) => ({ label: s.name, id: s.id })),
  ];
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-label="按信源筛选"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex min-w-[8.5rem] items-center justify-between gap-1.5 rounded-[10px] bg-surface/45 px-2.5 py-1 text-[13px] text-sub hover:text-ink"
      >
        {current}
        <svg width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true">
          <path
            d="M2.5 4.5L6 8l3.5-3.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
      {open && (
        /* 双层：玻璃壳只管圆角（overflow-hidden），滚动内移一层——滚动条贴外缘会把
           圆角顶成直角（owner 2026-10-20）。 */
        <div className="glass absolute top-full left-0 z-30 mt-1.5 w-52 overflow-hidden p-1.5">
          <div role="listbox" className="scroll-thin max-h-[15.5rem] overflow-auto rounded-[10px]">
            {opts.map((o) => {
              const on = o.label === current;
              return (
                <li key={o.label} className="list-none">
                  <button
                    type="button"
                    role="option"
                    aria-selected={on}
                    onClick={() => {
                      onPick(o.id);
                      setOpen(false);
                    }}
                    className={`w-full rounded-[9px] px-2.5 py-1.5 text-left text-[13px] ${
                      on
                        ? "bg-surface-strong font-bold text-ink"
                        : "text-sub hover:bg-surface/70 hover:text-ink"
                    }`}
                  >
                    {o.label}
                  </button>
                </li>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

export function FilterRail({
  categories,
  sources,
  filters,
  onChange,
}: {
  categories: { name: string; n: number }[];
  sources: SourceRef[];
  filters: Filters;
  onChange: (patch: Partial<Filters>) => void;
}) {
  const h = filters.h ?? "24";
  return (
    /* 两行（owner 2026-10-20）：上行=分类 chips；下行=信源下拉+时间窗+日期同组——
       下拉选中名长短不一，内联时会推移其它控件（样式偏移）。 */
    <div>
      <div className="flex flex-wrap items-center gap-2 pt-3.5" role="group" aria-label="分类筛选">
        <span className="mr-0.5 text-xs text-sub">分类</span>
        {categories.map((c) => {
          const on = filters.category === c.name;
          return (
            <button
              key={c.name}
              aria-pressed={on}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] ${
                on
                  ? "border-teal-bright/60 bg-surface-strong font-bold text-ink shadow-[0_0_0_2px_rgba(13,168,152,.45)]"
                  : "border-surface/55 bg-surface/38 text-sub hover:text-ink"
              }`}
              onClick={() => onChange({ category: on ? undefined : c.name })}
            >
              <i className="h-2 w-2 rounded-full" style={{ backgroundColor: catColor(c.name) }} />
              {c.name}
              <span className="num text-[11px] opacity-70">{c.n}</span>
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-2 pt-2">
        <span className="mr-0.5 text-xs text-sub">信源</span>
        <SourceSelect
          sources={sources}
          current={sources.find((s) => s.id === filters.source)?.name ?? "全部信源"}
          onPick={(id) => onChange({ source: id })}
        />
        <div className="inline-flex overflow-hidden rounded-[10px]" role="group" aria-label="时间窗">
          {([["24", "近 24 小时"], ["72", "近 3 天"], ["all", "全部"]] as const).map(
            ([v, label], i) => (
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
            ),
          )}
        </div>
        {/* 原生 date 控件空态提示不可跨浏览器依赖（Chrome 按界面语言画「年/月/日」、
            Firefox 画 yyyy/mm/dd、夸克/UC 等国内自绘壳与 iOS Safari 干脆空白）——
            空值时自绘「按日期筛选」浮层（pointer-events-none 点击穿透，不影响弹日历），
            原生占位同步置透明防双显；有值即隐藏恢复。owner 真机夸克实测空白，2026-10-21。 */}
        <div className="relative">
          <input
            aria-label="按日期查看"
            type="date"
            className={`num min-w-[8.5rem] rounded-[10px] border-0 bg-surface/45 px-2 py-1 text-[13px] stack:py-1.5 stack:text-base ${
              filters.d ? "text-sub" : "text-transparent"
            }`}
            max={todayISO()}
            value={filters.d ?? ""}
            onChange={(e) =>
              onChange(e.target.value ? { d: e.target.value, h: undefined } : { d: undefined })
            }
          />
          {!filters.d && (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-0 left-2.5 flex items-center text-[13px] stack:text-base"
            >
              按日期筛选
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
