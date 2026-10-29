/** M2 主题模块测试（TC-M2-01/02/04）。口径（测试用例 §0.1）：jsdom 不加载真实 CSS——
 *  颜色断言只测 html[data-theme] 属性、localStorage、meta、事件；视觉两态归 e2e/真机。 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  THEME_EVENT,
  THEME_KEY,
  currentTheme,
  initTheme,
  toggleTheme,
} from "./theme";
import indexHtml from "../../index.html?raw";

const meta = () => document.querySelector('meta[name="theme-color"]');

/** resolveTheme 在无记忆时读 prefers-color-scheme（jsdom 无实现，按用例打桩） */
function mockScheme(dark: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockReturnValue({ matches: dark, addEventListener: vi.fn() }),
  );
}

describe("主题模块（lib/theme.ts）", () => {
  beforeEach(() => {
    document.documentElement.setAttribute("data-theme", "light");
    localStorage.removeItem(THEME_KEY);
    document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.remove());
    document.head.insertAdjacentHTML("beforeend", '<meta name="theme-color" content="#EEF1F8" />');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("TC-M2-01 toggleTheme 三连动：data-theme 翻转 + localStorage 写 ir-theme + meta theme-color 同步 + 广播事件", () => {
    const events: string[] = [];
    window.addEventListener(THEME_EVENT, (e) => events.push((e as CustomEvent).detail));
    expect(toggleTheme()).toBe("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
    expect(meta()?.getAttribute("content")).toBe("#0F141B");
    expect(events).toEqual(["dark"]);
    // 切回明色：meta 复位、事件再广播
    expect(toggleTheme()).toBe("light");
    expect(meta()?.getAttribute("content")).toBe("#EEF1F8");
    expect(events).toEqual(["dark", "light"]);
  });

  it("TC-M2-02 初始值优先级：无记忆随系统；init 不落记忆；切换后记忆覆盖系统（B6）", () => {
    mockScheme(true);
    initTheme();
    expect(currentTheme()).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBeNull(); // 系统推导不写成记忆
    mockScheme(false); // 无记忆时系统转亮 → 跟随
    initTheme();
    expect(currentTheme()).toBe("light");
    toggleTheme(); // 手动切换才落记忆（dark）
    mockScheme(false);
    initTheme();
    expect(currentTheme()).toBe("dark"); // 记忆优先于系统
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
  });

  it("TC-M2-04 FOUC 口径一致：index.html 内联脚本与 theme.ts 同键同偏好查询（B5/B6，防手改漂移）", () => {
    expect(indexHtml).toContain(`localStorage.getItem("${THEME_KEY}")`);
    expect(indexHtml).toContain("prefers-color-scheme: dark");
  });

  it("存储/媒体查询不可用时降级不抛（启动路径防白屏，终审 Important-1）", () => {
    // Chrome「阻止所有 Cookie」下访问 localStorage 即抛 SecurityError；matchMedia 老 WebView 可缺
    const desc = Object.getOwnPropertyDescriptor(window, "localStorage")!;
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get() {
        throw new DOMException("denied", "SecurityError");
      },
    });
    vi.stubGlobal("matchMedia", undefined);
    expect(() => initTheme()).not.toThrow();
    expect(currentTheme()).toBe("light"); // 读不到记忆/系统 → 降级明色
    expect(() => toggleTheme()).not.toThrow(); // 写记忆失败不炸切换，属性照翻
    expect(currentTheme()).toBe("dark");
    Object.defineProperty(window, "localStorage", desc);
  });
});
