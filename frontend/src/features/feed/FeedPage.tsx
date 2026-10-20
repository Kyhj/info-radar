/** 信息流页（P1-T3，N 定稿原型信息流视图）：topbar/搜索行/chips 行/统计横条占位/
 *  工具行/卡片流/分页/空态/URL 参数态/右栏占位。统计与右栏真数 P2-T2 接。 */
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { Counts, ItemsPage, SourceRef } from "../../api/types";
import { toQuery } from "../../lib/filters";
import { useFilters } from "../../lib/useFilters";
import { FilterRail } from "./FilterRail";
import { FeedBar } from "./FeedBar";
import { ItemCard } from "./ItemCard";
import { Pager } from "./Pager";
import { EmptyState } from "./EmptyState";
import { TopBar } from "./TopBar";
import { StatStrip } from "./StatStrip";
import { SearchResults } from "../search/SearchResults";
import { RightRail } from "../overview/RightRail";

export function FeedPage() {
  const { slug = "" } = useParams();
  const { filters, set } = useFilters();

  const itemsQ = useQuery({
    queryKey: ["items", slug, filters],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items${toQuery(filters)}`),
    enabled: !filters.q, // 搜索态由 search 端点供数，items 不发空跑请求
  });
  const sourcesQ = useQuery({
    queryKey: ["sources", slug],
    queryFn: () => apiFetch<SourceRef[]>(`/api/ui/${slug}/sources`),
  });
  const countFilters = { ...filters, category: undefined, page: undefined };
  const countsQ = useQuery({
    queryKey: ["counts", slug, countFilters],
    queryFn: () => apiFetch<Counts>(`/api/ui/${slug}/counts${toQuery(countFilters)}`),
  });

  const data = itemsQ.data;
  const pages = data ? Math.max(Math.ceil(data.total / data.page_size), 1) : 1;

  return (
    <div className="mx-auto max-w-[1180px] px-6 pb-24 stack:px-3.5">
      {/* 搜索收进 topbar（owner 2026-10-20）：默认图标，点击/Ctrl-K 展开；结果视图仍整页替换 */}
      <TopBar q={filters.q} onSearch={(v) => set({ q: v || undefined })} />
      {filters.q ? (
        // 搜索态（细化澄清 #1）：/s/:slug?q=… 同路由，结果视图替换信息流主体
        <SearchResults
          slug={slug}
          filters={filters}
          categories={countsQ.data?.categories ?? []}
          onChange={set}
        />
      ) : (
        <>
          <FilterRail
            categories={countsQ.data?.categories ?? []}
            sources={sourcesQ.data ?? []}
            filters={filters}
            onChange={(patch) => set(patch)}
          />
          {/* 统计条收进主列（owner 2026-10-20）：全宽时瓦片 4 右缘与右栏左缘形成三条近乎
              重合又不共线的竖线；入主列后主列全部元素共边、右栏独立成列。 */}
          <div className="mt-4 grid items-start gap-4 rail:grid-cols-[minmax(0,1fr)_300px]">
            <main className="flex min-w-0 flex-col gap-3.5">
              <StatStrip slug={slug} />
              <FeedBar
                order={filters.order ?? "heat"}
                minImportance={filters.min_importance ?? null}
                starred={!!filters.starred}
                unread={!!filters.unread}
                total={data?.total ?? 0}
                onChange={(patch) => set(patch)}
              />
              <ol className="flex list-none flex-col gap-3.5 p-0">
                {itemsQ.isPending && (
                  <li className="pt-8 text-center text-sm text-sub">加载中…</li>
                )}
                {itemsQ.isError && (
                  <li className="pt-8 text-center text-sm text-sub">
                    列表加载失败，请稍后刷新
                  </li>
                )}
                {data?.items.length === 0 && <EmptyState q={filters.q} />}
                {data?.items.map((it) => <ItemCard key={it.id} item={it} slug={slug} />)}
              </ol>
              <div className="text-center">
                <Pager
                  page={filters.page ?? 1}
                  pages={pages}
                  onChange={(p) => set({ page: p }, false)}
                />
              </div>
            </main>
            <RightRail slug={slug} counts={countsQ.data} />
          </div>
        </>
      )}
    </div>
  );
}
