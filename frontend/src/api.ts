const KEY = "qa-atlas-token";
const BASE = "/api/v1";

export const getToken = (): string | null => sessionStorage.getItem(KEY);
export const setToken = (t: string | null): void => (t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY));

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public correlationId?: string) {
    super(message);
  }
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const res = await fetch(BASE + path, {
    method: opts.method ?? "GET",
    headers: { ...(getToken() ? { authorization: `Bearer ${getToken()}` } : {}), ...(opts.body ? { "content-type": "application/json" } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let code = `http_${res.status}`;
    let message = res.statusText;
    let cid: string | undefined;
    try {
      const j = await res.json();
      code = j.error?.code ?? code;
      message = j.error?.message ?? message;
      cid = j.error?.correlation_id;
      if (j.error?.details?.length) message += ": " + j.error.details.map((d: any) => `${d.field} ${d.message}`).join("; ");
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, code, message, cid);
  }
  return (await res.json()) as T;
}

/** Fetch a protected binary artifact (screenshots, traces) and return an object URL. */
export async function blobUrl(path: string): Promise<string> {
  const res = await fetch(BASE + path, { headers: getToken() ? { authorization: `Bearer ${getToken()}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "artifact", "artifact unavailable");
  return URL.createObjectURL(await res.blob());
}

export const evidenceUrl = (id: number) => `/evidence/${id}/file`;
export const artifactUrl = (p: string) => `/artifacts?path=${encodeURIComponent(p)}`;
