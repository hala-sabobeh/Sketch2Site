import type { PublishedSite, SiteOrder, ThemeOption, VersionInfo } from '../types'

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
    }
    throw new ApiError(detail, res.status)
  }
  return res.json() as Promise<T>
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

export const api = {
  createProject: (name = 'Untitled site') =>
    post<{ id: string; name: string; owner_token: string }>('/api/projects', { name }),
  getProject: (id: string) => request<{ id: string; name: string }>(`/api/projects/${id}`),
  versions: (id: string) => request<VersionInfo[]>(`/api/projects/${id}/versions`),
  saveVersion: (id: string, label: string) => post<VersionInfo>(`/api/projects/${id}/versions`, { label }),
  restore: (id: string, versionId: number) => post<VersionInfo>(`/api/projects/${id}/versions/${versionId}/restore`),
  undo: (id: string) => post<VersionInfo>(`/api/projects/${id}/undo`),
  themes: (id: string) => request<ThemeOption[]>(`/api/projects/${id}/themes`),
  orders: (id: string, token: string | null) => {
    if (!token) throw new ApiError('Orders access is not available in this browser.', 403)
    return request<SiteOrder[]>(`/api/projects/${id}/orders`, { headers: { 'X-Orders-Token': token } })
  },
  selectTheme: (id: string, themeId: string) => post<VersionInfo>(`/api/projects/${id}/theme`, { theme_id: themeId }),
  approve: (id: string) => post<VersionInfo>(`/api/projects/${id}/approve`),
  publish: (id: string, siteName: string) => post<PublishedSite>(`/api/projects/${id}/publish`, { site_name: siteName }),
  unpublish: (id: string) => request<{ ok: boolean }>(`/api/projects/${id}/publish`, { method: 'DELETE' }),
}

const PROJECT_KEY = 'sketch2site.project'

export function rememberedProject(): string | null {
  try {
    return localStorage.getItem(PROJECT_KEY)
  } catch {
    return null
  }
}

export function rememberedProjectToken(): string | null {
  try {
    return localStorage.getItem(`${PROJECT_KEY}.orders-token`)
  } catch {
    return null
  }
}

export function rememberProject(id: string, ownerToken?: string) {
  try {
    localStorage.setItem(PROJECT_KEY, id)
    if (ownerToken) localStorage.setItem(`${PROJECT_KEY}.orders-token`, ownerToken)
  } catch {
  }
}
