/** v2.5 M2 专业看板（d18）：取数全部布局内自治，子组件只消费 props。
 *  时间窗仅 24/72/all；无 Pager，page_size=100 并按 total 补拉（封顶 10 页）。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../api/client";
import type { Counts, ItemsPage, SourceHealth, Trend } from "../../../api/types";
import { toQuery, type Filters, type TimeWindow } from "../../../lib/filters";
import { useOverview } from "../StatStrip";
import type { LayoutProps } from "./index";
import { CatBars } from "./pro/CatBars";
import { DeadlineCal } from "./pro/DeadlineCal";
import { ExclusionNote } from "./pro/ExclusionNote";
import { FeedRows } from "./pro/FeedRows";
import { DateBento } from "./pro/DateBento";
import { KpiRow } from "./pro/KpiRow";
import { MustBento } from "./pro/MustBento";
import { PageHeader } from "./pro/PageHeader";
import { SourceHealthBlock } from "./pro/SourceHealth";
import { TrendBars } from "./pro/TrendBars";
import { isoDay } from "./pro/shared";

type ProFilters = LayoutProps["filters"];
type CountsFilters = Pick<ProFilters, "h" | "d"> & Partial<Pick<ProFilters, "unread">>;

function withParam(url: string, key: string, value: string): string {
  return `${url}${url.includes("?") ? "&" : "?"}${key}=${value}`;
}

function proWindow(filters: ProFilters): TimeWindow {
  return filters.h === "72" || filters.h === "all" ? filters.h : "24";
}

function countsUrl(slug: string, filters: CountsFilters, extra?: Record<string, string>): string {
  let url = `/api/ui/${slug}/counts${toQuery(filters)}`;
  for (const [key, value] of Object.entries(extra ?? {})) url = withParam(url, key, value);
  return url;
}

function proItemsFilters(filters: Filters) {
  return {
    ...filters,
    h: proWindow(filters),
    d: undefined,
    page: undefined,
    region: undefined,
    q: undefined,
    order: filters.order ?? ("heat" as const),
    page_size: 100,
  };
}

export async function fetchProItems(slug: string, filters: Filters): Promise<ItemsPage> {
  const itemsFilters = proItemsFilters(filters);
  const url = (page?: number) =>
    `/api/ui/${slug}/items${toQuery(page ? { ...itemsFilters, page } : itemsFilters)}`;
  const first = await apiFetch<ItemsPage>(url());
  // ponytail：>10 页（千条）不补拉，量级上来换专用 top-N/分组端点。
  const pages = Math.min(Math.ceil(first.total / (first.page_size || 1)), 10);
  if (pages <= 1) return first;
  const rest = await Promise.all(
    Array.from({ length: pages - 1 }, (_, i) => apiFetch<ItemsPage>(url(i + 2))),
  );
  const all = [...first.items, ...rest.flatMap((r) => r.items)];
  // order=heat 并列时页边界可能重叠（e2e 实测 3 条）；按 id 去重保持首次出现顺序。
  const seen = new Set<number>();
  const items = all.filter((item) => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
  return { ...first, items };
}
export function ProDashboardLayout({ slug, filters, onChange }: LayoutProps) {
  const h = proWindow(filters);
  const itemsFilters = proItemsFilters(filters);
  const itemsQ = useQuery({
    queryKey: ["pro-items", slug, itemsFilters],
    queryFn: () => fetchProItems(slug, filters),
  });
  const baseCountFilters: CountsFilters = { h, d: undefined };

  const sameQ = useQuery({
    queryKey: ["pro-counts", slug, baseCountFilters],
    queryFn: () => apiFetch<Counts>(countsUrl(slug, baseCountFilters)),
  });
  const todayFilters = { ...baseCountFilters, h: undefined, d: isoDay(0) };
  const yesterdayFilters = { ...baseCountFilters, h: undefined, d: isoDay(-1) };
  const todayQ = useQuery({
    queryKey: ["pro-counts", slug, todayFilters],
    queryFn: () => apiFetch<Counts>(countsUrl(slug, todayFilters)),
  });
  const yesterdayQ = useQuery({
    queryKey: ["pro-counts", slug, yesterdayFilters],
    queryFn: () => apiFetch<Counts>(countsUrl(slug, yesterdayFilters)),
  });
  const unreadQ = useQuery({
    queryKey: ["pro-counts", slug, { ...baseCountFilters, unread: true as const }],
    queryFn: () => apiFetch<Counts>(countsUrl(slug, { ...baseCountFilters, unread: true })),
  });
  const mustUnreadQ = useQuery({
    queryKey: ["pro-counts", slug, { ...baseCountFilters, unread: true, minImportance: 5 }],
    queryFn: () =>
      apiFetch<Counts>(
        countsUrl(slug, { ...baseCountFilters, unread: true }, { min_importance: "5" }),
      ),
  });
  const includedTodayQ = useQuery({
    queryKey: ["pro-counts", slug, { ...todayFilters, includeIrrelevant: true }],
    queryFn: () => apiFetch<Counts>(countsUrl(slug, todayFilters, { include_irrelevant: "1" })),
  });
  const overviewQ = useOverview(slug);
  const healthQ = useQuery({
    queryKey: ["pro-health", slug],
    queryFn: () => apiFetch<SourceHealth[]>(`/api/ui/${slug}/sources/health`),
  });
  const trendQ = useQuery({
    queryKey: ["pro-trend", slug],
    queryFn: () => apiFetch<Trend>(`/api/ui/${slug}/trend?days=7`),
  });
  const mustQ = useQuery({
    queryKey: ["pro-must", slug],
    queryFn: () =>
      apiFetch<ItemsPage>(`/api/ui/${slug}/items?order=heat&min_importance=5&h=all&page_size=5`),
  });
  const deadlineQ = useQuery({
    queryKey: ["pro-deadline", slug],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items?order=deadline&h=all&page_size=4`),
  });
  const effectiveQ = useQuery({
    queryKey: ["pro-effective", slug],
    queryFn: () =>
      apiFetch<ItemsPage>(`/api/ui/${slug}/items?order=effective_date&h=all&page_size=3`),
  });

  return (
    <div className="mt-3.5 flex flex-col gap-3.5">
      <PageHeader h={h} onChange={(patch) => onChange(patch)} />
      <KpiRow
        overview={overviewQ.data}
        sameCounts={sameQ.data}
        today={todayQ.data}
        yesterday={yesterdayQ.data}
        unread={unreadQ.data}
        mustUnread={mustUnreadQ.data}
        health={healthQ.data}
      />
      <div className="grid grid-cols-1 items-stretch gap-3 desk:grid-cols-[repeat(12,minmax(0,1fr))]">
        <div className="grid min-w-0 desk:col-span-5">
          <MustBento slug={slug} items={mustQ.data?.items} pending={mustQ.isPending} />
        </div>
        <div className="grid min-w-0 desk:col-span-7">
          <CatBars
            today={todayQ.data}
            yesterday={yesterdayQ.data}
            active={filters.category}
            onPick={(category) => onChange({ category })}
          />
        </div>
        <div className="grid min-w-0 desk:col-span-4">
          <TrendBars trend={trendQ.data} />
        </div>
        <div className="grid min-w-0 desk:col-span-4">
          <SourceHealthBlock sources={healthQ.data} />
        </div>
        <div className="grid min-w-0 desk:col-span-4">
          <DateBento
            slug={slug}
            deadlineItems={deadlineQ.data?.items}
            effectiveItems={effectiveQ.data?.items}
          />
        </div>
      </div>
      <div className="grid grid-cols-1 items-start gap-3 desk:grid-cols-[repeat(12,minmax(0,1fr))] rail:grid-cols-[minmax(0,1fr)_336px]">
        <main className="min-w-0 desk:col-span-8 rail:col-span-1">
          <FeedRows
            slug={slug}
            items={itemsQ.data?.items ?? []}
            total={itemsQ.data?.total}
            pending={itemsQ.isPending}
            error={itemsQ.isError}
          />
        </main>
        <aside className="flex min-w-0 flex-col gap-3 desk:col-span-4 rail:sticky rail:top-[76px] rail:col-span-1">
          <DeadlineCal
            slug={slug}
            deadlineItems={deadlineQ.data?.items}
            effectiveItems={effectiveQ.data?.items}
          />
          <ExclusionNote included={includedTodayQ.data} base={todayQ.data} />
        </aside>
      </div>
    </div>
  );
}
