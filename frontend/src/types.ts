export interface ProjectSummary {
  id: string
  name: string
  updated_at: string
  url: string | null
}

export type AiState =
  | 'idle'
  | 'polishing'
  | 'thinking'
  | 'done'
  | 'cancelled'
  | 'error'
  | 'disabled'

export interface ChatMsg {
  role: 'user' | 'assistant'
  text: string
  error?: boolean
  suggestions?: string[]
}

export type OrderStatus = 'new' | 'done' | 'cancelled'

export interface SiteOrder {
  id: number
  payload: Record<string, string>
  status: OrderStatus
  created_at: string
}

export interface VersionInfo {
  id: number
  number: number
  label: string
  approved: boolean
  created_at: string | null
  current?: boolean
}

export interface PublishedSite {
  name: string
  url: string
  version_id: number
  published_at: string | null
}

export interface ThemeOption {
  id: string
  label: string
  html: string
  selected: boolean
}
