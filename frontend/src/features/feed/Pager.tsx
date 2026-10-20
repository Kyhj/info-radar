/** 分页器（N 原型 .pager）：首页无 prev、末页无 next。 */
export function Pager({
  page,
  pages,
  onChange,
}: {
  page: number;
  pages: number;
  onChange: (page: number) => void;
}) {
  if (pages <= 1) return null;
  return (
    <div className="glass num mt-4 inline-flex items-center gap-3.5 px-5 py-2 text-sm text-sub">
      {page > 1 && (
        <button className="hover:text-ink" onClick={() => onChange(page - 1)}>
          ‹ 上一页
        </button>
      )}
      <span>
        第 {page} / {pages} 页
      </span>
      {page < pages && (
        <button className="hover:text-ink" onClick={() => onChange(page + 1)}>
          下一页 ›
        </button>
      )}
    </div>
  );
}
