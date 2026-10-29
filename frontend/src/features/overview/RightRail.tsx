/** 右栏（N 原型 .rail）：今日概览 lead-rows + 重要度分布条 + 本期日报卡（P3-T2 起接真链）。 */
import { Link } from "react-router-dom";
import type { Counts } from "../../api/types";
import { useOverview } from "../feed/StatStrip";

export function RightRail({ slug, counts }: { slug: string; counts?: Counts }) {
  const { data: o } = useOverview(slug); // 与 StatStrip 同 key，共享缓存
  const imp = counts?.importance ?? [];
  const impTotal = imp.reduce((s, r) => s + r.n, 0);
  const rows: { k: string; v: number | null; hot?: boolean }[] = [
    { k: "捕获入库", v: o?.captured ?? null },
    { k: "去重合并", v: o?.merged ?? null },
    { k: "值得你看", v: o?.kept ?? null, hot: true },
    { k: "成功源", v: o?.sources ?? null },
  ];
  return (
    <aside className="hidden flex-col gap-3.5 rail:sticky rail:top-[76px] rail:flex">
      <section className="glass px-4 pb-3 pt-3.5">
        <h4 className="mb-2 text-xs font-bold text-sub">今日概览</h4>
        {rows.map(({ k, v, hot }) => (
          <div key={k} className="flex items-center gap-2 py-1 text-xs">
            <span className={hot ? "font-bold text-teal-ink" : "text-sub"}>{k}</span>
            <i className="h-px flex-1 bg-surface/70" />
            <b className="num text-ink">{v ?? "—"}</b>
          </div>
        ))}
      </section>
      <section className="glass px-4 pb-3 pt-3.5">
        <h4 className="mb-2 text-xs font-bold text-sub">重要度分布</h4>
        {imp.map(({ star, n }) => (
          <div key={star} className="flex items-center gap-2 py-0.5 text-xs">
            <span className={`num w-6 ${star === 5 ? "font-bold text-star" : "text-sub"}`}>
              ★{star}
            </span>
            <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-black/5">
              <i
                className="block h-full rounded-full bg-teal-ink"
                style={{ width: impTotal ? `${(n / impTotal) * 100}%` : 0 }}
              />
            </span>
            <b className="num w-5 text-right text-ink">{n}</b>
          </div>
        ))}
      </section>
      <section className="glass px-4 pb-3 pt-3.5">
        <h4 className="mb-2 text-xs font-bold text-sub">本期日报</h4>
        <p className="text-xs leading-relaxed text-faint">
          每天 08:00 自动生成并推送。
          <br />
          <Link to={`/s/${slug}/digests`} className="font-bold text-teal-ink hover:underline">
            阅读往期 →
          </Link>
        </p>
      </section>
    </aside>
  );
}
