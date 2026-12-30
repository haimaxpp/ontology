import { getToken } from './session';

export class ApiError extends Error {
  code?: string;
  status: number;
  details: Record<string, unknown>;

  constructor(message: string, status: number, code?: string, details: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request(path: string, options: RequestInit): Promise<Response> {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  return fetch(path, { ...options, headers });
}

function responseError(response: Response, text: string): ApiError {
  const fallback = `请求失败 (${response.status})`;
  try {
    const payload = JSON.parse(text) as { code?: string; details?: Record<string, unknown>; message?: string } | null;
    return new ApiError(payload?.message || fallback, response.status, payload?.code, payload?.details || {});
  } catch {
    return new ApiError(fallback, response.status);
  }
}

export async function api<T = Record<string, unknown>>(
  path: string,
  options: RequestInit = {},
): Promise<{ etag: null | string; payload: T }> {
  const response = await request(path, options);
  const text = await response.text();
  if (!response.ok) throw responseError(response, text);
  return { etag: response.headers.get('ETag'), payload: (text ? JSON.parse(text) : {}) as T };
}

export async function apiText(path: string): Promise<string> {
  const response = await request(path, {});
  const text = await response.text();
  if (!response.ok) throw responseError(response, text);
  return text;
}
