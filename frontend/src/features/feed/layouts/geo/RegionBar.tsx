/** geo 辖区筛选条（效果图 F .regionbar）：全部 + 七分组 chips（定案 #2），横滚
 *  （stack 同款 overflow-x）；计数 = stats 近 7 天窗口按组求和（非筛选联动——
 *  counts 端点无 region 分组维度；v2.4 后端支持再联动）。选中态 badge 令牌。 */
import type { RegionGroup } from "../../../../lib/filters";
import { GEO_GROUPS } from "./shared";

export function RegionBar({
  counts,
  total,
  active,
  onPick,
}: {
  /** 分组键 → 近 7 天条数 */
  counts: Record<string, number>;
  total: number;
  /** 当前分组键（undefined = 全部） */
  active: RegionGroup | undefined;
  onPick: (key: RegionGroup | undefined) => void;
}) {
  const chip = (label: string, n: number, key?: RegionGroup) => {
    const on = (key ?? undefined) === active;
    return (
      <button
        key={key ?? "all"}
        aria-pressed={on}
        onClick={() => onPick(on ? undefined : key)}
        className={`flex shrink-0 items-center gap-2 rounded-xl border px-3.5 py-1.5 text-sm ${
          on
            ? "border-[var(--badge)] bg-[var(--badge)] font-bold text-[var(--badge-ink)]"
            : "border-surface/70 bg-surface/55 text-sub hover:text-ink"
        }`}
      >
        <span>{label}</span>
        <span className={`num text-xs ${on ? "opacity-75" : "text-faint"}`}>{n}</span>
      </button>
    );
  };
  return (
    <nav
      aria-label="辖区筛选"
      className="scroll-thin flex gap-2 overflow-x-auto py-0.5 pb-1.5"
    >
      {chip("全部", total)}
      {GEO_GROUPS.map((g) => chip(g.name, counts[g.key] ?? 0, g.key))}
    </nav>
  );
}
