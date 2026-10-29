/** sticky 玻璃 topbar（N 原型 .top）：品牌/搜索/版块导航/收藏 pill。
 *  2026-10-20 owner 裁决：AI 情报（原信息流）/出海政策是版块；收藏属个人区，居最右、样式异于版块；
 *  信源导航下线（配置面不暴露）；搜索收进 topbar——默认仅图标，点击或 Ctrl-K 展开（不占整行）。
 *  2026-10-21 owner：下滚后收缩为右对齐紧凑 pill——rail 档定宽与右栏今日概览同宽
 *  （M2 定案 #10 主题按钮加入后 300→336，右列同改），
 *  中屏收 fit-content；隐藏品牌文字；搜索展开期间不收缩（浮层需要整行）；
 *  移动档（<860）不收缩保持原样；width 300ms 过渡（fit-content 端靠 interpolate-size 渐进平滑）。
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
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
      <circle cx="7" cy="7" r="3" />
      <path d="M7 .8v1.7M7 11.5v1.7M.8 7h1.7M11.5 7h1.7M2.6 2.6l1.2 1.2M10.2 10.2l1.2 1.2M11.4 2.6l-1.2 1.2M3.8 10.2l-1.2 1.2" />
    </svg>
  );
}

function MoonIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
      <path d="M11.6 8.7A5 5 0 1 1 5.3 2.4a4 4 0 1 0 6.3 6.3z" />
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
  /* 下滚收缩：滚过顶栏自身高度后收成紧凑 pill（rail 档 336px 与右栏今日概览同宽），回滚到顶恢复。
     passive 监听 + 布尔 setState：高频滚动时同值更新被 React 跳过，无额外开销。 */
  const [shrunk, setShrunk] = useState(false);
  useEffect(() => {
    const onScroll = () => setShrunk(window.scrollY > 72);
    onScroll(); // 刷新恢复到页面中部/锚点跳转时也要正确收缩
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

  /* 收缩态（owner 2026-10-21 补充：仅 ≥860 非移动档，移动端保持原样不收缩）：
     中屏收成内容宽小胶囊；≥1120 定宽 336px 与右栏（今日概览）同宽对齐。
     右对齐（ml-auto）：与右栏同侧、不遮左列正文。搜索展开期间不收缩（浮层需要整行）。
     min-[53.75rem] = stack(<860) 的 min-width 反向口径，二者拼成完整 860 分界。
     2026-10-29 单行约束：5 项内容实宽 ~397px > 336px，flex-wrap 会折双行（pill 82px 高）
     压住右栏 sticky top-76 → 收缩态隐藏搜索按钮（Ctrl-K/回顶可达）+ gap 16→8、px 16→12，
     余 logo/导航/主题/收藏 ≈323px 单行入列。 */
  const docked = shrunk && phase === "closed";
  const dockCls = docked
    ? "min-[53.75rem]:ml-auto min-[53.75rem]:w-fit rail:w-[336px] min-[53.75rem]:gap-x-2 min-[53.75rem]:px-3"
    : "";

  return (
    /* 移动档（原型 ≤860 口径）：flex-wrap 允许导航块换行、间距收紧，版块 tab 横滚不换行——
       否则 360px 下子项被压到 min-content，中文逐字竖排、顶栏塌成两三倍高。 */
    <header className={`glass sticky top-3 z-40 mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2.5 min-[53.75rem]:transition-[width] min-[53.75rem]:duration-300 min-[53.75rem]:ease-out stack:gap-x-2.5 stack:px-3 ${dockCls}`}>
      <NavLink to={`/s/${slug}`} aria-label="资讯雷达" className="flex shrink-0 items-center gap-2.5 whitespace-nowrap text-lg font-extrabold">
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
        <span className={docked ? "min-[53.75rem]:hidden" : undefined}>资讯雷达</span>
      </NavLink>
      {onSearch && phase === "closed" && (
        <button
          type="button"
          aria-label="搜索"
          title="搜索（Ctrl K）"
          className={`shrink-0 rounded-[10px] p-1.5 text-sub hover:bg-surface/40 hover:text-ink stack:p-2 ${
            docked ? "min-[53.75rem]:hidden" : ""
          }`}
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
      {/* 主题切换（M2 定案 #10：收藏 pill 左侧、docked 收缩态仍可见 → 定宽 300→336） */}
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
