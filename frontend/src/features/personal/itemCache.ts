/** 条目个人态的跨缓存乐观翻转：items/search 两个缓存族里按 id 打补丁。
 *  返回恢复函数：onMutate 存快照、onError 调用即回到补丁前（TC-P2-17 缓存回滚）。 */
import type { QueryClient } from "@tanstack/react-query";

type ItemPatch = Partial<{ starred: boolean; read_at: string }>;

export function patchItemInCaches(qc: QueryClient, id: number, patch: ItemPatch): () => void {
  const snapshots: { key: readonly unknown[]; data: unknown }[] = [];
  for (const q of qc.getQueryCache().getAll()) {
    const key = q.queryKey as unknown[];
    if (!["items", "search"].includes(key[0] as string)) continue;
    const prev = qc.getQueryData(q.queryKey);
    if (prev !== undefined) snapshots.push({ key: q.queryKey, data: prev });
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
  return () => {
    for (const s of snapshots) qc.setQueryData(s.key, s.data);
  };
}
