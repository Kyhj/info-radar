/** geo 地缘行动风布局（v2.3 M4，效果图 F 基准 + 细化 §1.6）：简报头/行动 tiles/
 *  升温/辖区条/分类 chips/筛选浮层/倒计时/分组面板/右栏。取数全部布局内自治（B4）。
 *  颜色一律走 M2 令牌 + pcat/geo 状态令牌（双主题直出，无布局内硬编码色）。
 *  region 分组键 → API：单码组（CN/US/EU）直传 region=<码>（服务端过滤 + counts 联动，
 *  TC-M4-03/06）；多码组（AF/SEA/ME/OTHER）不传，客户端按组成员码过滤（台账裁决：
 *  counts 端点无多码过滤，chips 计数为全域值，v2.4 后端扩多值再联动）。 */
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
import { daysUntil, extraStr, GEO_GROUPS, groupOf } from "./geo/shared";

export function GeoActionLayout({ slug, filters, onChange }: LayoutProps) {
  const sel = filters.region ? GEO_GROUPS.find((g) => g.key === filters.region) : undefined;
  const apiRegion = sel && !sel.codes ? sel.key : undefined; // 单码组才传 API
  // page 不透传：geo 无 Pager（页码恒 1），陈旧 page 参数不应截取列表（review-5）
  const itemsFilters = { ...filters, region: apiRegion, page: undefined };
  const itemsQ = useQuery({
    queryKey: ["items", slug, itemsFilters],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items${toQuery(itemsFilters)}`),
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
  const countFilters = { ...filters, category: undefined, page: undefined, region: apiRegion };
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
  const shown = filters.region
    ? items.filter((it) => groupOf(extraStr(it.extra, "region")).key === filters.region)
    : items;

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
              <RegionPanels items={shown} slug={slug} groupFilter={filters.region} />
              {shown.length === 0 && (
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
