/** 行情排除线：include_irrelevant 与默认 counts 的 total 差；冷启动/未就绪显 —。 */
import type { Counts } from "../../../../api/types";

export function ExclusionNote({ included, base }: { included?: Counts; base?: Counts }) {
  const n =
    included?.total !== undefined && base?.total !== undefined ? included.total - base.total : null;
  return (
    <section aria-label="行情排除线" className="glass min-w-0 p-4">
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">行情排除线</h2>
      <p className="mt-1.5 text-[12.5px] text-sub">
        今日拦截价格播报 {n ?? "—"} 条，只收事实与变化。
      </p>
    </section>
  );
}
