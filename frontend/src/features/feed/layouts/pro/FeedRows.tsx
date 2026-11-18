/** d18 行式信息流：标题/原文复用 openExternal（先读后开），星标复用 StarButton；
 *  中文摘要 summary_zh 默认收起（clamp-2）可展开全文，空摘要不渲染。 */
import { useState } from "react";
import type { Item } from "../../../../api/types";
import { StarButton } from "../../../personal/StarButton";
import { useItemActions } from "../../useItemActions";
import { extraStr, mdDate, paycatColor } from "./shared";

function Row({ slug, item }: { slug: string; item: Item }) {
  const [open, setOpen] = useState(false);
  const { openExternal } = useItemActions(slug);
  const dl = extraStr(item.extra, "deadline");
  const eff = extraStr(item.extra, "effective_date");
  const stars = item.importance ?? 0;
  return (
    <article
      key={item.id}
      data-read={item.read_at ? "true" : undefined}
      className={`grid min-w-0 grid-cols-1 gap-2 border-b border-surface/50 py-2.5 last:border-b-0 desk:grid-cols-[minmax(0,1fr)_116px_68px] desk:items-center ${item.read_at ? "opacity-55" : ""}`}
    >
      <div className="min-w-0">
        <h3 className="line-clamp-2 text-[14.5px] leading-snug font-bold">
          <a
            href={item.url}
            target="_blank"
            rel="noopener"
            onClick={(e) => openExternal(e, item, item.url)}
          >
            {stars >= 5 && (
              <span className="mr-1.5 rounded bg-teal-bright/12 px-1.5 py-px text-[11px] text-teal-ink">
                必读
              </span>
            )}
            {item.title}
          </a>
        </h3>
        {item.summary_zh && (
          <>
            <p
              className={`mt-1 text-[12.5px] leading-relaxed text-sub ${open ? "" : "line-clamp-2"}`}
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
        <p className="num mt-1 flex min-w-0 items-center gap-1.5 truncate text-xs text-sub">
          <i
            className="h-2 w-2 shrink-0 rounded-[2.5px]"
            style={{ backgroundColor: paycatColor(item.category) }}
          />
          {item.category} · {item.source ?? "未知来源"} · {mdDate(item.published_at)}
          {dl && ` · 截止 ${mdDate(dl)}`}
          {eff && ` · ${mdDate(eff)} 施行`}
        </p>
      </div>
      <span
        className="num text-xs tracking-[.2em] text-star"
        aria-label={`重要度 ${stars}`}
      >
        ★{stars}
      </span>
      <span className="flex items-center justify-end gap-1">
        <StarButton slug={slug} item={item} />
        <a
          href={item.url}
          target="_blank"
          rel="noopener"
          onClick={(e) => openExternal(e, item, item.url)}
          className="text-[11.5px] font-semibold text-teal-ink"
        >
          原文 ↗
        </a>
      </span>
    </article>
  );
}

export function FeedRows({
  slug,
  items,
  total,
  pending,
  error,
}: {
  slug: string;
  items: Item[];
  total?: number;
  pending?: boolean;
  error?: boolean;
}) {
  return (
    <section aria-label="信息流" className="glass min-w-0 p-4">
      <div className="flex items-center gap-2">
        <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">信息流 · 热度序</h2>
        {total !== undefined && (
          <span className="num ml-auto text-[11px] font-semibold text-teal-ink">
            全部 {total} 条
          </span>
        )}
      </div>
      {pending && <p className="py-6 text-center text-sm text-sub">加载中…</p>}
      {error && <p className="py-6 text-center text-sm text-sub">列表加载失败，请稍后刷新</p>}
      {!pending && !error && items.length === 0 && (
        <p className="py-6 text-center text-sm text-sub">当前筛选条件下没有内容</p>
      )}
      <div className="flex flex-col">
        {items.map((item) => (
          <Row key={item.id} slug={slug} item={item} />
        ))}
      </div>
      {total !== undefined && total > 1000 && (
        <p className="pt-2.5 text-[11.5px] text-faint">仅显示前 1000 条</p>
      )}
    </section>
  );
}
