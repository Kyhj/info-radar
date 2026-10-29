/** geo 分类 chips（效果图 F/C 混血：pcat 六类色 + 计数徽标），选中语言沿 FilterRail。 */
import { pcatColor } from "./shared";

export function CatChips({
  categories,
  active,
  onPick,
}: {
  categories: { name: string; n: number }[];
  active: string | undefined;
  onPick: (name: string | undefined) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="分类筛选">
      <span className="mr-0.5 text-xs text-sub">分类</span>
      {categories.map((c) => {
        const on = c.name === active;
        return (
          <button
            key={c.name}
            aria-pressed={on}
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] ${
              on
                ? "border-teal-bright/60 bg-surface-strong font-bold text-ink shadow-[0_0_0_2px_rgba(13,168,152,.45)]"
                : "border-surface/55 bg-surface/38 text-sub hover:text-ink"
            }`}
            onClick={() => onPick(on ? undefined : c.name)}
          >
            <i className="h-2 w-2 rounded-full" style={{ backgroundColor: pcatColor(c.name) }} />
            {c.name}
            <span className="num text-[11px] opacity-70">{c.n}</span>
          </button>
        );
      })}
    </div>
  );
}
