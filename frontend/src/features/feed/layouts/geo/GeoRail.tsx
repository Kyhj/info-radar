/** geo 右栏（效果图 F .rail，≥1120 sticky / 336 定宽口径；2026-11-13 TopBar 取消收缩态）：
 *  必读（order=heat&min_importance=5 top4，why 标签查表 TC-M4-05）/ 即将施行
 *  （order=effective_date 未来前 3——dev 实测 32 条过期项占满升序头部，page_size=100
 *  内前端滤未来；ponytail: >100 条带 effective_date 后未来项可能漏，届时后端加未来
 *  过滤参数）/ Watch 计数（stats 近 7 天）。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../../api/client";
import type { ItemsPage, Item, Stats } from "../../../../api/types";
import { formatTime } from "../../../../lib/format";
import { useItemActions } from "../../useItemActions";
import { daysUntil, extraStr, geoAccent, groupOf, mdDate, REGION_CN, whyLabel } from "./shared";

export function useMustRead(slug: string) {
  return useQuery({
    queryKey: ["geo-must", slug],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items?order=heat&min_importance=5&h=all&page_size=4`),
  });
}

export function useUpcomingEff(slug: string) {
  const q = useQuery({
    queryKey: ["geo-eff", slug],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items?order=effective_date&h=all&page_size=100`),
  });
  const rows = (q.data?.items ?? [])
    .map((it) => ({ it, eff: extraStr(it.extra, "effective_date") }))
    .filter((r) => r.eff && daysUntil(r.eff) >= 0)
    .slice(0, 3);
  return { q, rows };
}

/** 必读 tile hint：辖区分布「美国 2 / 国内 2」（ActionTiles 消费） */
export function regionHint(items: Item[]): string {
  const m = new Map<string, number>();
  for (const it of items) {
    const r = extraStr(it.extra, "region") ?? "OTHER";
    m.set(r, (m.get(r) ?? 0) + 1);
  }
  return [...m.entries()].map(([r, n]) => `${REGION_CN[r] ?? "其他"} ${n}`).join(" / ");
}

export function GeoRail({ slug, stats }: { slug: string; stats?: Stats }) {
  const must = useMustRead(slug);
  const { q: effQ, rows: effRows } = useUpcomingEff(slug);
  const { openExternal } = useItemActions(slug);
  const mustRows = must.data?.items ?? [];
  return (
    // 细化 §1.6「Rail(≥1120 sticky / 移动端面板之后)」：移动端随文档流在面板后渲染（非 hidden）
    <aside className="flex flex-col gap-3.5 rail:sticky rail:top-[76px]">
      <section id="geo-must" className="glass overflow-hidden">
        <h2 className="flex items-center gap-2 border-b border-surface/60 px-3.5 py-2.5 text-[15px] font-extrabold">
          <i className="h-2.5 w-2.5 rounded-[3px] bg-star" />
          今日必读
          <span className="num ml-auto text-xs font-semibold text-faint">★5 × {mustRows.length}</span>
        </h2>
        {must.isPending && <p className="px-4 py-5 text-center text-sm text-sub">加载中…</p>}
        {mustRows.map((it) => {
          /* 2026-11-16 owner：why chip 对齐辖区组撞色（与左侧面板同 geoAccent，
             US 蓝/CN 红…以此类推；未打标兜底 GLB 灰）——不再按类别风险红绿着色 */
          const accent = geoAccent(groupOf(extraStr(it.extra, "region")).key);
          return (
            /* 2026-11-13 紧凑重设计（owner Excel ④）：chip 内联进标题行不再占独立列（标题拿全宽）、
               标题两行截断、meta 单行截断，行距内边距收紧——整块明显变小 */
            <a key={it.id} href={it.url} target="_blank" rel="noopener" onClick={(e) => openExternal(e, it, it.url)}
              className="block border-b border-surface/40 px-3.5 py-2.5 last:border-b-0 hover:bg-teal-bright/6">
              <p className="line-clamp-2 text-[13.5px] leading-snug font-semibold">
                <span
                  className="mr-1.5 inline-block rounded-md px-1.5 py-px align-middle text-[11px] font-bold"
                  style={{ backgroundColor: `color-mix(in srgb, ${accent} 13%, transparent)`, color: accent }}
                >
                  {whyLabel(extraStr(it.extra, "region"), it.category)}
                </span>
                {it.title}
              </p>
              <p className="num mt-1 truncate text-[11px] text-faint">
                {[extraStr(it.extra, "issuer"), extraStr(it.extra, "doc_number"), formatTime(new Date(it.published_at))].filter(Boolean).join(" ｜ ")}
              </p>
            </a>
          );
        })}
      </section>

      <section id="geo-eff" className="glass overflow-hidden">
        <h2 className="flex items-center gap-2 border-b border-surface/60 px-3.5 py-2.5 text-[15px] font-extrabold">
          <i className="h-2.5 w-2.5 rounded-[3px] bg-[var(--go)]" />
          即将施行
          <span className="num ml-auto text-xs font-semibold text-faint">{effRows.length} 项</span>
        </h2>
        {effQ.isPending && <p className="px-4 py-5 text-center text-sm text-sub">加载中…</p>}
        {effRows.map(({ it, eff }) => (
          /* 同必读行紧凑口径（2026-11-13）：生效章内联标题行、两行截断、meta 单行 */
          <a key={it.id} href={it.url} target="_blank" rel="noopener" onClick={(e) => openExternal(e, it, it.url)}
            className="block border-b border-surface/40 px-3.5 py-2.5 last:border-b-0 hover:bg-[var(--go-soft)]">
            <p className="line-clamp-2 text-[13.5px] leading-snug font-semibold">
              <span className="num mr-1.5 inline-block rounded-[8px] bg-[var(--go-soft)] px-2 py-px align-middle text-[11px] font-bold whitespace-nowrap text-[var(--go)]">
                {mdDate(eff!)} 生效
              </span>
              {it.title}
            </p>
            <p className="num mt-1 truncate text-[11px] text-faint">
              {[extraStr(it.extra, "region"), extraStr(it.extra, "doc_number")].filter(Boolean).join(" ｜ ")}
            </p>
          </a>
        ))}
      </section>

      <section className="glass px-4 pb-3 pt-3.5">
        <h3 className="mb-2 text-xs font-bold text-sub">关注辖区 WATCH</h3>
        <ul className="num list-none p-0 text-xs text-sub">
          {(stats?.regions ?? []).map((r) => (
            <li key={r.region} className="flex justify-between gap-3 border-b border-dashed border-surface/50 py-1.5 last:border-b-0">
              <span>{r.region} {REGION_CN[r.region] ?? "其他"}</span>
              <b className="text-ink">{r.n}</b>
            </li>
          ))}
        </ul>
      </section>
    </aside>
  );
}
