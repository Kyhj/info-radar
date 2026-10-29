/** 收藏页（N 原型 view-fav，P2-T4）：收藏夹 chips（计数同锁 starred）+ 最近收藏/原热度 seg
 *  + ★ 共 N 条收藏 toolbar + 卡片流。starred=1 锁定复用信息流数据通路。
 *  Ruling：最近收藏=order time（零迁移约束无 starred_at 字段；发布时间序近似）。 */
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { apiFetch } from "../../api/client";
import type { Counts, ItemsPage } from "../../api/types";
import { toQuery, type Filters } from "../../lib/filters";
import { useFilters } from "../../lib/useFilters";
import { ItemCard } from "../feed/ItemCard";
import { Pager } from "../feed/Pager";
import { TopBar } from "../feed/TopBar";

export function FavoritesPage() {
  const { slug = "" } = useParams();
  const { filters, set } = useFilters();
  // 收藏页缺省全量（收藏不因 24h 窗口消失）+ 缺省最近收藏序（终审 #2：必须显式
  // 出参 order=time，否则后端默认 heat 与 seg 显示不一致；URL 显式 h/d/order 尊重）
  const locked: Filters = {
    ...filters,
    starred: true,
    h: filters.h ?? (filters.d ? undefined : "all"),
    order: filters.order ?? "time",
  };

  const itemsQ = useQuery({
    queryKey: ["items", slug, locked],
    queryFn: () => apiFetch<ItemsPage>(`/api/ui/${slug}/items${toQuery(locked)}`),
  });
  const countFilters = { ...locked, category: undefined, page: undefined };
  const countsQ = useQuery({
    queryKey: ["counts", slug, countFilters],
    queryFn: () => apiFetch<Counts>(`/api/ui/${slug}/counts${toQuery(countFilters)}`),
  });

  const order = filters.order ?? "time";
  const data = itemsQ.data;
  const pages = data ? Math.max(Math.ceil(data.total / data.page_size), 1) : 1;

  return (
    <div className="mx-auto max-w-[1180px] px-6 pb-24 stack:px-3.5">
      <TopBar />
      <div
        className="flex flex-wrap items-center gap-2 pt-3.5"
        role="group"
        aria-label="收藏夹筛选"
      >
        <span className="mr-0.5 text-xs text-sub">收藏夹</span>
        {(countsQ.data?.categories ?? []).map((c) => {
          const on = filters.category === c.name;
          return (
            <button
              key={c.name}
              aria-pressed={on}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] ${
                on
                  ? "border-teal-bright/60 bg-surface-strong font-bold text-ink"
                  : "border-surface/55 bg-surface/38 text-sub hover:text-ink"
              }`}
              onClick={() => set({ category: on ? undefined : c.name })}
            >
              {c.name}
              <span className="num text-[11px] opacity-70">{c.n}</span>
            </button>
          );
        })}
        <span className="flex-1" />
        <div className="inline-flex overflow-hidden rounded-[10px]" role="group" aria-label="收藏排序">
          {([["time", "最近收藏"], ["heat", "原热度"]] as const).map(([v, label], i) => (
            <button
              key={v}
              aria-pressed={order === v}
              className={`px-3 py-1 text-[13px] ${order === v ? "bg-surface-strong font-bold text-ink" : "text-sub hover:text-ink"} ${i > 0 ? "border-l border-surface/70" : ""}`}
              onClick={() => set({ order: v })}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4">
        <div className="glass flex flex-wrap items-center gap-3.5 px-4 py-2.5">
          <span className="text-sm text-sub">
            ★ 共 <b className="text-ink num">{data?.total ?? 0}</b> 条收藏
          </span>
          <span className="ml-auto text-xs text-faint">跨设备同步 · 需登录</span>
        </div>
        <ol className="mt-3.5 flex list-none flex-col gap-3.5 p-0">
          {itemsQ.isPending && <li className="pt-8 text-center text-sm text-sub">加载中…</li>}
          {itemsQ.isError && (
            <li className="pt-8 text-center text-sm text-sub">列表加载失败，请稍后刷新</li>
          )}
          {data?.items.length === 0 && (
            <li className="pt-8 text-center text-sm text-faint">
              还没有收藏，去 AI 情报点亮 ☆ 吧
            </li>
          )}
          {data?.items.map((it) => <ItemCard key={it.id} item={it} slug={slug} />)}
        </ol>
        <div className="text-center">
          <Pager
            page={filters.page ?? 1}
            pages={pages}
            onChange={(p) => set({ page: p }, false)}
          />
        </div>
      </div>
    </div>
  );
}
