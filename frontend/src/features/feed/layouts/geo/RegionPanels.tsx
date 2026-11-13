/** geo 辖区分组面板（效果图 F .geo）：条目按 extra.region → 七分组（定案 #2），
 *  中国通栏、空组不渲染；非 CN 组走 CSS 多列瀑布流（desk 双列自均衡列高，面板
 *  依序流入较短列——如「拉美」顶到「欧洲」下方，新增区域组零适配）；面板高度=
 *  内容高度，不互拉伸。行 = 时间戳/分类点/标题（外链+已读转化）/收藏★/级别机关
 *  文号/状态章（截止红·施行绿）。容器显式 minmax(0,1fr)（坑 2）。
 *  2026-11-13 owner 补充：面板可收起——「全部」模式默认全收（页面过长，一屏尽览分组
 *  索引与计数），点组头或箭钮展开；选组模式该组默认展开（用户已显式选择）。 */
import { useState } from "react";
import type { Item } from "../../../../api/types";
import { formatTime } from "../../../../lib/format";
import { StarButton } from "../../../personal/StarButton";
import { useItemActions } from "../../useItemActions";
import { daysUntil, extraStr, geoAccent, GEO_GROUPS, groupOf, mdDate, pcatColor } from "./shared";
import type { GeoGroup } from "./shared";

function PanelRow({ item, slug }: { item: Item; slug: string }) {
  const { openExternal } = useItemActions(slug);
  const dl = extraStr(item.extra, "deadline");
  const eff = extraStr(item.extra, "effective_date");
  const dd = dl ? daysUntil(dl) : null;
  const effOn = eff ? new Date(`${eff}T00:00:00`) >= new Date(new Date().toDateString()) : false;
  return (
    <article
      data-read={item.read_at ? "true" : undefined}
      className={`block border-b border-surface/40 px-4 py-3 last:border-b-0 hover:bg-teal-bright/6 ${item.read_at ? "opacity-55" : ""}`}
    >
      <div className="flex items-baseline gap-2">
        <span className="flex shrink-0 items-center gap-1.5 text-xs text-sub">
          <i className="h-2 w-2 rounded-[2.5px]" style={{ backgroundColor: pcatColor(item.category) }} />
          {item.category}
        </span>
        <span className="num ml-auto text-xs text-faint">{formatTime(new Date(item.published_at))}</span>
      </div>
      <div className="mt-0.5 flex items-start gap-1">
        <a
          href={item.url}
          target="_blank"
          rel="noopener"
          onClick={(e) => openExternal(e, item, item.url)}
          className="min-w-0 flex-1 text-[15px] leading-snug font-semibold hover:underline"
        >
          {item.title}
        </a>
        <StarButton slug={slug} item={item} />
        <span className="num shrink-0 pt-0.5 text-xs tracking-widest text-star">★{item.importance ?? 0}</span>
      </div>
      <div className="num mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-faint">
        {extraStr(item.extra, "level") && <span className="font-semibold text-sub">{extraStr(item.extra, "level")}</span>}
        {extraStr(item.extra, "issuer") && <span>{extraStr(item.extra, "issuer")}</span>}
        {extraStr(item.extra, "doc_number") && <span>{extraStr(item.extra, "doc_number")}</span>}
        {effOn && eff && (
          <span data-st="effective" className="rounded-md bg-[var(--go-soft)] px-2 py-px text-[11.5px] font-bold text-[var(--go)]">
            {mdDate(eff)} 施行
          </span>
        )}
        {dd !== null && dd >= 0 && dl && (
          <span data-st="deadline" className="rounded-md bg-[var(--danger-soft)] px-2 py-px text-[11.5px] font-bold text-[var(--danger)]">
            截止 {mdDate(dl)}
          </span>
        )}
      </div>
    </article>
  );
}

