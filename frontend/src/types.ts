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

export type FieldType = 'text' | 'long_text' | 'number' | 'date' | 'time' | 'email' | 'phone' | 'choice' | 'yes_no'

export interface TableField {
  name: string
  label: string
  type: FieldType
  required: boolean
  options: string[]
}

export type CellValue = string | number | boolean

export interface TableRules {
  visitors: boolean
  capacity: { per: string[]; limit: number; sum_field: string | null } | null
  stock: { table: string; item_field: string; amount_field: string | null; stock_item_field?: string; stock_quantity_field?: string } | null
}

export interface SiteTable {
  name: string
  title: string
  fields: TableField[]
  rules: TableRules
  records: number
}

export interface SiteRecord {
  id: number
  data: Record<string, CellValue>
  status: OrderStatus
  source: 'owner' | 'public'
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
