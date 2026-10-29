/** 明暗主题机制（M2 细化 §1.4）：html[data-theme] 单一事实源 + localStorage 记忆 + meta theme-color 同步。
 *  无 React Context（刻意简化：全站消费点是 html 属性 + CSS 变量，模块函数 + 自定义事件够用，
 *  组件树零 prop drilling；v2.4+ 跟随系统实时切换 = 本模块加 matchMedia 监听一处）。
 *  index.html head 内联 FOUC 脚本与本模块同键同优先级（TC-M2-04 断言两端一致）。 */

export const THEME_KEY = "ir-theme";
export type Theme = "light" | "dark";
/** 主题变化广播事件名（TopBar 按钮等订阅；detail 为新主题） */
export const THEME_EVENT = "ir-theme-change";

const META_COLORS: Record<Theme, string> = { light: "#EEF1F8", dark: "#0F141B" };

export function currentTheme(): Theme {
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

function writeTheme(theme: Theme, persist: boolean): void {
  document.documentElement.setAttribute("data-theme", theme);
  if (persist) {
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      /* 隐私模式/禁用存储：记忆失败，切换本身照常（终审 Important-1） */
    }
  }
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", META_COLORS[theme]);
}

/** 初始解析：localStorage 记忆优先 → prefers-color-scheme → light（与 FOUC 内联脚本同口径）。
 *  任何一环不可用（SecurityError / 老 WebView 无 matchMedia）都降级 light，不抛——启动路径防白屏。 */
export function resolveTheme(): Theme {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(THEME_KEY);
  } catch {
    /* 读不到记忆：当无记忆处理 */
  }
  if (saved === "light" || saved === "dark") return saved;
  return typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

/** 应用启动调用（main.tsx）：规范化 html 属性 + 补 meta（FOUC 三行只写属性；不落记忆——系统推导非用户选择） */
export function initTheme(): void {
  writeTheme(resolveTheme(), false);
}

export function toggleTheme(): Theme {
  const next: Theme = currentTheme() === "dark" ? "light" : "dark";
  writeTheme(next, true);
  window.dispatchEvent(new CustomEvent(THEME_EVENT, { detail: next }));
  return next;
}
