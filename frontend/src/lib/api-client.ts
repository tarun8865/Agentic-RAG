import type { ApiErrorEnvelope } from "@/types/api";

const rawBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").trim();
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

const AUTH_TOKEN_KEY = "nexus-access-token";

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function getStoredAuthToken(): string | null {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredAuthToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(AUTH_TOKEN_KEY, token);
    } else {
      localStorage.removeItem(AUTH_TOKEN_KEY);
    }
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly details?: unknown;

  constructor(
    message: string,
    options: {
      status: number;
      code: string;
      requestId?: string;
      details?: unknown;
    },
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.code = options.code;
    this.requestId = options.requestId;
    this.details = options.details;
  }
}

export function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export function notifyUnauthorized(): void {
  if (unauthorizedHandler) {
    unauthorizedHandler();
  }
}

export function buildAuthHeaders(extra?: HeadersInit): Headers {
  const headers = new Headers(extra);
  const token = getStoredAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

export async function parseApiError(response: Response): Promise<ApiClientError> {
  const requestId = response.headers.get("X-Request-ID") ?? undefined;
  const contentType = response.headers.get("Content-Type") ?? "";
  if (contentType.includes("application/json")) {
    try {
      const body = (await response.json()) as Partial<ApiErrorEnvelope>;
      if (body.error) {
        return new ApiClientError(body.error.message, {
          status: response.status,
          code: body.error.code,
          requestId: body.error.request_id || requestId,
          details: body.error.details,
        });
      }
    } catch {
      // Fall through to generic status error.
    }
  }
  return new ApiClientError(`Request failed with status ${response.status}`, {
    status: response.status,
    code: `HTTP_${response.status}`,
    requestId,
  });
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = buildAuthHeaders(init?.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  const isFormData =
    typeof FormData !== "undefined" && init?.body instanceof FormData;
  if (init?.body && !isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(buildApiUrl(path), {
      ...init,
      headers,
    });
  } catch (error) {
    throw new ApiClientError(
      error instanceof Error ? error.message : "Unable to reach the Nexus AI backend.",
      {
        status: 0,
        code: "NETWORK_ERROR",
      },
    );
  }

  if (!response.ok) {
    const isAuthAttempt =
      path.startsWith("/api/v1/auth/login") || path.startsWith("/api/v1/auth/register");
    if (response.status === 401 && !isAuthAttempt) {
      notifyUnauthorized();
    }
    throw await parseApiError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
