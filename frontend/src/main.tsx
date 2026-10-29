import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";
import { router } from "./routes/router";
import { initTheme } from "./lib/theme";
import "./index.css";

// FOUC 内联脚本（index.html）已先写 data-theme；此处规范化 + 同步 theme-color meta
initTheme();

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 30_000 } },
});

// 会话过期兜底：任何 API 401 → 转登录页（next=当前地址，登录后弹回）。
// /api/ui/me 匿名也是 200，触发 401 的只会是登录态下过期的写请求。
window.addEventListener("inforadar:unauthorized", () => {
  const next = encodeURIComponent(`${location.pathname}${location.search}`);
  window.location.assign(`/admin/login/?next=${next}`);
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
