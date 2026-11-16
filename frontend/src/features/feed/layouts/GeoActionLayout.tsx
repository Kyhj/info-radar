/** geo 地缘行动风布局（v2.3 M4，效果图 F 基准 + 细化 §1.6）：简报头/行动 tiles/
 *  升温/辖区条/分类 chips/筛选浮层/倒计时/分组面板/右栏。取数全部布局内自治（B4）。
 *  颜色一律走 M2 令牌 + pcat/geo 状态令牌（双主题直出，无布局内硬编码色）。
 *  region 分组键 → API：单/多码组统一直传 region=<组键>（hotfix 2026-10-30：后端
 *  REGION_GROUP_CODES 展开成 region__in，items/counts 服务端联动过滤）；主列表缺省
 *  h=168 近 7 天与辖区 chips（region_stats 近 7 天）同窗；page_size=100 单页 + 超量补拉
 *  剩余页（2026-11-16：单页截断曾致低热度组面板缺失）。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../api/client";
import type { Counts, ItemsPage, SourceRef, Stats } from "../../../api/types";
import { toQuery } from "../../../lib/filters";
import { useOverview } from "../StatStrip";
import type { LayoutProps } from "./index";
import { ActionTiles } from "./geo/ActionTiles";
import { CatChips } from "./geo/CatChips";
import { CountdownBlock, useDeadlineItems } from "./geo/CountdownBlock";
import { FilterPopover } from "./geo/FilterPopover";
import { GeoRail, regionHint, useMustRead, useUpcomingEff } from "./geo/GeoRail";
import { HotStrip } from "./geo/HotStrip";
import { LedeHeader } from "./geo/LedeHeader";
import { RegionBar } from "./geo/RegionBar";
import { RegionPanels } from "./geo/RegionPanels";
import { daysUntil, groupOf } from "./geo/shared";

export function GeoActionLayout({ slug, filters, onChange }: LayoutProps) {
  // page 不透传：geo 无 Pager（页码恒 1），陈旧 page 参数不应截取列表（review-5）。
  // 缺省 h=168（近 7 天）与辖区 chips 同窗——旧缺省 24h 曾致「中东 1」选中即空态
  // （doc/hotfix/hotfix-20261030-policy地区筛选.md）；page_size=100 单页 + 补拉剩余页。
  const itemsFilters = { ...filters, h: filters.h ?? "168", page: undefined, page_size: 100 };
  const itemsQ = useQuery({
    queryKey: ["items", slug, itemsFilters],
    queryFn: async () => {
      const url = (page?: number) =>
        `/api/ui/${slug}/items${toQuery(page ? { ...itemsFilters, page } : itemsFilters)}`;
      const first = await apiFetch<ItemsPage>(url());
      // 热度序单页截断会丢低热度组面板（2026-11-16：全部视图日韩·澳缺块、chip 却有 1）——
      // 按响应 total/page_size 补拉剩余页后拼接。
      // ponytail: >10 页（千条，h=all 极端量级）不再补拉、仍可能缺组——量级上来换每组 top-N 端点
      const pages = Math.min(Math.ceil(first.total / (first.page_size || 1)), 10);
      if (pages <= 1) return first;
      const rest = await Promise.all(
        Array.from({ length: pages - 1 }, (_, i) => apiFetch<ItemsPage>(url(i + 2))));
      return { ...first, items: [...first.items, ...rest.flatMap((r) => r.items)] };
    },
    enabled: !filters.q,
  });
  const sourcesQ = useQuery({
    queryKey: ["sources", slug],
    queryFn: () => apiFetch<SourceRef[]>(`/api/ui/${slug}/sources`),
  });
  const statsQ = useQuery({
    queryKey: ["stats", slug],
    queryFn: () => apiFetch<Stats>(`/api/ui/${slug}/stats`),
  });
  const overviewQ = useOverview(slug);
  const countFilters = { ...itemsFilters, category: undefined, page_size: undefined };
  const countsQ = useQuery({
    queryKey: ["counts", slug, countFilters],
    queryFn: () => apiFetch<Counts>(`/api/ui/${slug}/counts${toQuery(countFilters)}`),
  });
  const unreadFilters = { ...countFilters, unread: true as const };
  const unreadQ = useQuery({
    queryKey: ["counts", slug, unreadFilters],
    queryFn: () => apiFetch<Counts>(`/api/ui/${slug}/counts${toQuery(unreadFilters)}`),
  });

  // 专区取数（tiles 数字与区块同源）
  const { rows: ddRows } = useDeadlineItems(slug);
  const mustQ = useMustRead(slug);
  const { rows: effRows } = useUpcomingEff(slug);
  const mustRows = mustQ.data?.items ?? [];

  const stats = statsQ.data;
  const groupCounts: Record<string, number> = {};
  let weekTotal = 0;
  for (const r of stats?.regions ?? []) {
    weekTotal += r.n;
    const k = groupOf(r.region).key;
    groupCounts[k] = (groupCounts[k] ?? 0) + r.n;
  }
  const nd = stats?.nearest_deadline ?? null;
  const items = itemsQ.data?.items ?? [];

  return (
    <>
      <LedeHeader
        captured={overviewQ.data?.captured}
        hot={stats?.regions ?? []}
        nearest={nd}
        sources={sourcesQ.data?.length ?? 0}
      />
      <div className="mt-3.5">
        <ActionTiles
          dd={{ count: ddRows.length, nearest: nd ? { date: nd.date } : null, days: nd ? daysUntil(nd.date) : null }}
          eff={{ count: effRows.length, nearest: effRows[0]?.eff ?? null }}
          must={{ count: mustRows.length, hint: regionHint(mustRows) }}
          unread={{ n: unreadQ.data?.total ?? null, captured: overviewQ.data?.captured }}
        />
      </div>
      <div className="mt-3.5 flex flex-col gap-2.5">
        {(stats?.regions ?? []).some((r) => r.n > r.prev_n) && (
          <HotStrip regions={stats?.regions ?? []} />
        )}
        <RegionBar
          counts={groupCounts}
          total={weekTotal}
          active={filters.region}
          onPick={(key) => onChange({ region: key })}
        />
        <div className="flex flex-wrap items-center gap-2">
          <CatChips
            categories={countsQ.data?.categories ?? []}
            active={filters.category}
            onPick={(name) => onChange({ category: name })}
          />
          <FilterPopover
            sources={sourcesQ.data ?? []}
            filters={filters}
            onChange={(patch) => onChange(patch)}
          />
        </div>
      </div>
      <div className="mt-4 grid items-start gap-4 rail:grid-cols-[minmax(0,1fr)_336px]">
        <main className="flex min-w-0 flex-col gap-3.5">
          <CountdownBlock slug={slug} />
          {itemsQ.isPending && <p className="glass px-4 py-6 text-center text-sm text-sub">加载中…</p>}
          {itemsQ.isError && (
            <p className="glass px-4 py-6 text-center text-sm text-sub">列表加载失败，请稍后刷新</p>
          )}
          {!itemsQ.isPending && !itemsQ.isError && (
            <>
              {/* key=组键：切组强制重挂载——RegionPanels 的展开态以挂载时 groupFilter
                  初始化（选组默认展开），不重挂载则「全部」视图切组后面板仍是收起态 */}
              <RegionPanels key={filters.region ?? "all"} items={items} slug={slug} groupFilter={filters.region} />
              {items.length === 0 && (
                <p className="glass px-4 py-8 text-center text-sm text-sub">当前筛选条件下没有内容</p>
              )}
            </>
          )}
        </main>
        <GeoRail slug={slug} stats={stats} />
      </div>
    </>
  );
}
