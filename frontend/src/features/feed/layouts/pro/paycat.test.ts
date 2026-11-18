/** M2-T1 paycat 六色令牌锚（TC-M2-11 前置）：jsdom 不加载 CSS，按 geo 令牌测试
 *  先例直读 index.css，锁明暗双主题均定义且不混用 pcat/cat。 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync("src/index.css", "utf8");
const cut = css.indexOf(':root[data-theme="dark"] {');
const light = css.slice(0, cut);
const dark = css.slice(cut);

const PAYCAT = [
  ["--color-paycat-1", "#c9a557"],
  ["--color-paycat-2", "#5fa8d3"],
  ["--color-paycat-3", "#8a7c9c"],
  ["--color-paycat-4", "#d84b3f"],
  ["--color-paycat-5", "#0e8a5f"],
  ["--color-paycat-6", "#7c8798"],
] as const;

describe("TC-M2-11 paycat 令牌", () => {
  it("明暗双主题均定义六色（暗底 WCAG 审计见开发细化 §5）", () => {
    expect(cut).toBeGreaterThan(0);
    for (const [token, value] of PAYCAT) {
      expect(light, `亮主题缺 ${token}`).toContain(`${token}: ${value};`);
      expect(dark, `暗主题缺 ${token}`).toContain(`${token}: ${value};`);
    }
  });
});
