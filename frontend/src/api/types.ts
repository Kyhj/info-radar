/** 与 ninja Schema 对齐的 TS 类型（注释锚 apps/api/api.py；不引 codegen）。
 *  外部组 ItemOut 不含 starred/read_at；Ui* 为公开组扩展（api.py UiItemOut）。 */

export interface Envelope<T> {
  code: number;
  message: string;
  data: T;
}

export interface SectionRef {
  slug: string;
  name: string;
  /** 前端布局注册名（v2.3）；旧后端缺省 = default */
  layout?: string;
}

export interface Item {
  id: number;
  title: string;
  hook: string;
  summary_zh: string;
  category: string;
  importance: number | null;
  heat_score: number | null;
  published_at: string;
  url: string;
  source: string | null;
  starred: boolean;
  read_at: string | null;
  /** LLM 抽取字段（v2.3 M3 起列表返回；policy 六字段/AI 四字段，按版块 schema 裁剪）。 */
  extra?: Record<string, unknown>;
}

export interface ItemDetail extends Item {
  content_snip: string;
  extra: Record<string, unknown>;
  entities: Record<string, unknown>;
}

export interface ItemsPage {
  total: number;
  page: number;
  page_size: number;
  items: Item[];
}

export interface SearchHit extends Item {
  highlight: { title?: string | null; summary_zh?: string | null };
}

export interface SearchPage {
  total: number;
  page: number;
  items: SearchHit[];
}

export interface Overview {
  captured: number;
  merged: number;
  kept: number;
  sources: number;
}

/** v2.5 M1 端点行形状（注释锚 apps/api/api.py：ui_trend/ui_sources_health）。
 *  两端点 data 均为裸数组（后端测试已锚定），Trend 即 TrendDay[]，勿再包对象。 */
export interface TrendDay {
  date: string;
  captured: number;
  merged: number;
  kept: number;
}

export type Trend = TrendDay[];

export type SourceHealthStatus = "ok" | "failing" | "disabled";

export interface SourceHealth {
  id: number;
  name: string;
  status: SourceHealthStatus;
  last_run_at: string | null;
  note: string | null;
  today_count: number;
}

export interface CategoryCount {
  name: string;
  n: number;
}

export interface Counts {
  total: number;
  categories: CategoryCount[];
  /** 重要度直方图 5→1 zero-fill（P2-T2；右栏分布条）。 */
  importance: { star: number; n: number }[];
}

export interface SourceRef {
  id: number;
  name: string;
}

/** geo 布局 stats 端点（M3-T5）：regions 近 7 天窗口（只列本周有值辖区，n 降序）+
 *  nearest_deadline（北京日）；today_new 不在此（M3 裁决：从 overview 取）。 */
export interface RegionStat {
  region: string;
  n: number;
  prev_n: number;
}

export interface Stats {
  regions: RegionStat[];
  nearest_deadline: { date: string; title: string } | null;
}
