/** fetch 薄封装：解信封 {code,message,data}、ApiError、401 事件、写请求附 X-CSRFToken。 */

export class ApiError extends Error {
  code: number;

  constructor(code: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.code = code;
  }
}

function csrfToken(): string | undefined {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m?.[1];
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  const headers = new Headers(init?.headers);
  if (init?.method && init.method !== "GET") {
    const token = csrfToken();
    if (token) headers.set("X-CSRFToken", token);
  }
  try {
    res = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(-1, "网络错误，请稍后重试");
  }
  if (res.status === 401) {
    window.dispatchEvent(new Event("inforadar:unauthorized"));
  }
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    throw new ApiError(-1, `响应解析失败（HTTP ${res.status}）`);
  }
  const env = body as { code: number; message: string; data?: T };
  if (env.code !== 0) throw new ApiError(env.code, env.message);
  return env.data as T;
}
