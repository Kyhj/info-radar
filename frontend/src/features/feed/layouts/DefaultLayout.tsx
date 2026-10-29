/** 默认信息流布局（M1-T2 自 FeedPage 原样抽取，视觉零变化）。
 *  三只 useQuery 布局内自治（细化 §1.3 B4）：布局要什么数据自己拿，壳不预设。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../api/client";
import type { Counts, ItemsPage, SourceRef } from "../../../api/types";
import { toQuery } from "../../../lib/filters";
import { FeedBar } from "../FeedBar";
import { FilterRail } from "../FilterRail";
import { ItemCard } from "../ItemCard";
import { Pager } from "../Pager";
import { EmptyState } from "../EmptyState";
import { StatStrip } from "../StatStrip";
import { RightRail } from "../../overview/RightRail";
import type { LayoutProps } from "./index";

export function DefaultLayout({ slug, filters, onChange }: LayoutProps) {
  // region 是 geo 布局专属参数（URL 陈旧值不进本布局请求，多码键会 400；M4 review-3）
  const itemsFilters = { ...filters, region: undefined };
  const itemsQ = useQuery({
    queryKey: ["items", slug, itemsFilters],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items${toQuery(itemsFilters)}`),
    enabled: !filters.q, // 搜索态由 search 端点供数，items 不发空跑请求
  });
  const sourcesQ = useQuery({
    queryKey: ["sources", slug],
    queryFn: () => apiFetch<SourceRef[]>(`/api/ui/${slug}/sources`),
  });
  const countFilters = { ...filters, category: undefined, page: undefined, region: undefined };
  const countsQ = useQuery({
    queryKey: ["counts", slug, countFilters],
    queryFn: () => apiFetch<Counts>(`/api/ui/${slug}/counts${toQuery(countFilters)}`),
  });

  const data = itemsQ.data;
  const pages = data ? Math.max(Math.ceil(data.total / data.page_size), 1) : 1;

  return (
    <>
      <FilterRail
        categories={countsQ.data?.categories ?? []}
        sources={sourcesQ.data ?? []}
        filters={filters}
        onChange={(patch) => onChange(patch)}
      />
      {/* 统计条收进主列（owner 2026-10-20）：全宽时瓦片 4 右缘与右栏左缘形成三条近乎
          重合又不共线的竖线；入主列后主列全部元素共边、右栏独立成列。
          右列 336 与 TopBar 收缩态 pill 同宽（M2 定案 #10 主题按钮加入后 300→336）。 */}
      <div className="mt-4 grid items-start gap-4 rail:grid-cols-[minmax(0,1fr)_336px]">
        <main className="flex min-w-0 flex-col gap-3.5">
          <StatStrip slug={slug} />
          <FeedBar
            order={filters.order ?? "heat"}
            minImportance={filters.min_importance ?? null}
            starred={!!filters.starred}
            unread={!!filters.unread}
            total={data?.total ?? 0}
            onChange={(patch) => onChange(patch)}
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
              onChange={(p) => onChange({ page: p }, false)}
            />
          </div>
        </main>
        <RightRail slug={slug} counts={countsQ.data} />
      </div>
    </>
  );
}
