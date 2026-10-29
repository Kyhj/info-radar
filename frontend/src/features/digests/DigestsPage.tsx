/** 日报页（N 原型 view-digest，P3-T2）：列表卡（期标题/导读/入选数/推送 chip）+
 *  阅读视图（kicker/标题/lead 框 + react-markdown 渲染 content_md，默认禁 raw HTML——坑 13）。 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { apiFetch } from "../../api/client";
import { useFilters } from "../../lib/useFilters";
import { Pager } from "../feed/Pager";
import { TopBar } from "../feed/TopBar";

interface DigestRef {
  id: number;
  period: "daily" | "weekly";
  period_key: string;
  title: string;
  lead: string;
  item_count: number;
  pushed_channels: string[];
}

interface DigestFull extends DigestRef {
  content_md: string;
}

interface DigestList {
  total: number;
  page: number;
  page_size: number;
  items: DigestRef[];
}

const CHANNEL_LABEL: Record<string, string> = {
  feishu: "已推飞书",
  email: "已推邮件",
  telegram: "已推 Telegram",
};

export function DigestsPage() {
  const { slug = "" } = useParams();
  const { filters, set } = useFilters();
  const page = filters.page ?? 1;
  const [openId, setOpenId] = useState<number | null>(null);
  const listQ = useQuery({
    queryKey: ["digests", slug, page],
    queryFn: () => apiFetch<DigestList>(`/api/ui/${slug}/digests?page=${page}`),
  });
  const detailQ = useQuery({
    queryKey: ["digest", slug, openId],
    queryFn: () => apiFetch<DigestFull>(`/api/ui/${slug}/digests/${openId}`),
    enabled: openId !== null,
  });
  const items = listQ.data?.items ?? [];

  return (
    <div className="mx-auto max-w-[1180px] px-6 pb-24 stack:px-3.5">
      <TopBar />
      <div className="mt-5 flex items-baseline gap-3">
        <h2 className="text-xl font-extrabold text-ink">日报</h2>
        <span className="text-xs text-sub">每天 08:00 自动生成并推送 · 全文存档可回看</span>
      </div>

      <div className="mt-4 flex flex-col gap-3.5">
        {items.map((d) => (
          <div key={d.id} className="glass px-5 pb-4 pt-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                  d.period === "weekly"
                    ? "bg-purple-ink/12 text-purple-ink"
                    : "bg-teal-bright/12 text-teal-ink"
                }`}
              >
                {d.period === "weekly" ? "周报" : "日报"}
              </span>
              <h3 className="text-[15px] font-extrabold text-ink">{d.title}</h3>
              <span className="num text-xs text-faint">{d.period_key}</span>
            </div>
            {d.lead && <p className="mt-1.5 text-sm leading-relaxed text-sub">{d.lead}</p>}
            <div className="mt-2.5 flex flex-wrap items-center gap-3 text-xs text-sub">
              <span className="num">{d.item_count} 条入选</span>
              {d.pushed_channels.map((c) => (
                <span
                  key={c}
                  className="rounded-full bg-teal-bright/12 px-2 py-0.5 text-[11px] text-teal-ink"
                >
                  {CHANNEL_LABEL[c] ?? c}
                </span>
              ))}
              <button
                className="ml-auto font-bold text-teal-ink hover:underline"
                onClick={() => setOpenId((v) => (v === d.id ? null : d.id))}
                aria-expanded={openId === d.id}
              >
                {openId === d.id ? "收起全文 ↑" : "阅读全文 ↓"}
              </button>
            </div>
            {openId === d.id && (
              <DigestDetail digest={detailQ.data} loading={detailQ.isPending} />
            )}
          </div>
        ))}
        {listQ.isError && (
          <p className="pt-8 text-center text-sm text-sub">列表加载失败，请稍后刷新</p>
        )}
        {!listQ.isPending && !listQ.isError && items.length === 0 && (
          <p className="pt-8 text-center text-sm text-faint">还没有日报</p>
        )}
      </div>
      <div className="text-center">
        <Pager
          page={page}
          pages={listQ.data ? Math.max(Math.ceil(listQ.data.total / listQ.data.page_size), 1) : 1}
          onChange={(p) => set({ page: p }, false)}
        />
      </div>
    </div>
  );
}

function DigestDetail({ digest, loading }: { digest?: DigestFull; loading: boolean }) {
  if (loading) return <p className="mt-3 text-center text-sm text-sub">加载中…</p>;
  if (!digest) return null;
  return (
    <article className="mt-3.5 rounded-[16px] border border-surface/60 bg-surface/45 px-5 pb-5 pt-4">
      <div className="text-[11px] font-bold tracking-wide text-sub">
        AI 情报 · {digest.period === "weekly" ? "周报" : "日报"}
      </div>
      <div className="mt-1 text-[17px] font-extrabold text-ink">{digest.title}</div>
      <div className="num mt-0.5 text-xs text-faint">{digest.item_count} 条入选</div>
      {digest.lead && (
        <div className="mt-2.5 rounded-[12px] bg-surface/70 px-4 py-3 text-sm leading-relaxed text-sub">
          {digest.lead}
        </div>
      )}
      {/* react-markdown 默认不渲染 raw HTML（坑 13：自家 LLM 生成也走安全默认）；
          条目链接一律新标签（TC-P3-07） */}
      <div className="digest-md mt-3 text-sm leading-relaxed text-ink">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: (props) => <a {...props} target="_blank" rel="noopener" />,
            /* LLM 生成的宽表在窄屏会撑破卡片：包一层横向滚动 */
            table: (props) => (
              <div className="overflow-x-auto">
                <table {...props} />
              </div>
            ),
          }}
        >
          {digest.content_md}
        </ReactMarkdown>
      </div>
    </article>
  );
}
