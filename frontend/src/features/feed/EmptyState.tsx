/** 空态：两种文案逐字对齐现版（_item_list.html:36）。 */
export function EmptyState({ q }: { q?: string }) {
  return (
    <li className="pt-8 text-center text-sm text-faint">
      {q ? `没有找到与「${q}」相关的条目` : "当前筛选条件下没有内容"}
    </li>
  );
}
