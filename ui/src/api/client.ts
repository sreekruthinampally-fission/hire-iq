const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '/api/v1';

export type UserRole = 'admin' | 'ta' | 'interviewer' | 'hiring_manager';

let _role: UserRole = 'admin';
let _name = 'Admin User';
let _email = 'admin@hireiq.com';

export function setAuthContext(role: UserRole, name: string, email: string) {
  _role = role; _name = name; _email = email;
}
export function getAuthContext() { return { role: _role, name: _name, email: _email }; }

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        'X-User-Role': _role,
        'X-User-Name': _name,
        'X-User-Email': _email,
        ...(options.headers || {}),
      },
    });
  } catch {
    throw new Error('Cannot reach the API server. Make sure the FastAPI backend is running.');
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'Request failed');
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: body ? JSON.stringify(body) : undefined }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
};

export async function uploadFile<T>(path: string, form: FormData): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method: 'POST',
      headers: { 'X-User-Role': _role, 'X-User-Name': _name, 'X-User-Email': _email },
      body: form,
    });
  } catch {
    throw new Error('Cannot reach the API server. Make sure the FastAPI backend is running.');
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'Upload failed');
  }
  return res.json();
}
