/** sticky 玻璃 topbar（N 原型 .top）：品牌/搜索/版块导航/收藏 pill。
 *  2026-10-20 owner 裁决：AI 情报（原信息流）/出海政策是版块；收藏属个人区，居最右、样式异于版块；
 *  信源导航下线（配置面不暴露）；搜索收进 topbar——默认仅图标，点击或 Ctrl-K 展开（不占整行）。
 *  2026-10-21 owner：下滚后收缩为右对齐紧凑 pill——rail 档定宽与右栏今日概览同宽
 *  （M2 定案 #10 主题按钮加入后 300→336，右列同改），
 *  2026-11-13 owner 改判：桌面取消收缩、顶栏完整常驻；移动档（<860）下滚隐藏/上滑恢复。
 *  2026-10-23 M4：出海政策转真 tab（/s/policy），ghost 占位删除；移动档 nav 单行横滚。
 *  2026-10-26 v2.2 M2：跨境支付第三 tab（/s/payment）。 */
import { useEffect, useRef, useState } from "react";
import { NavLink, useParams } from "react-router-dom";
import { THEME_EVENT, currentTheme, toggleTheme, type Theme } from "../../lib/theme";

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

/* ☀（明态显示，点击去暗）/ ☾（暗态显示）——原型 #themeBtn 口径 */
function SunIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 14 14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden="true"
    >
      <circle cx="7" cy="7" r="3" />
      <path d="M7 .8v1.7M7 11.5v1.7M.8 7h1.7M11.5 7h1.7M2.6 2.6l1.2 1.2M10.2 10.2l1.2 1.2M11.4 2.6l-1.2 1.2M3.8 10.2l-1.2 1.2" />
    </svg>
  );
}

function MoonIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 14 14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      aria-hidden="true"
    >
      <path d="M11.6 8.7A5 5 0 1 1 5.3 2.4a4 4 0 1 0 6.3 6.3z" />
    </svg>
  );
}

