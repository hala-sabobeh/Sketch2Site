import { useEffect, useState } from 'react'
import { useI18n } from '../lib/i18n'
import type { SiteTable, TableRules } from '../types'

interface Props {
  table: SiteTable
  tables: SiteTable[]
  onSave: (rules: TableRules) => Promise<void>
}

export function TableRulesEditor({ table, tables, onSave }: Props) {
  const { t } = useI18n()
  const [rules, setRules] = useState<TableRules>(table.rules)
  const [saving, setSaving] = useState(false)
  useEffect(() => setRules(table.rules), [table])

  const numbers = table.fields.filter((field) => field.type === 'number')
  const stockTables = tables.filter((other) => other.name !== table.name &&
    other.fields.some((field) => field.name === 'item') && other.fields.some((field) => field.name === 'quantity' && field.type === 'number'))
  const changed = JSON.stringify(rules) !== JSON.stringify(table.rules)
  const capacity = rules.capacity
  const stock = rules.stock

  const togglePer = (name: string) => capacity && setRules({
    ...rules,
    capacity: { ...capacity, per: capacity.per.includes(name) ? capacity.per.filter((n) => n !== name) : [...capacity.per, name] },
  })

  const save = async () => {
    setSaving(true)
    try {
      await onSave(rules)
    } finally {
      setSaving(false)
    }
  }

  return (
    <details className="mb-4 rounded-lg border border-line p-3 text-sm">
      <summary className="cursor-pointer font-medium">{t('Rules')}</summary>
      <div className="mt-3 space-y-3">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={rules.visitors} onChange={(e) => setRules({ ...rules, visitors: e.target.checked })} />
          {t('Visitors can add rows from the live site')}
        </label>

        <div>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={capacity !== null}
              onChange={(e) => setRules({ ...rules, capacity: e.target.checked ? { per: table.fields.filter((f) => f.type === 'date' || f.type === 'time').map((f) => f.name), limit: 6, sum_field: null } : null })}
            />
            {t('Limit how many fit in each slot')}
          </label>
          {capacity && (
            <div className="mt-2 flex flex-wrap items-center gap-2 ps-6">
              {t('At most')}
              <input type="number" min={1} aria-label={t('At most')} className="w-20 rounded border border-line px-2 py-1" value={capacity.limit}
                onChange={(e) => setRules({ ...rules, capacity: { ...capacity, limit: Number(e.target.value) || 1 } })} />
              <select aria-label={t('Counting')} className="rounded border border-line px-2 py-1" value={capacity.sum_field ?? ''}
                onChange={(e) => setRules({ ...rules, capacity: { ...capacity, sum_field: e.target.value || null } })}>
                <option value="">{t('rows')}</option>
                {numbers.map((field) => <option key={field.name} value={field.name}>{field.label}</option>)}
              </select>
              {t('for each')}
              {table.fields.filter((field) => field.type !== 'long_text').map((field) => (
                <label key={field.name} className="flex items-center gap-1 rounded-full border border-line px-2 py-0.5">
                  <input type="checkbox" checked={capacity.per.includes(field.name)} onChange={() => togglePer(field.name)} />
                  {field.label}
                </label>
              ))}
            </div>
          )}
        </div>

        {stockTables.length > 0 && (
          <div>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={stock !== null}
                onChange={(e) => setRules({ ...rules, stock: e.target.checked ? { table: stockTables[0].name, item_field: table.fields[0].name, amount_field: numbers[0]?.name ?? null } : null })}
              />
              {t('Take each row from stock')}
            </label>
            {stock && (
              <div className="mt-2 flex flex-wrap items-center gap-2 ps-6">
                <select aria-label={t('Stock table')} className="rounded border border-line px-2 py-1" value={stock.table}
                  onChange={(e) => setRules({ ...rules, stock: { ...stock, table: e.target.value } })}>
                  {stockTables.map((other) => <option key={other.name} value={other.name}>{other.title}</option>)}
                </select>
                {t('item from')}
                <select aria-label={t('item from')} className="rounded border border-line px-2 py-1" value={stock.item_field}
                  onChange={(e) => setRules({ ...rules, stock: { ...stock, item_field: e.target.value } })}>
                  {table.fields.map((field) => <option key={field.name} value={field.name}>{field.label}</option>)}
                </select>
                {t('how many from')}
                <select aria-label={t('how many from')} className="rounded border border-line px-2 py-1" value={stock.amount_field ?? ''}
                  onChange={(e) => setRules({ ...rules, stock: { ...stock, amount_field: e.target.value || null } })}>
                  <option value="">{t('one each')}</option>
                  {numbers.map((field) => <option key={field.name} value={field.name}>{field.label}</option>)}
                </select>
              </div>
            )}
          </div>
        )}

        <button type="button" className="btn btn-primary px-3 py-1" disabled={!changed || saving} onClick={() => void save()}>
          {t('Save rules')}
        </button>
      </div>
    </details>
  )
}
