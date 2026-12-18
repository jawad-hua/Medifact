export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

type ApiOptions = Omit<RequestInit, "body"> & {
  json?: unknown;
  body?: BodyInit | null;
};

function extractDetail(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") return fallback;
  const d = (data as { detail?: unknown }).detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d
      .map((item) => {
        if (item && typeof item === "object") {
          const it = item as { msg?: string; loc?: unknown[] };
          const loc = Array.isArray(it.loc) ? it.loc.filter((x) => x !== "body").join(".") : "";
          return `${loc ? loc + ": " : ""}${it.msg || JSON.stringify(item)}`;
        }
        return String(item);
      })
      .join("; ");
  }
  return fallback;
}

function normalize(path: string): string {
  if (path.startsWith("/api/") || path === "/api") return path;
  return `/api${path.startsWith("/") ? "" : "/"}${path}`;
}

export async function api<T = unknown>(path: string, options: ApiOptions = {}): Promise<T> {
  const { json, headers, body, ...rest } = options;
  const finalHeaders: Record<string, string> = { ...(headers as Record<string, string> | undefined) };
  let finalBody = body ?? null;
  if (json !== undefined) {
    finalHeaders["Content-Type"] = "application/json";
    finalBody = JSON.stringify(json);
  }
  let res: Response;
  try {
    res = await fetch(normalize(path), {
      ...rest,
      headers: finalHeaders,
      body: finalBody,
      credentials: "include",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "Cannot reach the MediFact server. Is the backend running?");
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      message = extractDetail(data, message);
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    return text as unknown as T;
  }
}

export const apiGet = <T = unknown>(path: string) => api<T>(path, { method: "GET" });
export const apiPost = <T = unknown>(path: string, json?: unknown) => api<T>(path, { method: "POST", json });
export const apiPatch = <T = unknown>(path: string, json?: unknown) => api<T>(path, { method: "PATCH", json });
export const apiDelete = <T = unknown>(path: string, json?: unknown) =>
  api<T>(path, { method: "DELETE", json });

export function errMsg(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Something went wrong. Please try again.";
}

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}
