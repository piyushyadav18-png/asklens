export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const TOKEN_KEY = "asklens_token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** Calls the FastAPI backend. Adds the JWT automatically when logged in. */
export async function apiFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...options, headers });
  } catch {
    throw new ApiError("Cannot reach the server. Is the backend running on port 8000?", 0);
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail) && data.detail[0]?.msg) message = data.detail[0].msg;
    } catch {
      // response had no JSON body
    }
    throw new ApiError(message, res.status);
  }
  return res;
}

export async function apiJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await apiFetch(path, options);
  return res.json() as Promise<T>;
}

export type FileItem = {
  id: number;
  name: string;
  size: number;
  uploaded_at: string;
  kind: "pdf" | "txt" | "youtube";
  status: "processing" | "ready" | "failed";
  error: string | null;
  video_id: string | null;
  source_url: string | null;
};

export type Source = {
  n: number;
  file_id: number;
  name: string;
  kind: "pdf" | "txt" | "youtube";
  page: number | null;
  start_seconds: number | null;
  video_id: string | null;
  label: string;
  snippet: string;
};

export type AskResponse = {
  answer: string;
  sources: Source[];
};

export type User = {
  id: number;
  name: string;
  email: string;
};
