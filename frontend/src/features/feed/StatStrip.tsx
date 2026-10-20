/** 统计横条（N 原型 .stat-strip，4 瓦片）：overview 真数；值得你看 .hot 强调；
 *  晨报条句子（TC-P2-07）以 aria-label 承载——N 原型视觉为四瓦片。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { Overview } from "../../api/types";

export function useOverview(slug: string) {
  return useQuery({
    queryKey: ["overview", slug],
    queryFn: () => apiFetch<Overview>(`/api/ui/${slug}/overview`),
  });
}

export function StatStrip({ slug }: { slug: string }) {
  const { data } = useOverview(slug);
  const o = data;
  const tiles: { k: string; v: number | null; hot?: boolean }[] = [
    { k: "今日捕获", v: o?.captured ?? null },
    { k: "去重合并", v: o?.merged ?? null },
    { k: "值得你看", v: o?.kept ?? null, hot: true },
    { k: "成功源", v: o?.sources ?? null },
  ];
  return (
    <div
      className="num grid grid-cols-2 gap-3.5 rail:grid-cols-4"
      aria-label={
        o
          ? `今日捕获 ${o.captured} 条，去重合并 ${o.merged} 条，筛出 ${o.kept} 条值得你看`
          : undefined
      }
    >
      {tiles.map(({ k, v, hot }) => (
        <div
          key={k}
          className={`glass px-5 pb-3 pt-3.5 ${hot ? "shadow-[0_0_0_2px_rgba(13,168,152,.45)]" : ""}`}
        >
          <b
            className={`block text-3xl leading-tight font-extrabold ${hot ? "text-teal-ink" : "text-ink"}`}
          >
            {v ?? "—"}
          </b>
          <span className="text-xs text-sub">{k}</span>
        </div>
      ))}
    </div>
  );
}
