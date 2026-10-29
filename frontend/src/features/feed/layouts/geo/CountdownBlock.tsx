/** geo 申报倒计时块（效果图 F .blk#dd）：order=deadline&h=all&page_size=8 取数
 *  （TC-M4-04 钉死），前端滤未来取前 4；色档 data-tone hot/soon/calm。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../../api/client";
import type { ItemsPage } from "../../../../api/types";
import { useItemActions } from "../../useItemActions";
import { cdTone, daysUntil, extraStr, mdDate, pcatColor } from "./shared";

export function useDeadlineItems(slug: string) {
  const q = useQuery({
    queryKey: ["geo-dd", slug],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items?order=deadline&h=all&page_size=8`),
  });
  const rows = (q.data?.items ?? [])
    .map((it) => ({ it, dl: extraStr(it.extra, "deadline") }))
    .filter((r) => r.dl && daysUntil(r.dl) >= 0) // 过期截止不展示（台账裁决）
    .slice(0, 4);
  return { q, rows };
}

export function CountdownBlock({ slug }: { slug: string }) {
  const { q, rows } = useDeadlineItems(slug);
  const { openExternal } = useItemActions(slug);
  return (
    <section id="geo-dd" aria-busy={q.isPending}
      className="glass overflow-hidden">
      <h2 className="flex items-center gap-2 border-b border-surface/60 px-4 py-3 text-[15px] font-extrabold">
        <i className="h-2.5 w-2.5 rounded-[3px] bg-[var(--danger)]" />
        申报倒计时
        <span className="num ml-auto text-xs font-semibold text-faint">{rows.length} 项</span>
      </h2>
      {q.isPending && <p className="px-4 py-6 text-center text-sm text-sub">加载中…</p>}
      {q.isError && <p className="px-4 py-6 text-center text-sm text-sub">加载失败，请稍后刷新</p>}
      {rows.map(({ it, dl }) => {
        const days = daysUntil(dl!);
        const tone = cdTone(days);
        return (
          <a
            key={it.id}
            href={it.url}
            target="_blank"
            rel="noopener"
            onClick={(e) => openExternal(e, it, it.url)}
            className="flex items-center gap-3 border-b border-surface/40 px-4 py-3 last:border-b-0 hover:bg-teal-bright/6"
          >
            <span
              data-tone={tone}
              className={`num min-w-[66px] shrink-0 rounded-[9px] px-2 py-1 text-center text-xs font-extrabold ${
                tone === "hot"
                  ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                  : tone === "soon"
                    ? "bg-[var(--warn-soft)] text-[var(--warn)]"
                    : "bg-ink/10 text-sub"
              }`}
            >
              <b className="block text-[17px] leading-tight">{days}</b>天剩余
            </span>
            <span className="min-w-0">
              <span className="block text-[15px] leading-normal font-semibold">{it.title}</span>
              <span className="num mt-0.5 block text-xs text-faint">
                <i className="mr-1 inline-block h-2 w-2 rounded-[2.5px] align-[-1px]" style={{ backgroundColor: pcatColor(it.category) }} />
                {extraStr(it.extra, "level") && <span className="font-semibold text-sub">{extraStr(it.extra, "level")} </span>}
                {extraStr(it.extra, "issuer") ?? it.source} ｜ 截止 {mdDate(dl!)}
              </span>
            </span>
            <span className="num ml-auto shrink-0 text-xs tracking-widest text-star">
              ★{it.importance ?? 0}
            </span>
          </a>
        );
      })}
    </section>
  );
}
