/** geo 升温条（效果图 F .hotline）：stats.regions delta>0 前 3（辖区级，无类别细分——
 *  stats 无类别维度）。 */
import type { RegionStat } from "../../../../api/types";
import { REGION_CN } from "./shared";

export function HotStrip({ regions }: { regions: RegionStat[] }) {
  const hot = regions
    .filter((r) => r.n > r.prev_n)
    .sort((a, b) => b.n - b.prev_n - (a.n - a.prev_n))
    .slice(0, 3);
  if (hot.length === 0) return null;
  return (
    <p className="flex flex-wrap items-center gap-2.5 rounded-xl border border-dashed border-surface/70 bg-ink/5 px-3.5 py-2 text-[13px] text-sub">
      <b className="text-[var(--hot)]">本周升温</b>
      {hot.map((r) => (
        <span key={r.region}>
          {REGION_CN[r.region] ?? r.region} <b className="text-[var(--hot)]">+{r.n - r.prev_n}</b>
        </span>
      ))}
      <span className="rounded-full border border-surface/70 px-2 py-px text-xs text-faint">较上周</span>
    </p>
  );
}
