/** 条目交互 hook（v2.3 M4-T1 自 ItemCard 外提，行为不变）：已登录且未读时点外链
 *  先 read PATCH + patchItemInCaches 乐观翻转（失败不阻塞跳转，坑 5），再 window.open。
 *  ItemCard 与 geo 布局条目行共用（TC-M4-01：ItemCard.test 原样绿=回归锁）。 */
import { useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";
import type { Item } from "../../api/types";
import { patchItemInCaches } from "../personal/itemCache";
import { useMe } from "../personal/useMe";

export function useItemActions(slug?: string) {
  const { data: me } = useMe();
  const qc = useQueryClient();

  async function openExternal(
    e: { preventDefault: () => void },
    item: Item,
    url: string,
  ) {
    e.preventDefault();
    if (slug && me?.authenticated && !item.read_at) {
      try {
        const r = await apiFetch<{ read_at?: string }>(
          `/api/ui/${slug}/items/${item.id}`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ read: true }),
          },
        );
        patchItemInCaches(qc, item.id, { read_at: r.read_at ?? new Date().toISOString() });
      } catch {
        // 失败不阻塞跳转（坑 5）
      }
    }
    window.open(url, "_blank", "noopener");
  }

  return { openExternal };
}