export function RegionPanels({
  items,
  slug,
  /** 选中的分组键：undefined=全部（渲染全部非空组）；选组=只渲染该组（T3 接线：
   *  多码组客户端过滤=不渲染未选组；单码组由 API region 参数先行过滤） */
  groupFilter,
}: {
  items: Item[];
  slug: string;
  groupFilter?: string;
}) {
  const [openKeys, setOpenKeys] = useState<ReadonlySet<string>>(
    () => new Set(groupFilter ? [groupFilter] : []),
  );
  const toggle = (key: string) =>
    setOpenKeys((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  const byGroup = new Map<string, Item[]>();
  for (const it of items) {
    const g = groupOf(extraStr(it.extra, "region"));
    byGroup.set(g.key, [...(byGroup.get(g.key) ?? []), it]);
  }
  const groups = groupFilter
    ? GEO_GROUPS.filter((g) => g.key === groupFilter)
    : GEO_GROUPS.filter((g) => (byGroup.get(g.key)?.length ?? 0) > 0);
  const panel = (g: GeoGroup) => {
    const list = byGroup.get(g.key) ?? [];
    if (list.length === 0) return null; // 选组无数据：不渲染（空态由布局层提示）
    const accent = geoAccent(g.key); // 撞色头：徽章实色 + 头部同色淡染/彩线（color-mix 派生）
    const open = openKeys.has(g.key);
    const rowsId = `geo-${g.key.toLowerCase()}-rows`;
    return (
      <section key={g.key} id={`geo-${g.key.toLowerCase()}`} className="glass overflow-hidden">
        <header
          className="flex cursor-pointer select-none items-center gap-3 border-b px-4 py-3"
          style={{
            background: `color-mix(in srgb, ${accent} 9%, transparent)`,
            borderColor: `color-mix(in srgb, ${accent} 32%, transparent)`,
          }}
          onClick={() => toggle(g.key)}
        >
          <span
            className="grid h-[34px] w-[34px] shrink-0 place-items-center rounded-[9px] text-[13px] font-extrabold tracking-wide"
            style={{ backgroundColor: accent, color: "var(--geo-code-ink)", fontFamily: "ui-monospace, Consolas, monospace" }}
          >
            {g.code}
          </span>
          <span className="min-w-0">
            <h2 className="text-base font-extrabold">{g.name}</h2>
            <span className="block text-[11.5px] tracking-wider text-faint">{g.en}</span>
          </span>
          <span className="num ml-auto text-xs text-faint"><b className="text-[15px] text-ink">{list.length}</b> 条动态</span>
          {/* 无障碍控制本体：头部整行可点（增强），键盘/读屏走此钮 */}
          <button
            type="button"
            aria-expanded={open}
            aria-controls={rowsId}
            aria-label={open ? `收起${g.name}` : `展开${g.name}`}
            className="shrink-0 rounded-[8px] p-1 text-sub hover:bg-surface/40 hover:text-ink"
            onClick={(e) => {
              e.stopPropagation();
              toggle(g.key);
            }}
          >
            <svg
              width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor"
              strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
              className={`transition-transform duration-200 ${open ? "" : "-rotate-90"}`}
            >
              <path d="M2.5 4.5 6 8l3.5-3.5" />
            </svg>
          </button>
        </header>
        {open && (
          <div id={rowsId}>
            {list.map((it) => <PanelRow key={it.id} item={it} slug={slug} />)}
          </div>
        )}
      </section>
    );
  };
  // 选组：单面板全宽
  if (groupFilter) return <div className="flex flex-col gap-3.5">{groups.map(panel)}</div>;
  // 全部：CN 通栏 + 其余组多列瀑布流（break-inside-avoid 保证面板不跨列拆断）
  const cn = groups.find((g) => g.key === "CN");
  const rest = groups.filter((g) => g.key !== "CN");
  return (
    <div className="flex flex-col gap-3.5">
      {cn && panel(cn)}
      <div className="gap-3.5 desk:columns-2">
        {rest.map((g) => (
          <div key={g.key} className="mb-3.5 break-inside-avoid">
            {panel(g)}
          </div>
        ))}
      </div>
    </div>
  );
}
