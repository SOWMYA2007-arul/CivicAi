// Small typed wrapper around fetch(). Adds the JWT, parses JSON and turns
// FastAPI error responses into readable Error messages.

const TOKEN_KEY = "civicai_token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable */
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function errorMessage(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d))
      return d
        .map((e: { loc?: unknown[]; msg?: string }) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`)
        .join("; ");
  }
  return fallback;
}

export async function api<T = unknown>(path: string, options: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = options.body;
  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.json);
  }
  const res = await fetch(path, { ...options, headers, body });
  const text = await res.text();
  const data = text ? (() => { try { return JSON.parse(text); } catch { return text; } })() : null;
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("civicai-logout"));
  }
  if (!res.ok) throw new ApiError(res.status, errorMessage(data, `Request failed (${res.status})`));
  return data as T;
}

export function upload<T = unknown>(path: string, file: Blob, filename: string, extra?: Record<string, string>) {
  const form = new FormData();
  form.append("file", file, filename);
  if (extra) Object.entries(extra).forEach(([k, v]) => form.append(k, v));
  return api<T>(path, { method: "POST", body: form });
}

export function postForm<T = unknown>(path: string, fields: Record<string, string>) {
  const form = new FormData();
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  return api<T>(path, { method: "POST", body: form });
}

/** Media is served only to authorised users, so images are fetched with the token and shown as blob URLs. */
export async function fetchMediaUrl(url: string): Promise<string> {
  const res = await fetch(url, { headers: { Authorization: `Bearer ${getToken() ?? ""}` } });
  if (!res.ok) throw new ApiError(res.status, "Could not load media");
  return URL.createObjectURL(await res.blob());
}
