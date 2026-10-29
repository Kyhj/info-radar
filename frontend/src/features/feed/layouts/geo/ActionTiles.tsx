/** geo 行动 tiles ×4（效果图 F .tiles）：临近截止/即将施行/今日必读/未读动态，
 *  锚点跳转到对应区块；数字 = 各区块实取条数（展示上限即取数上限）。 */

const ICONS = {
  dead: <><circle cx="8" cy="8" r="6.2" /><path d="M8 4.4V8l2.5 1.8" /></>,
  eff: <path d="M3 8.5l3.2 3L13 4.5" />,
  must: <path d="M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.2L8 11.6l-3.8 2 .7-4.2-3.1-3 4.3-.6z" />,
  unread: <><path d="M2.5 4.2C2.5 3.5 3.1 3 3.8 3h8.4c.7 0 1.3.5 1.3 1.2v8.6c0 .7-.6 1.2-1.3 1.2H3.8c-.7 0-1.3-.5-1.3-1.2z" /><path d="M2.5 6.5h11" /></>,
};

function Tile({ kind, n, label, hint, href }: {
  kind: keyof typeof ICONS;
  n: number | null;
  label: string;
  hint: string;
  href: string;
}) {
  return (
    <a
      role="listitem"
      href={href}
      className={`tile flex items-center gap-3 rounded-2xl border border-surface/70 bg-surface/55 px-4 py-3 shadow-[0_3px_14px_rgb(31_45_80/0.07)]`}
    >
      <span
        aria-hidden="true"
        className={`grid h-[34px] w-[34px] shrink-0 place-items-center rounded-[9px] ${
          kind === "dead"
            ? "bg-[var(--danger-soft)] text-[var(--danger)]"
            : kind === "eff"
              ? "bg-[var(--go-soft)] text-[var(--go)]"
              : kind === "must"
                ? "bg-star/90 text-white"
                : "bg-ink/12 text-sub"
        }`}
      >
        <svg width="17" height="17" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
          {kind === "must" ? <g fill="currentColor" stroke="none">{ICONS.must}</g> : ICONS[kind]}
        </svg>
      </span>
      <span className="min-w-0">
        <span className="num block text-2xl leading-none font-extrabold">{n ?? "—"}</span>{" "}
        <span className="text-xs text-sub">{label}</span>
        <span className="num mt-0.5 block text-[11.5px] text-faint">{hint}</span>
      </span>
    </a>
  );
}

export function ActionTiles({ dd, eff, must, unread }: {
  dd: { count: number; nearest: { date: string } | null; days: number | null };
  eff: { count: number; nearest: string | null };
  must: { count: number; hint: string };
  unread: { n: number | null; captured?: number };
}) {
  return (
    <section
      role="list"
      aria-label="今日行动概览"
      className="grid grid-cols-2 gap-2.5 desk:grid-cols-4"
    >
      <Tile kind="dead" n={dd.count} label="临近申报截止" href="#geo-dd"
        hint={dd.nearest ? `最近 ${dd.nearest.date.slice(5, 10)}（剩 ${dd.days} 天）` : "无临近截止"} />
      <Tile kind="eff" n={eff.count} label="即将施行" href="#geo-eff"
        hint={eff.nearest ? `最近 ${eff.nearest.slice(5, 10)}` : "无即将施行"} />
      <Tile kind="must" n={must.count} label="今日必读（★5）" href="#geo-must" hint={must.hint} />
      <Tile kind="unread" n={unread.n} label="未读动态" href="#geo-cn"
        hint={`今日新收 ${unread.captured ?? "—"} 条`} />
    </section>
  );
}
