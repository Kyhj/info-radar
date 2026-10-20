/** 筛选/分页/搜索态 = URL 参数（细化 §1.3 状态分治）：读取 location.search 解析，
 *  写回时合并 patch（page 默认归 1，翻页显式传 resetPage=false）。 */
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import { parseFilters, toQuery, type Filters } from "./filters";

export function useFilters(): {
  filters: Filters;
  set: (patch: Partial<Filters>, resetPage?: boolean) => void;
} {
  const [params, setParams] = useSearchParams();
  const filters = parseFilters(params);
  const set = useCallback(
    (patch: Partial<Filters>, resetPage = true) => {
      const next: Filters = { ...parseFilters(params), ...patch };
      if (resetPage) delete next.page;
      setParams(toQuery(next), { replace: false });
    },
    [params, setParams],
  );
  return { filters, set };
}
