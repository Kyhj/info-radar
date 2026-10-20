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
