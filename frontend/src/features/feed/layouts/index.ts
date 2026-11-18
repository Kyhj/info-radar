/** 布局注册表（v2.3 M1-T2，细化 §1.2）：版块 → 布局可配置。
 *  FeedPage 只认 LayoutProps 契约做分发，不认识任何具体布局（DIP）；
 *  新布局 = 新组件文件 + 注册表一行（OCP）。 */
import type { FC } from "react";
import type { Filters } from "../../../lib/filters";
import { DefaultLayout } from "./DefaultLayout";
import { GeoActionLayout } from "./GeoActionLayout";
import { ProDashboardLayout } from "./ProDashboardLayout";

export interface LayoutProps {
  slug: string;
  filters: Filters;
  onChange: (patch: Partial<Filters>, resetPage?: boolean) => void;
}

// ponytail: 注册表值为 FC（布局间无共享状态）；v2.4 出现「布局带配置」再升级为 {component, props}
export const LAYOUTS: Record<string, FC<LayoutProps>> = {
  default: DefaultLayout,
  geo_action: GeoActionLayout,
  pro_dashboard: ProDashboardLayout,
};

/** 版块布局名 → 布局组件。未注册值（yaml 手误等）warn + 回退 default 不白屏；
 *  缺省/旧后端无 layout 字段静默走 default。 */
export function resolveLayout(name: string | undefined): FC<LayoutProps> {
  const layout = name ? LAYOUTS[name] : undefined;
  if (!layout) {
    if (name) console.warn(`[layout] 未注册布局 "${name}"，回退 default`);
    return DefaultLayout;
  }
  return layout;
}
