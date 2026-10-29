/** 收藏星标（P2-T4）：未登录 → 登录提示（next=当前路径）；已登录 → 乐观翻转 +
 *  PATCH 显式状态，失败回滚快照（TC-P2-16/17/18）。 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { apiFetch } from "../../api/client";
import type { Item } from "../../api/types";
import { patchItemInCaches } from "./itemCache";
import { useMe } from "./useMe";

export function StarButton({ slug, item }: { slug: string; item: Item }) {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const { pathname, search } = useLocation();
  const [tip, setTip] = useState(false);
  const [confirmed, setConfirmed] = useState<boolean | null>(null); // 服务端确认值
  const [optimistic, setOptimistic] = useState<boolean | null>(null); // 点击即翻
  const starred = optimistic ?? confirmed ?? item.starred;
  const mutation = useMutation({
    mutationFn: (next: boolean) =>
      apiFetch(`/api/ui/${slug}/items/${item.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ starred: next }),
      }),
    onMutate: (next) => {
      const restore = patchItemInCaches(qc, item.id, { starred: next });
      return { restore };
    },
    onSuccess: (r) => setConfirmed((r as { starred?: boolean }).starred ?? null),
    onError: (_e, _v, ctx) => ctx?.restore(), // 星标渲染自缓存，失败须回滚快照
    onSettled: () => {
      setOptimistic(null);
      qc.invalidateQueries({ queryKey: ["items"] });
      qc.invalidateQueries({ queryKey: ["search"] });
      qc.invalidateQueries({ queryKey: ["counts"] }); // 收藏 chips 与列表同基过滤
    },
  });

  return (
    <span className="relative inline-flex items-center">
      <button
        className="-m-1.5 p-1.5 text-lg leading-none text-star"
        aria-label={starred ? "已收藏" : "收藏"}
        aria-pressed={starred}
        title={starred ? "取消收藏" : "收藏"}
        onClick={() => {
          if (!slug) return;
          if (!me?.authenticated) {
            setTip((v) => !v);
            return;
          }
          setTip(false);
          const next = !starred;
          setOptimistic(next);
          mutation.mutate(next);
        }}
      >
        {item.starred ? "★" : "☆"}
      </button>
      {tip && (
        <span className="absolute top-full right-0 z-50 mt-1 rounded-lg border border-surface/70 bg-surface/95 px-2.5 py-1 text-xs whitespace-nowrap text-sub shadow-[0_6px_18px_rgba(31,45,80,.18)]">
          <a
            className="font-bold text-teal-ink hover:underline"
            href={`/admin/login/?next=${encodeURIComponent(pathname + search)}`}
          >
            登录后可收藏
          </a>
        </span>
      )}
    </span>
  );
}