export function TopBar({ q, onSearch }: { q?: string; onSearch?: (q: string) => void }) {
  const { slug = "" } = useParams();
  const [phase, setPhase] = useState<"closed" | "open" | "closing">(() => (q ? "open" : "closed"));
  /* 移动档下滚隐藏/上滑恢复（2026-11-13 owner）：方向感知 + ±4px 防微抖；
     回顶区（≤72px）必显示；桌面档无滚动行为。passive 监听 + 布尔 setState：
     高频滚动时同值更新被 React 跳过，无额外开销。 */
  const [mobileHidden, setMobileHidden] = useState(() => window.scrollY > 72);
  useEffect(() => {
    let lastY = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      if (y <= 72) setMobileHidden(false);
      else if (Math.abs(y - lastY) > 4) setMobileHidden(y > lastY);
      lastY = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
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

  /* 主题按钮状态：无 Context（刻意），订阅 theme.ts 广播事件同步（含未来其他入口的切换） */
  const [theme, setTheme] = useState<Theme>(currentTheme);
  useEffect(() => {
    const onChange = (e: Event) => setTheme((e as CustomEvent<Theme>).detail);
    window.addEventListener(THEME_EVENT, onChange);
    return () => window.removeEventListener(THEME_EVENT, onChange);
  }, []);

  const cls = ({ isActive }: { isActive: boolean }) =>
    `shrink-0 whitespace-nowrap rounded-[10px] px-2.5 py-1 text-sm hover:text-ink ${
      isActive ? "bg-surface-strong font-bold text-ink shadow-[0_1px_4px_rgba(31,45,80,.1)]" : ""
    }`;
  const favCls = ({ isActive }: { isActive: boolean }) =>
    `inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[10px] bg-surface/40 px-2.5 py-1 text-xs text-sub hover:text-ink ${
      isActive ? "font-bold text-ink shadow-[0_1px_4px_rgba(31,45,80,.1)]" : ""
    }`;

  /* 隐藏态仅移动档（stack:）生效：translate + opacity 滑出（-150% 覆盖 自身高度+top-3+mt-3）；
     搜索展开期间不隐藏（浮层覆盖整行）。桌面档顶栏完整常驻、无任何收缩形态（2026-11-13）。 */
  const navHidden = mobileHidden && phase === "closed";

  return (
    /* 移动档（原型 ≤860 口径）：flex-wrap 允许导航块换行、间距收紧，版块 tab 横滚不换行——
       否则 360px 下子项被压到 min-content，中文逐字竖排、顶栏塌成两三倍高。 */
    <header
      className={`glass sticky top-3 z-40 mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2.5 stack:gap-x-2.5 stack:px-3 stack:transition-[transform,opacity] stack:duration-300 stack:ease-out ${
        navHidden ? "stack:pointer-events-none stack:-translate-y-[150%] stack:opacity-0" : ""
      }`}
    >
      <NavLink
        to={`/s/${slug}`}
        aria-label="资讯雷达"
        className="flex shrink-0 items-center gap-2.5 whitespace-nowrap text-lg font-extrabold"
      >
        {/* logo 定稿 F·波纹定位(2026-11-13 owner,doc/prototypes/logo-20.html):实心点=信号源 +
            满圆第一道波 + 断口圆扩散中,断口精确落在右上 45° 对角线(严格镜像);
            渐变终点暗色走 .logo-grad-end 主题化(同 .grad 暗色对)。 */}
        <svg
          aria-hidden="true"
          className="h-[30px] w-[30px] shrink-0"
          viewBox="0 0 32 32"
          fill="none"
        >
          <defs>
            <linearGradient
              id="logo-grad"
              x1="6"
              y1="26"
              x2="26"
              y2="6"
              gradientUnits="userSpaceOnUse"
            >
              <stop stopColor="#0da898" />
              <stop offset="1" className="logo-grad-end" />
            </linearGradient>
          </defs>
          <circle cx="16" cy="16" r="3.1" fill="url(#logo-grad)" />
          <circle cx="16" cy="16" r="7.6" stroke="url(#logo-grad)" strokeWidth="2.2" />
          <circle
            cx="16"
            cy="16"
            r="12.4"
            stroke="url(#logo-grad)"
            strokeWidth="2.2"
            pathLength={100}
            strokeDasharray="84 16"
            transform="rotate(343.8 16 16)"
          />
        </svg>
        <span>资讯雷达</span>
      </NavLink>
      {onSearch && phase === "closed" && (
        <button
          type="button"
          aria-label="搜索"
          title="搜索（Ctrl K）"
          className="shrink-0 rounded-[10px] p-1.5 text-sub hover:bg-surface/40 hover:text-ink stack:p-2"
          onClick={openNow}
        >
          <MagnifierIcon />
        </button>
      )}
      {onSearch && phase !== "closed" && (
        /* 桌面：内联 flex-1（h-[30px] 与品牌图标同高，展开不撑高）；移动档：浮层覆盖
           header 行、近实底（玻璃 55% 压在渐变上字看不清，owner 2026-10-20）。
           blur 收起；search-pop/-un 进出动画（closing 态等动画完再卸载）。
           移动档 input 16px：iOS Safari 对 <16px 输入框聚焦会强制放大页面且不回弹。 */
        <label
          className={`glass search-overlay flex h-[30px] min-w-0 flex-1 items-center gap-2.5 px-3 stack:absolute stack:inset-0 stack:z-50 stack:h-full ${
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
            className="min-w-0 flex-1 border-0 bg-transparent text-[13.5px] text-ink outline-none placeholder:text-sub stack:text-base"
            onBlur={close}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                onSearch(e.currentTarget.value.trim());
              } else if (e.key === "Escape") {
                close();
              }
            }}
          />
          <kbd className="num shrink-0 rounded-md border border-surface/80 bg-surface/50 px-1.5 py-0.5 text-[11px] text-sub stack:hidden">
            Ctrl K
          </kbd>
        </label>
      )}
      {/* 移动档（<860）：nav 单行横滚兜住三版块 tab（overflow-x 后 flex 自动 min-size 归零，
          max-w-full 兜边界），滚动条隐藏双口径（Firefox/WebKit）——桌面 ≥860 放得下，视觉无变化。 */}
      <nav
        className="ml-auto flex items-center gap-4 stack:ml-0 stack:gap-2.5 stack:max-w-full stack:overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        aria-label="主导航"
      >
        <NavLink to="/s/ai" end className={cls}>
          AI 情报
        </NavLink>
        <NavLink to="/s/policy" className={cls}>
          出海政策
        </NavLink>
        <NavLink to="/s/payment" className={cls}>
          跨境支付
        </NavLink>
      </nav>
      {/* 主题切换（M2 定案 #10：收藏 pill 左侧） */}
      <button
        type="button"
        aria-label="切换主题"
        aria-pressed={theme === "dark"}
        title={theme === "dark" ? "切到明色" : "切到暗色"}
        className="shrink-0 rounded-[10px] p-1.5 text-sub hover:bg-surface/40 hover:text-ink stack:p-2"
        onClick={() => setTheme(toggleTheme())}
      >
        {theme === "dark" ? <MoonIcon /> : <SunIcon />}
      </button>
      <NavLink to={`/s/${slug}/favorites`} className={favCls}>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M12 2l2.9 6.3 6.9.8-5.1 4.7 1.4 6.8L12 17.2 5.9 20.6l1.4-6.8L2.2 9.1l6.9-.8z" />
        </svg>
        收藏
      </NavLink>
    </header>
  );
}
