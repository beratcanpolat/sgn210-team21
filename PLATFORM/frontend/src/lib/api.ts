export type ApiErrorBody = { error?: { code?: string; message?: string; fields?: Array<{ field: string; code: string }> } };

export const AUTH_STATE_CHANGED_EVENT = "platform:auth-state-changed";

export class ApiError extends Error {
  status: number;
  code?: string;
  fields: Array<{ field: string; code: string }>;

  constructor(status: number, body: ApiErrorBody, locale: "en" | "tr") {
    super(body.error?.message ?? (locale === "tr" ? "İstek tamamlanamadı." : "Request failed."));
    this.status = status;
    this.code = body.error?.code;
    this.fields = body.error?.fields ?? [];
  }
}

function csrfCookie(): string | undefined {
  if (typeof document === "undefined") return undefined;
  return document.cookie.split("; ").find((part) => part.startsWith("platform_csrf="))?.slice("platform_csrf=".length);
}

export async function apiRequest<T>(
  path: string,
  locale: "en" | "tr",
  options: { method?: string; body?: unknown } = {}
): Promise<T> {
  const method = options.method ?? "GET";
  const headers = new Headers({ Accept: "application/json", "X-User-Locale": locale });
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (method !== "GET" && method !== "HEAD") {
    headers.set("X-Requested-With", "fetch");
    const csrf = csrfCookie();
    if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
  }
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: "include",
    cache: "no-store",
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  const payload = (await response.json().catch(() => ({}))) as ApiErrorBody & { data?: T };
  if (!response.ok) throw new ApiError(response.status, payload, locale);
  return payload.data as T;
}

export async function apiUpload<T>(path: string, locale: "en" | "tr", form: FormData): Promise<T> {
  const headers = new Headers({ Accept: "application/json", "X-User-Locale": locale, "X-Requested-With": "fetch" });
  const csrf = csrfCookie();
  if (csrf) headers.set("X-CSRF-Token", decodeURIComponent(csrf));
  const response = await fetch(`/api/v1${path}`, { method: "POST", headers, credentials: "include", cache: "no-store", body: form });
  const payload = (await response.json().catch(() => ({}))) as ApiErrorBody & { data?: T };
  if (!response.ok) throw new ApiError(response.status, payload, locale);
  return payload.data as T;
}
