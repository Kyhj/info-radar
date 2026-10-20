/** sticky 玻璃 topbar（N 原型 .top）：品牌/搜索/版块导航/收藏 pill。
 *  2026-10-20 owner 裁决：AI 情报（原信息流）/国家政策是版块；收藏属个人区，居最右、样式异于版块；
 *  信源导航下线（配置面不暴露）；搜索收进 topbar——默认仅图标，点击或 Ctrl-K 展开（不占整行）。 */
import { useEffect, useRef, useState } from "react";
import { NavLink, useParams } from "react-router-dom";

function MagnifierIcon() {
  return (
    <svg
      className="shrink-0 text-sub"
      width="14"
      height="14"
      viewBox="0 0 14 14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden="true"
    >
      <circle cx="6" cy="6" r="4.2" />
      <path d="M9.2 9.2 12 12" />
    </svg>
  );
}

export function TopBar({
  q,
  onSearch,
}: {
  q?: string;
  onSearch?: (q: string) => void;
}) {
  const { slug = "" } = useParams();
  const [phase, setPhase] = useState<"closed" | "open" | "closing">(() =>
    q ? "open" : "closed",
  );
  const ref = useRef<HTMLInputElement>(null);
  const closeTimer = useRef<number | undefined>(undefined);
  const openNow = () => {
    window.clearTimeout(closeTimer.current);
    setPhase("open");
  };
  const close = () => {
    if (phase !== "open") return;
    setPhase("closing");
    closeTimer.current = window.setTimeout(() => setPhase("closed"), 160);
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openNow();
      } else if (phase !== "closed" && e.key === "Escape") {
        close();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  useEffect(() => {
    if (phase === "open") ref.current?.focus();
  }, [phase]);

  const cls = ({ isActive }: { isActive: boolean }) =>
    `rounded-[10px] px-2.5 py-1 text-sm hover:text-ink ${
      isActive ? "bg-white/80 font-bold text-ink shadow-[0_1px_4px_rgba(31,45,80,.1)]" : ""
    }`;
  const favCls = ({ isActive }: { isActive: boolean }) =>
    `inline-flex items-center gap-1.5 rounded-[10px] bg-white/40 px-2.5 py-1 text-xs text-sub hover:text-ink ${
      isActive ? "font-bold text-ink shadow-[0_1px_4px_rgba(31,45,80,.1)]" : ""
    }`;

  return (
    <header className="glass sticky top-3 z-40 mt-3 flex items-center gap-4 px-4 py-2.5">
      <NavLink to={`/s/${slug}`} className="flex shrink-0 items-center gap-2.5 text-lg font-extrabold">
        <span
          aria-hidden="true"
          className="grad flex h-[30px] w-[30px] items-center justify-center rounded-[9px] shadow-[0_3px_10px_rgba(13,168,152,.35)]"
        >
          <svg width="15" height="15" viewBox="0 0 16 16" fill="none">
            <rect x="2" y="9" width="2.6" height="5" rx="0.6" fill="#fff" opacity=".55" />
            <rect x="6.7" y="6" width="2.6" height="8" rx="0.6" fill="#fff" opacity=".8" />
            <rect x="11.4" y="2" width="2.6" height="12" rx="0.6" fill="#fff" />
          </svg>
        </span>
        资讯雷达
      </NavLink>
      {onSearch && phase === "closed" && (
        <button
          type="button"
          aria-label="搜索"
          title="搜索（Ctrl K）"
          className="rounded-[10px] p-1.5 text-sub hover:bg-white/40 hover:text-ink"
          onClick={openNow}
        >
          <MagnifierIcon />
        </button>
      )}
      {onSearch && phase !== "closed" && (
        /* 桌面：内联 flex-1（h-[30px] 与品牌图标同高，展开不撑高）；移动端：浮层覆盖整行、
           近实底（玻璃 55% 压在渐变上字看不清，owner 2026-10-20）。blur 收起；
           search-pop/-un 进出动画（closing 态等动画完再卸载）。 */
        <label
          className={`glass search-overlay flex h-[30px] min-w-0 flex-1 items-center gap-2.5 px-3 max-sm:absolute max-sm:inset-0 max-sm:z-50 max-sm:h-full ${
            phase === "closing" ? "search-pop-un" : "search-pop"
          }`}
          onAnimationEnd={phase === "closing" ? () => setPhase("closed") : undefined}
        >
          <MagnifierIcon />
          <input
            ref={ref}
            type="search"
            autoFocus
            defaultValue={q ?? ""}
            placeholder="搜索标题与摘要，例：agent 框架"
            className="min-w-0 flex-1 border-0 bg-transparent text-[13.5px] text-ink outline-none placeholder:text-sub"
            onBlur={close}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                onSearch(e.currentTarget.value.trim());
              } else if (e.key === "Escape") {
                close();
              }
            }}
          />
          <kbd className="num shrink-0 rounded-md border border-white/80 bg-white/50 px-1.5 py-0.5 text-[11px] text-sub max-sm:hidden">
            Ctrl K
          </kbd>
        </label>
      )}
      <nav className="ml-auto flex items-center gap-4" aria-label="主导航">
        <NavLink to={`/s/${slug}`} end className={cls}>
          AI 情报
        </NavLink>
        <span aria-disabled="true" className={`cursor-default rounded-[10px] px-2.5 py-1 text-sm text-faint`} title="规划中">
          国家政策 · 规划中
        </span>
      </nav>
      <NavLink to={`/s/${slug}/favorites`} className={favCls}>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M12 2l2.9 6.3 6.9.8-5.1 4.7 1.4 6.8L12 17.2 5.9 20.6l1.4-6.8L2.2 9.1l6.9-.8z" />
        </svg>
        收藏
      </NavLink>
    </header>
  );
}
