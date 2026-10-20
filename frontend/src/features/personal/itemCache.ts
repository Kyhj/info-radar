/** 条目个人态的跨缓存乐观翻转：items/search 两个缓存族里按 id 打补丁。 */
import type { QueryClient } from "@tanstack/react-query";

type ItemPatch = Partial<{ starred: boolean; read_at: string }>;

export function patchItemInCaches(qc: QueryClient, id: number, patch: ItemPatch): void {
  for (const q of qc.getQueryCache().getAll()) {
    const key = q.queryKey as unknown[];
    if (!["items", "search"].includes(key[0] as string)) continue;
    qc.setQueryData(q.queryKey, (data: unknown) => {
      const d = data as { items?: { id: number }[] } | undefined;
      if (!d?.items) return data;
      return {
        ...d,
        items: d.items.map((it) =>
          it.id === id ? { ...it, ...patch } : it,
        ),
      };
    });
  }
}
