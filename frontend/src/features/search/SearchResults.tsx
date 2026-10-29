/** 搜索结果视图（N 原型 view-search；P2-T1）：结果内分类 chips + 近 7/30 天/全部 seg +
 *  「q」的搜索结果 toolbar + 高亮卡片流 + 503 横幅 + 空态 + 分页。
 *  chips 无计数徽标（search 无 counts 数据源，不为徽标加端点——台账 P2-T1 ruling）。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { SearchPage } from "../../api/types";
import type { Filters } from "../../lib/filters";
import { ItemCard } from "../feed/ItemCard";
import { EmptyState } from "../feed/EmptyState";
import { Pager } from "../feed/Pager";

const DAYS_SEG = [
  [7, "近 7 天"],
  [30, "近 30 天"],
  [9999, "全部"],
] as const;

export function SearchResults({
  slug,
  filters,
  categories,
  onChange,
}: {
  slug: string;
  filters: Filters;
  categories: { name: string }[];
  onChange: (patch: Partial<Filters>, resetPage?: boolean) => void;
}) {
  const q = filters.q ?? "";
  const days = filters.days ?? 30;
  const page = filters.page ?? 1;
  const searchQ = useQuery({
    queryKey: ["search", slug, q, filters.days ?? null, filters.category ?? null, page],
    // 请求侧显式带 days（days=30 是 URL 缺省不落参，但缺了会被后端镜像成 24h——库冷时即空）
    queryFn: () => {
      const p = new URLSearchParams({ q, days: String(days) });
      if (filters.category) p.set("category", filters.category);
      if (page > 1) p.set("page", String(page));
      return apiFetch<SearchPage>(`/api/ui/${slug}/search?${p.toString()}`);
    },
    enabled: !!q,
    retry: false, // 503 直接出横幅，不重试
  });
  const data = searchQ.data;

  return (
    <div className="flex flex-wrap items-center gap-2 pt-3.5" role="group" aria-label="结果内筛选">
      <span className="mr-0.5 text-xs text-sub">结果内</span>
      {categories.map((c) => {
        const on = filters.category === c.name;
        return (
          <button
            key={c.name}
            aria-pressed={on}
            className={`rounded-full border px-3 py-1 text-[13px] ${
              on ? "border-teal-bright/60 bg-surface-strong font-bold text-ink" : "border-surface/55 bg-surface/38 text-sub hover:text-ink"
            }`}
            onClick={() => onChange({ category: on ? undefined : c.name })}
          >
            {c.name}
          </button>
        );
      })}
      <span className="flex-1" />
      <div className="inline-flex overflow-hidden rounded-[10px]" role="group" aria-label="时间范围">
        {DAYS_SEG.map(([v, label], i) => (
          <button
            key={v}
            aria-pressed={days === v}
            className={`px-3 py-1 text-[13px] ${days === v ? "bg-surface-strong font-bold text-ink" : "text-sub hover:text-ink"} ${i > 0 ? "border-l border-surface/70" : ""}`}
            onClick={() => onChange({ days: v })}
          >
            {label}
          </button>
        ))}
      </div>

      {searchQ.isError && (searchQ.error as { code?: number }).code === 5000 ? (
        <div className="mt-4 w-full rounded-xl border border-amber-300/60 bg-amber-50/80 px-4 py-3 text-sm text-amber-800 dark:border-amber-700/50 dark:bg-amber-950/50 dark:text-amber-300">
          搜索暂不可用，请稍后再试
        </div>
      ) : (
        <>
          <div className="glass mt-4 flex w-full flex-wrap items-center gap-3.5 px-4 py-2.5">
            <span className="text-sm text-sub">
              「<b className="text-ink">{q}</b>」的搜索结果
            </span>
            <span className="ml-auto text-xs text-sub">
              找到 <b className="text-ink num">{data?.total ?? 0}</b> 条
            </span>
          </div>
          <ol className="mt-3.5 flex list-none flex-col gap-3.5 p-0">
            {searchQ.isPending && <li className="pt-8 text-center text-sm text-sub">加载中…</li>}
            {data?.items.length === 0 && <EmptyState q={q} />}
            {data?.items.map((it) => (
              <ItemCard
                key={it.id}
                item={it}
                slug={slug}
                hlTitle={it.highlight.title ?? undefined}
                hlSummary={it.highlight.summary_zh ?? undefined}
              />
            ))}
          </ol>
          <div className="text-center">
            <Pager
              page={page}
              pages={data ? Math.max(Math.ceil(data.total / 20), 1) : 1}
              onChange={(p) => onChange({ page: p }, false)} // 翻页显式保页（终审 #1）
            />
          </div>
        </>
      )}
    </div>
  );
}
