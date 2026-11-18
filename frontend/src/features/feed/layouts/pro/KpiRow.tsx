/** d18 KPI ×4：前两数用 overview 今日口径；筛出=同窗 counts，delta=发布日双日 counts；
 *  已读进度=1-unread/total；未读含 ★5 必读子计数。 */
import type { Counts, Overview, SourceHealth } from "../../../../api/types";

function value(v: number | undefined): string {
  return v === undefined ? "—" : String(v);
}

export function KpiRow({
  overview,
  sameCounts,
  today,
  yesterday,
  unread,
  mustUnread,
  health,
}: {
  overview?: Overview;
  sameCounts?: Counts;
  today?: Counts;
  yesterday?: Counts;
  unread?: Counts;
  mustUnread?: Counts;
  health?: SourceHealth[];
}) {
  const online = health?.filter((s) => s.status === "ok").length;
  const total = sameCounts?.total;
  const unreadN = unread?.total;
  const read =
    total !== undefined && unreadN !== undefined ? Math.max(total - unreadN, 0) : undefined;
  const pct = read !== undefined && total ? Math.round((read / total) * 100) : 0;
  const delta =
    today?.total !== undefined && yesterday?.total ? today.total - yesterday.total : null;
  const deltaHint =
    delta === null ? "较昨日 —" : delta >= 0 ? `▲ 较昨日 +${delta}` : `▼ 较昨日 ${delta}`;
  const readHint = read === undefined || total === undefined ? "" : ` · 已读 ${read}/${total}`;
  const hint = `${deltaHint}${readHint}`;

  return (
    <div role="list" aria-label="关键指标" className="grid grid-cols-2 gap-3 desk:grid-cols-4">
      {[
        {
          title: "今日入库",
          body: value(overview?.captured),
          hint:
            online === undefined || health === undefined
              ? "信源 —"
              : `信源 ${online}/${health.length} 在线`,
        },
        { title: "判重收敛", body: value(overview?.merged), hint: "标题判重收敛" },
        {
          title: "筛出",
          body: value(total),
          hint,
          progress: read === undefined || total === undefined ? undefined : { read, total, pct },
        },
        {
          title: "未读",
          body: value(unreadN),
          hint: mustUnread?.total === undefined ? "含必读 — 条" : `含必读 ${mustUnread.total} 条`,
        },
      ].map((tile) => (
        <section
          key={tile.title}
          role="listitem"
          aria-label={tile.title}
          className="glass min-w-0 p-3.5"
        >
          <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">{tile.title}</h2>
          <b className="num block text-[28px] leading-tight font-extrabold">{tile.body}</b>
          <span className="block text-xs text-sub">{tile.hint}</span>
          {tile.progress && (
            <div
              role="progressbar"
              aria-label="已读进度"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={tile.progress.pct}
              className="mt-1.5 h-1.5 overflow-hidden rounded bg-ink/10"
            >
              <span
                className="block h-full rounded bg-teal-bright"
                style={{ width: `${tile.progress.pct}%` }}
              />
            </div>
          )}
        </section>
      ))}
    </div>
  );
}
