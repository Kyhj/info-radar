/** 今日必读：★5 热度 top5 轮播；摘要只取 summary_zh 中文口径，空值显占位。 */
import { useEffect, useMemo, useState } from "react";
import type { Item } from "../../../../api/types";
import { useItemActions } from "../../useItemActions";
import { extraStr, mdDate } from "./shared";

export function MustBento({
  slug,
  items,
  pending,
}: {
  slug: string;
  items?: Item[];
  pending?: boolean;
}) {
  const rows = useMemo(() => items ?? [], [items]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [paused, setPaused] = useState(false);
  const { openExternal } = useItemActions(slug);
  // activeId 不在列表时自动落回 0：数据刷新/筛选变化后天然回到热度 top1。
  const active = Math.max(
    rows.findIndex((row) => row.id === activeId),
    0,
  );

  // 每 5 秒自动轮播；鼠标悬停时暂停，移出恢复。
  useEffect(() => {
    if (rows.length < 2 || paused) return;
    const timer = window.setInterval(() => {
      setActiveId((currentId) => {
        const current = Math.max(
          rows.findIndex((row) => row.id === currentId),
          0,
        );
        return rows[(current + 1) % rows.length]?.id ?? null;
      });
    }, 5_000);
    return () => window.clearInterval(timer);
  }, [rows, paused]);

  return (
    <section
      aria-label="今日必读"
      aria-roledescription="轮播"
      aria-busy={pending}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      className="glass flex h-full min-w-0 flex-col border-teal-bright/60! p-4"
    >
      <h2 className="text-[11.5px] font-semibold tracking-[.14em] text-sub">今日必读</h2>
      {pending && <p className="py-5 text-center text-sm text-sub">加载中…</p>}
      {!pending && !rows.length && (
        <p className="py-5 text-center text-sm text-sub">暂无 ★5 条目</p>
      )}
      {!pending && rows.length > 0 && (
        <div className="mt-1 grid flex-1 overflow-hidden">
          {rows.map((row, index) => {
            const visible = index === active;
            return (
              <div
                key={row.id}
                data-slide
                data-active={visible ? "true" : "false"}
                aria-hidden={!visible}
                className={`col-start-1 row-start-1 px-1 py-1 transition duration-500 ease-out ${
                  visible
                    ? "translate-x-0 opacity-100"
                    : "pointer-events-none translate-x-full opacity-0"
                }`}
                style={{
                  visibility: visible ? "visible" : "hidden",
                  transitionProperty: "opacity, translate, visibility",
                }}
              >
                {/* 只有标题是链接；摘要和 meta 不跳转，避免误触。 */}
                <h3 className="line-clamp-2 text-[16.5px] leading-snug font-extrabold">
                  <a
                    href={row.url}
                    target="_blank"
                    rel="noopener"
                    tabIndex={visible ? 0 : -1}
                    onClick={(e) => openExternal(e, row, row.url)}
                    className="rounded-sm transition-colors hover:text-teal-bright"
                  >
                    {row.title}
                  </a>
                </h3>
                {/* summary_zh 是采集/LLM 生成的中文摘要；不用英文 hook 兜底，缺数据时显式占位。 */}
                <p className="mt-1.5 line-clamp-4 text-[12.5px] leading-relaxed text-sub">
                  {row.summary_zh || "暂无中文摘要"}
                </p>
                <p className="mt-1.5 text-[12.5px] text-sub">
                  {row.category} · {row.source ?? "未知来源"} · {mdDate(row.published_at)}
                  {extraStr(row.extra, "deadline") && (
                    <b className="text-[var(--warn)]">
                      {" "}
                      · 截止 {mdDate(extraStr(row.extra, "deadline")!)}
                    </b>
                  )}
                </p>
              </div>
            );
          })}
        </div>
      )}
      {rows.length > 1 && (
        <div className="mt-auto flex justify-end gap-1.5 pt-2">
          {rows.map((row, index) => (
            <button
              key={row.id}
              type="button"
              aria-label={`查看第 ${index + 1} 条必读`}
              aria-current={index === active}
              className={`h-2 w-2 rounded-full transition-colors ${
                index === active ? "bg-teal-bright" : "bg-ink/20 hover:bg-ink/35"
              }`}
              onClick={() => setActiveId(row.id)}
            />
          ))}
        </div>
      )}
    </section>
  );
}
