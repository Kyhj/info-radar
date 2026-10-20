import { createBrowserRouter, Navigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { SectionRef } from "../api/types";
import { FeedPage } from "../features/feed/FeedPage";
import { FavoritesPage } from "../features/personal/FavoritesPage";
import { DigestsPage } from "../features/digests/DigestsPage";

/** / → 302 第一个 enabled 版块的 SPA 等价（sections 端点）。 */
function HomeRedirect() {
  const { data, isError } = useQuery({
    queryKey: ["sections"],
    queryFn: () => apiFetch<SectionRef[]>("/api/ui/sections"),
  });
  if (data?.length) return <Navigate to={`/s/${data[0].slug}`} replace />;
  if (isError)
    return (
      <p className="p-8 text-center text-sub">
        后端未就绪（:5173 经 proxy 调 /api/ui/sections 失败）
      </p>
    );
  return null;
}

export const router = createBrowserRouter([
  { path: "/", element: <HomeRedirect /> },
  { path: "/s/:slug", element: <FeedPage /> },
  { path: "/s/:slug/favorites", element: <FavoritesPage /> },
  { path: "/s/:slug/digests", element: <DigestsPage /> },
  { path: "*", element: <p className="p-8 text-center text-sub">页面不存在</p> },
]);
