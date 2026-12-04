export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(path, {
      ...options,
      headers,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, "无法连接服务器。请确认后端已在本机启动。");
  }
  const text = await response.text();
  let data: { detail?: unknown } | null = null;
  if (text) {
    try {
      data = JSON.parse(text) as { detail?: unknown };
    } catch {
      throw new ApiError(response.status, "服务器没有返回有效结果。");
    }
  }
  if (!response.ok) {
    const detail = data?.detail;
    const message = typeof detail === "string" ? detail : "请求失败，请稍后重试。";
    if (response.status === 401 && path !== "/api/auth/login" && path !== "/api/auth/me") {
      const next = `${window.location.pathname}${window.location.search}`;
      if (!window.location.pathname.startsWith("/login")) {
        window.location.assign(`/login?next=${encodeURIComponent(next)}`);
      }
    }
    throw new ApiError(response.status, message);
  }
  return data as T;
}
