import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { CellValue, OrderStatus, SiteRecord, SiteTable, TableField, TableRules } from '../types'
import { TableRulesEditor } from './TableRulesEditor'

interface Props {
  projectId: string
  tick: number
  onClose: () => void
}

const PAGE_SIZE = 100
const TEMPLATES = [
  { name: 'bookings', label: 'Bookings table' },
  { name: 'stock', label: 'Stock table' },
]
const STATUSES: OrderStatus[] = ['new', 'done', 'cancelled']
const STATUS_LABELS: Record<OrderStatus, string> = { new: 'New', done: 'Done', cancelled: 'Cancelled' }
const INPUT_TYPES: Record<string, string> = { number: 'number', date: 'date', time: 'time', email: 'email', phone: 'tel' }

type Draft = Record<string, CellValue>

function show(value: CellValue | undefined, yes: string, no: string): string {
  if (value === true) return yes
  if (value === false) return no
  return value === undefined ? '' : String(value)
}

function FieldInput({ field, value, onChange }: { field: TableField; value: CellValue | undefined; onChange: (v: CellValue) => void }) {
  const base = 'w-full min-w-[7rem] rounded border border-line px-2 py-1 text-sm'
  if (field.type === 'yes_no') {
    return <input type="checkbox" aria-label={field.label} checked={value === true} onChange={(e) => onChange(e.target.checked)} />
  }
  if (field.type === 'choice') {
    return (
      <select aria-label={field.label} className={base} value={String(value ?? '')} onChange={(e) => onChange(e.target.value)}>
        <option value="" />
        {field.options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    )
  }
  if (field.type === 'long_text') {
    return <textarea aria-label={field.label} dir="auto" rows={2} className={base} value={String(value ?? '')} onChange={(e) => onChange(e.target.value)} />
  }
  return (
    <input
      aria-label={field.label}
      dir="auto"
      type={INPUT_TYPES[field.type] ?? 'text'}
      className={base}
      value={String(value ?? '')}
      onChange={(e) => onChange(e.target.value)}
    />
  )
}

export function DataDialog({ projectId, tick, onClose }: Props) {
  const { t } = useI18n()
  const [tables, setTables] = useState<SiteTable[]>([])
  const [current, setCurrent] = useState<string | null>(null)
  const [rows, setRows] = useState<SiteRecord[]>([])
  const [hasMore, setHasMore] = useState(false)
  const [editing, setEditing] = useState<number | 'new' | null>(null)
  const [draft, setDraft] = useState<Draft>({})
  const [error, setError] = useState<string | null>(null)
  const table = tables.find((item) => item.name === current) ?? null

  useEffect(() => {
    let active = true
    api.tables(projectId).then((found) => {
      if (!active) return
      setTables(found)
      setCurrent((name) => (name && found.some((item) => item.name === name) ? name : found[0]?.name ?? null))
    }).catch((e: unknown) => active && setError(t((e as Error).message)))
    return () => {
      active = false
    }
  }, [projectId, tick, t])

  useEffect(() => {
    if (!current) {
      setRows([])
      return
    }
    let active = true
    api.records(projectId, current).then((found) => {
      if (!active) return
      setRows(found)
      setHasMore(found.length === PAGE_SIZE)
    }).catch((e: unknown) => active && setError(t((e as Error).message)))
    return () => {
      active = false
    }
  }, [projectId, current, tick, t])

  const run = async (action: () => Promise<unknown>) => {
    try {
      setError(null)
      await action()
    } catch (e) {
      setError(t((e as Error).message))
    }
  }

  const addTable = (template: string) => run(async () => {
    const made = await api.addTable(projectId, template)
    setTables((items) => [...items, made])
    setCurrent(made.name)
  })

  const removeTable = () => table && window.confirm(t('Delete the {title} table and all its rows?', { title: table.title })) &&
    run(async () => {
      await api.deleteTable(projectId, table.name)
      const rest = tables.filter((item) => item.name !== table.name)
      setTables(rest)
      setCurrent(rest[0]?.name ?? null)
    })

  const startEdit = (row: SiteRecord | null) => {
    setEditing(row ? row.id : 'new')
    setDraft(row ? { ...row.data } : {})
    setError(null)
  }

  const save = () => table && run(async () => {
    if (editing === 'new') {
      const made = await api.addRecord(projectId, table.name, draft)
      setRows((items) => [made, ...items])
    } else if (typeof editing === 'number') {
      const changed = await api.changeRecord(projectId, table.name, editing, { data: draft })
      setRows((items) => items.map((item) => (item.id === changed.id ? changed : item)))
    }
    setEditing(null)
  })

  const setStatus = (row: SiteRecord, status: OrderStatus) => table && run(async () => {
    const changed = await api.changeRecord(projectId, table.name, row.id, { status })
    setRows((items) => items.map((item) => (item.id === changed.id ? changed : item)))
  })

  const removeRow = (row: SiteRecord) => table && window.confirm(t('Delete this row?')) && run(async () => {
    await api.deleteRecord(projectId, table.name, row.id)
    setRows((items) => items.filter((item) => item.id !== row.id))
  })

  const loadMore = () => table && run(async () => {
    const older = await api.records(projectId, table.name, rows[rows.length - 1]?.id)
    setRows((items) => [...items, ...older])
    setHasMore(older.length === PAGE_SIZE)
  })

  const download = () => table && run(async () => {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(await api.exportTable(projectId, table.name))
    link.download = `${table.name}.csv`
    link.click()
    URL.revokeObjectURL(link.href)
  })

  const saveRules = async (rules: TableRules) => {
    if (!table) return
    await run(async () => {
      const saved = await api.setRules(projectId, table.name, rules)
      setTables((items) => items.map((item) => (item.name === saved.name ? saved : item)))
    })
  }

  const missing = TEMPLATES.filter((template) => !tables.some((item) => item.name === template.name))
  const editRow = (key: string) => (
    <tr key={key} className="bg-amber-50/50 align-top">
      {table!.fields.map((field) => (
        <td key={field.name} className="p-1.5">
          <FieldInput field={field} value={draft[field.name]} onChange={(value) => setDraft((d) => ({ ...d, [field.name]: value }))} />
        </td>
      ))}
      <td className="p-1.5" />
      <td className="whitespace-nowrap p-1.5 text-end">
        <button type="button" className="btn btn-primary px-2 py-1 text-xs" onClick={() => void save()}>{t('Save')}</button>
        <button type="button" className="btn ms-1 px-2 py-1 text-xs" onClick={() => setEditing(null)}>{t('Cancel')}</button>
      </td>
    </tr>
  )

  return (
    <div className="fixed inset-0 z-[700] flex items-center justify-center bg-black/30 p-4" onClick={onClose}>
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="data-title"
        className="flex max-h-[85vh] w-full max-w-5xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-start justify-between border-b border-line p-5">
          <div>
            <h2 id="data-title" className="text-lg font-semibold">{t('Site data')}</h2>
            <p className="mt-1 text-sm text-stone-500">{t('Tables your site keeps, such as bookings and stock.')}</p>
          </div>
          <button type="button" className="btn" onClick={onClose}>{t('Close')}</button>
        </header>
        <nav className="flex flex-wrap items-center gap-1.5 border-b border-line px-5 py-2.5" aria-label={t('Site data')}>
          {tables.map((item) => (
            <button
              key={item.name}
              type="button"
              aria-pressed={current === item.name}
              onClick={() => { setCurrent(item.name); setEditing(null) }}
              className={'rounded-full border px-3 py-1 text-sm ' +
                (current === item.name ? 'border-ink bg-ink text-white' : 'border-line bg-white text-stone-700 hover:border-stone-400')}
            >
              {item.title} <span className="opacity-70">{item.records}</span>
            </button>
          ))}
          {missing.map((template) => (
            <button key={template.name} type="button" className="btn px-2.5 py-1 text-xs" onClick={() => void addTable(template.name)}>
              + {t(template.label)}
            </button>
          ))}
        </nav>
        <div className="min-h-0 flex-1 overflow-auto p-5">
          {error && <p role="alert" className="mb-3 text-sm text-red-700">{error}</p>}
          {!table && <p className="text-sm text-stone-500">{t('No tables yet. Add one above, or ask the chat for a booking form or a stock list.')}</p>}
          {table && (
            <>
              <div className="mb-3 flex flex-wrap gap-2">
                <button type="button" className="btn btn-primary px-3 py-1 text-sm" onClick={() => startEdit(null)} disabled={editing !== null}>
                  {t('Add row')}
                </button>
                <button type="button" className="btn px-3 py-1 text-sm" onClick={() => void download()}>{t('Download CSV')}</button>
                <button type="button" className="btn ms-auto px-3 py-1 text-sm text-red-700" onClick={() => void removeTable()}>{t('Delete table')}</button>
              </div>
              <TableRulesEditor table={table} tables={tables} onSave={saveRules} />
              <table className="w-full border-collapse text-sm">
                <thead>
                  <tr className="border-b border-line text-start text-xs text-stone-500">
                    {table.fields.map((field) => <th key={field.name} className="p-1.5 text-start font-medium">{field.label}</th>)}
                    <th className="p-1.5 text-start font-medium">{t('Status')}</th>
                    <th className="p-1.5" />
                  </tr>
                </thead>
                <tbody>
                  {editing === 'new' && editRow('new')}
                  {rows.map((row) => (editing === row.id ? editRow(String(row.id)) : (
                    <tr key={row.id} className={'border-b border-line align-top ' + (row.status === 'cancelled' ? 'opacity-60' : '')}>
                      {table.fields.map((field) => (
                        <td key={field.name} dir="auto" className="max-w-[16rem] break-words p-1.5">{show(row.data[field.name], t('Yes'), t('No'))}</td>
                      ))}
                      <td className="p-1.5">
                        <select aria-label={t('Status')} className="rounded border border-line px-1 py-0.5 text-xs" value={row.status}
                          onChange={(e) => void setStatus(row, e.target.value as OrderStatus)}>
                          {STATUSES.map((status) => <option key={status} value={status}>{t(STATUS_LABELS[status])}</option>)}
                        </select>
                        {row.source === 'public' && <div className="mt-1 text-[11px] text-stone-500">{t('From the site')}</div>}
                      </td>
                      <td className="whitespace-nowrap p-1.5 text-end">
                        <button type="button" className="btn px-2 py-1 text-xs" onClick={() => startEdit(row)} disabled={editing !== null}>{t('Edit')}</button>
                        <button type="button" className="btn ms-1 px-2 py-1 text-xs text-red-700" onClick={() => void removeRow(row)}>{t('Delete')}</button>
                      </td>
                    </tr>
                  )))}
                </tbody>
              </table>
              {rows.length === 0 && editing !== 'new' && <p className="mt-3 text-sm text-stone-500">{t('No rows yet.')}</p>}
              {hasMore && <button type="button" className="btn mt-3 w-full" onClick={() => void loadMore()}>{t('Show older rows')}</button>}
            </>
          )}
        </div>
        <footer className="border-t border-line px-5 py-2.5 text-xs text-stone-500">
          {t('Details that visitors send are deleted automatically after 90 days.')}
        </footer>
      </section>
    </div>
  )
}
