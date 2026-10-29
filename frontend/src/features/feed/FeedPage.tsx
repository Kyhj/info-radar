/** 信息流页壳（v2.3 M1-T2 瘦身）：TopBar + 搜索态分发 + 布局分发。
 *  版块布局由 /api/ui/sections 的 layout 字段决定（与 HomeRedirect 同 cache key 不双发）；
 *  内容区在 features/feed/layouts/（DefaultLayout 等），壳只认 LayoutProps 契约。 */
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { Counts, SectionRef } from "../../api/types";
import { toQuery } from "../../lib/filters";
import { useFilters } from "../../lib/useFilters";
import { TopBar } from "./TopBar";
import { SearchResults } from "../search/SearchResults";
import { resolveLayout } from "./layouts";

export function FeedPage() {
  const { slug = "" } = useParams();
  const { filters, set } = useFilters();

  const sectionsQ = useQuery({
    queryKey: ["sections"],
    queryFn: () => apiFetch<SectionRef[]>("/api/ui/sections"),
  });
  // 搜索态自取 counts（SearchResults 的分类 chips）；默认态由布局自治取数——
  // 与 DefaultLayout 内同 cache key，react-query 去重不双发。
  // region 是 geo 布局专属参数：搜索结果不按辖区过滤，且多码分组键（AF 等）后端
  // region 枚举不认会 400——这里剥掉（v2.3 M4 review-3）
  const countFilters = { ...filters, category: undefined, page: undefined, region: undefined };
  const countsQ = useQuery({
    queryKey: ["counts", slug, countFilters],
    queryFn: () => apiFetch<Counts>(`/api/ui/${slug}/counts${toQuery(countFilters)}`),
    enabled: !!filters.q,
  });

  const section = sectionsQ.data?.find((s) => s.slug === slug);
  // resolveLayout 返回注册表里的既有组件引用（非 render 中新建组件），
  // static-components 规则对下方 <Layout/> 用法误报
  const Layout = resolveLayout(section?.layout);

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
        // eslint-disable-next-line react-hooks/static-components -- 注册表既有组件引用，非新建
        <Layout slug={slug} filters={filters} onChange={set} />
      )}
    </div>
  );
}
