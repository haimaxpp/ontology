import { api } from '../request';

export interface SessionView {
  displayName: string;
  employeeCode?: null | string;
  expiresIn?: number;
  roles: string[];
  token?: string;
  userId: string;
}

export async function login(username: string, password: string) {
  return (
    await api<SessionView>('/api/v1/auth/login', {
      body: JSON.stringify({ password, username }),
      method: 'POST',
    })
  ).payload;
}

export async function currentSession() {
  return (await api<SessionView>('/api/v1/auth/me')).payload;
}

export async function logout() {
  await api('/api/v1/auth/logout', { method: 'POST' });
}
