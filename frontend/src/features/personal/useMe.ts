/** 登录态（GET /api/ui/me，同时播种 csrftoken cookie——写请求前置，细化坑 4）。 */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../api/client";

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => apiFetch<{ authenticated: boolean }>("/api/ui/me"),
    staleTime: 5 * 60 * 1000,
  });
}
