/** 信息流卡片（N 定稿原型 .item；展示口径移植 views.py _card：时间文案/星级/分类色）。
 *  P2-T4：星标→StarButton（乐观/回滚/登录提示）；外链→先 read 后 window.open（坑 5）。 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { Item } from "../../api/types";
import { catColor, formatTime, stars } from "../../lib/format";
import { Highlight } from "../search/Highlight";
import { patchItemInCaches } from "../personal/itemCache";
import { StarButton } from "../personal/StarButton";
import { useMe } from "../personal/useMe";

export function ItemCard({
  item,
  slug,
  hlTitle,
  hlSummary,
}: {
  item: Item;
  slug?: string;
  hlTitle?: string;
  hlSummary?: string;
}) {
  const [open, setOpen] = useState(true);
  const { data: me } = useMe();
  const qc = useQueryClient();
  const s = stars(item.importance);

  async function openExternal(e: { preventDefault: () => void }, url: string) {
    e.preventDefault();
    if (slug && me?.authenticated && !item.read_at) {
      try {
        const r = await apiFetch<{ read_at?: string }>(
          `/api/ui/${slug}/items/${item.id}`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ read: true }),
          },
        );
        patchItemInCaches(qc, item.id, { read_at: r.read_at ?? new Date().toISOString() });
      } catch {
        // 失败不阻塞跳转（坑 5）
      }
    }
    window.open(url, "_blank", "noopener");
  }
  return (
    <li className="glass p-4 transition-shadow hover:shadow-[0_12px_36px_rgba(31,45,80,.16)] sm:px-5" data-read={item.read_at ? "true" : undefined}
      style={item.read_at ? { opacity: 0.55 } : undefined}>
      {/* meta 行 flex-wrap：360px 下整行放不下时换行，而不是把 chip/信源压成逐字竖排；
          信源名 truncate 收溢出（长外文名源如 Hugging Face Blog（英文）） */}
      <div className="mb-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-xs text-sub">
        <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full bg-white/50 px-2.5 py-0.5 font-semibold text-ink">
          <i data-cat-dot className="h-2 w-2 rounded-full" style={{ backgroundColor: catColor(item.category) }} />
          {item.category}
        </span>
        <span className="min-w-0 truncate">{item.source}</span>
        <span className="num whitespace-nowrap">{formatTime(new Date(item.published_at))}</span>
        <span className="ml-auto flex shrink-0 items-center gap-3">
          <span
            className="num tracking-widest text-star"
            title={s.title}
          >
            {"★".repeat(s.on)}
            <span className="opacity-30">{"★".repeat(s.off)}</span>
          </span>
          <StarButton slug={slug ?? ""} item={item} />
        </span>
      </div>
      <h3 className="text-[17px] leading-relaxed font-extrabold">
        <a href={item.url} target="_blank" rel="noopener" onClick={(e) => openExternal(e, item.url)}>
          {hlTitle !== undefined ? <Highlight text={hlTitle} /> : item.title}
        </a>
      </h3>
      <p className="text-sm font-semibold text-teal-ink">{item.hook}</p>
      <p
        className={`mt-0.5 text-sm leading-relaxed ${open ? "" : "line-clamp-2"}`}
      >
        {hlSummary !== undefined ? <Highlight text={hlSummary} /> : item.summary_zh}
      </p>
      <div className="mt-1.5 flex gap-4 text-[13px]">
        <button
          className="rounded-lg border border-white/60 bg-white/40 px-2.5 py-0.5 text-sub hover:bg-white/80 hover:text-ink stack:py-1"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "收起摘要" : "展开摘要"}
        </button>
        <a
          className="rounded-lg border border-white/60 bg-white/40 px-2.5 py-0.5 text-sub hover:bg-white/80 hover:text-ink stack:py-1"
          href={item.url}
          target="_blank"
          rel="noopener"
          onClick={(e) => openExternal(e, item.url)}
        >
          原文 ↗
        </a>
      </div>
    </li>
  );
}
