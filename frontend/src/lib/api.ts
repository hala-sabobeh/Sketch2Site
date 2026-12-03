import type { CellValue, OrderStatus, ProjectSummary, PublishedSite, SiteOrder, SiteRecord, SiteTable, TableRules, ThemeOption, VersionInfo } from '../types'

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface StoredProject {
  id: string
  token: string
}

const PROJECT_KEY = 'sketch2site.project'
const PROJECTS_KEY = 'sketch2site.projects'

function read(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
  }
}

export function storedProjects(): StoredProject[] {
  let list: StoredProject[] = []
  try {
    const parsed = JSON.parse(read(PROJECTS_KEY) ?? '[]')
    if (Array.isArray(parsed)) list = parsed.filter((item) => item && item.id && item.token)
  } catch {
  }
  const legacyId = read(PROJECT_KEY)
  const legacyToken = read(`${PROJECT_KEY}.orders-token`)
  if (legacyId && legacyToken && !list.some((item) => item.id === legacyId)) list.push({ id: legacyId, token: legacyToken })
  return list
}

export function rememberedProject(): string | null {
  return read(PROJECT_KEY)
}

export function ownerToken(projectId: string): string {
  return storedProjects().find((item) => item.id === projectId)?.token ?? ''
}

export function rememberProject(id: string, token?: string) {
  write(PROJECT_KEY, id)
  if (!token) return
  const others = storedProjects().filter((item) => item.id !== id)
  write(PROJECTS_KEY, JSON.stringify([{ id, token }, ...others]))
}

export function forgetProject(id: string) {
  write(PROJECTS_KEY, JSON.stringify(storedProjects().filter((item) => item.id !== id)))
  try {
    if (read(`${PROJECT_KEY}.orders-token`) && read(PROJECT_KEY) === id) localStorage.removeItem(`${PROJECT_KEY}.orders-token`)
    if (read(PROJECT_KEY) === id) localStorage.removeItem(PROJECT_KEY)
  } catch {
  }
}

export function privateLink(id: string): string {
  return `${window.location.origin}/#project=${encodeURIComponent(id)}&key=${encodeURIComponent(ownerToken(id))}`
}

export function claimPrivateLink(): string | null {
  const params = new URLSearchParams(window.location.hash.slice(1))
  const id = params.get('project')
  const key = params.get('key')
  if (!id || !key) return null
  rememberProject(id, key)
  window.history.replaceState(null, '', window.location.pathname + window.location.search)
  return id
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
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

const owned = <T>(id: string, path: string, method = 'GET', body?: unknown) =>
  request<T>(`/api/projects/${id}${path}`, {
    method,
    headers: { 'X-Owner-Token': ownerToken(id) },
    body: body === undefined ? undefined : JSON.stringify(body),
  })

export const api = {
  createProject: (name = 'Untitled site') =>
    request<{ id: string; name: string; owner_token: string }>('/api/projects', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  summaries: () =>
    request<ProjectSummary[]>('/api/projects/summaries', {
      method: 'POST',
      body: JSON.stringify({ projects: storedProjects() }),
    }),
  getProject: (id: string) => owned<{ id: string; name: string }>(id, ''),
  renameProject: (id: string, name: string) => owned<{ id: string; name: string }>(id, '', 'PATCH', { name }),
  deleteProject: (id: string) => owned<{ ok: boolean }>(id, '', 'DELETE'),
  uploadImage: async (id: string, file: Blob) => {
    const res = await fetch(`/api/projects/${id}/images`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream', 'X-Owner-Token': ownerToken(id) },
      body: file,
    })
    if (!res.ok) {
      const body = await res.json().catch(() => null)
      throw new ApiError(typeof body?.detail === 'string' ? body.detail : `${res.status} ${res.statusText}`, res.status)
    }
    return (await res.json()) as { url: string }
  },
  versions: (id: string) => owned<VersionInfo[]>(id, '/versions'),
  saveVersion: (id: string, label: string) => owned<VersionInfo>(id, '/versions', 'POST', { label }),
  restore: (id: string, versionId: number) => owned<VersionInfo>(id, `/versions/${versionId}/restore`, 'POST'),
  undo: (id: string) => owned<VersionInfo>(id, '/undo', 'POST'),
  themes: (id: string) => owned<ThemeOption[]>(id, '/themes'),
  orders: (id: string, options: { before?: number; status?: OrderStatus } = {}) => {
    const query = new URLSearchParams()
    if (options.before) query.set('before', String(options.before))
    if (options.status) query.set('status', options.status)
    const suffix = query.toString()
    return owned<SiteOrder[]>(id, suffix ? `/orders?${suffix}` : '/orders')
  },
  orderSummary: (id: string) => owned<Record<OrderStatus, number>>(id, '/orders/summary'),
  setOrderStatus: (id: string, orderId: number, status: OrderStatus) =>
    owned<SiteOrder>(id, `/orders/${orderId}`, 'PATCH', { status }),
  tables: (id: string) => owned<SiteTable[]>(id, '/tables'),
  addTable: (id: string, template: string) => owned<SiteTable>(id, '/tables', 'POST', { template }),
  setRules: (id: string, name: string, rules: TableRules) => owned<SiteTable>(id, `/tables/${name}/rules`, 'PUT', rules),
  deleteTable: (id: string, name: string) => owned<{ ok: boolean }>(id, `/tables/${name}`, 'DELETE'),
  records: (id: string, table: string, before?: number) =>
    owned<SiteRecord[]>(id, `/tables/${table}/records${before ? `?before=${before}` : ''}`),
  addRecord: (id: string, table: string, data: Record<string, CellValue>) =>
    owned<SiteRecord>(id, `/tables/${table}/records`, 'POST', { data }),
  changeRecord: (id: string, table: string, recordId: number, change: { data?: Record<string, CellValue>; status?: OrderStatus }) =>
    owned<SiteRecord>(id, `/tables/${table}/records/${recordId}`, 'PATCH', change),
  deleteRecord: (id: string, table: string, recordId: number) =>
    owned<{ ok: boolean }>(id, `/tables/${table}/records/${recordId}`, 'DELETE'),
  exportTable: async (id: string, table: string) => {
    const res = await fetch(`/api/projects/${id}/tables/${table}/export.csv`, { headers: { 'X-Owner-Token': ownerToken(id) } })
    if (!res.ok) throw new ApiError(`${res.status} ${res.statusText}`, res.status)
    return res.blob()
  },
  selectTheme: (id: string, themeId: string) => owned<VersionInfo>(id, '/theme', 'POST', { theme_id: themeId }),
  approve: (id: string) => owned<VersionInfo>(id, '/approve', 'POST'),
  publish: (id: string, siteName: string) => owned<PublishedSite>(id, '/publish', 'POST', { site_name: siteName }),
  unpublish: (id: string) => owned<{ ok: boolean }>(id, '/publish', 'DELETE'),
}
