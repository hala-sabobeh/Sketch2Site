import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { OrderStatus, SiteOrder } from '../types'

interface Props {
  projectId: string
  tick: number
  onClose: () => void
}

const PAGE_SIZE = 100
const FILTERS: (OrderStatus | 'all')[] = ['all', 'new', 'done', 'cancelled']
const LABELS: Record<OrderStatus | 'all', string> = { all: 'All', new: 'New', done: 'Done', cancelled: 'Cancelled' }
const BADGES: Record<OrderStatus, string> = {
  new: 'bg-amber-100 text-amber-900',
  done: 'bg-emerald-100 text-emerald-900',
  cancelled: 'bg-stone-200 text-stone-600',
}

export function OrdersDialog({ projectId, tick, onClose }: Props) {
  const { t } = useI18n()
  const [orders, setOrders] = useState<SiteOrder[]>([])
  const [error, setError] = useState<string | null>(null)
  const [hasMore, setHasMore] = useState(false)
  const [filter, setFilter] = useState<OrderStatus | 'all'>('all')
  const [counts, setCounts] = useState<Record<OrderStatus, number>>({ new: 0, done: 0, cancelled: 0 })
  const status = filter === 'all' ? undefined : filter

  useEffect(() => {
    let active = true
    Promise.all([api.orders(projectId, { status }), api.orderSummary(projectId)]).then(([result, summary]) => {
      if (!active) return
      setOrders(result)
      setCounts(summary)
      setHasMore(result.length === PAGE_SIZE)
      setError(null)
    }).catch((e: unknown) => {
      if (active) setError((e as Error).message)
    })
    return () => {
      active = false
    }
  }, [projectId, tick, status])

  const loadMore = async () => {
    try {
      const older = await api.orders(projectId, { before: orders[orders.length - 1]?.id, status })
      setOrders((rows) => [...rows, ...older])
      setHasMore(older.length === PAGE_SIZE)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const change = async (order: SiteOrder, next: OrderStatus) => {
    setOrders((rows) => rows.flatMap((row) => {
      if (row.id !== order.id) return [row]
      return status && status !== next ? [] : [{ ...row, status: next }]
    }))
    setCounts((current) => ({ ...current, [order.status]: current[order.status] - 1, [next]: current[next] + 1 }))
    try {
      await api.setOrderStatus(projectId, order.id, next)
    } catch (e) {
      setError(t((e as Error).message))
    }
  }

  const total = counts.new + counts.done + counts.cancelled

  return (
    <div className="fixed inset-0 z-[700] flex items-center justify-center bg-black/30 p-4" onClick={onClose}>
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="orders-title"
        className="max-h-[80vh] w-full max-w-2xl overflow-hidden rounded-xl bg-white shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-start justify-between border-b border-line p-5">
          <div>
            <h2 id="orders-title" className="text-lg font-semibold">{t('Orders & inquiries')}</h2>
            <p className="mt-1 text-sm text-stone-500">{t('Submissions from your published website.')}</p>
          </div>
          <button type="button" className="btn" onClick={onClose}>{t('Close')}</button>
        </header>
        <nav className="flex gap-1.5 overflow-x-auto border-b border-line px-5 py-2.5" aria-label={t('Orders & inquiries')}>
          {FILTERS.map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={filter === name}
              onClick={() => setFilter(name)}
              className={'shrink-0 rounded-full border px-3 py-1 text-sm ' +
                (filter === name ? 'border-ink bg-ink text-white' : 'border-line bg-white text-stone-700 hover:border-stone-400')}
            >
              {t(LABELS[name])} <span className="opacity-70">{name === 'all' ? total : counts[name]}</span>
            </button>
          ))}
        </nav>
        <div className="max-h-[56vh] space-y-3 overflow-y-auto p-5">
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {!error && orders.length === 0 && (
            <p className="text-sm text-stone-500">
              {filter === 'all' ? t('No submissions yet. New requests will appear here.') : t('No submissions with this status.')}
            </p>
          )}
          {orders.map((order) => (
            <article key={order.id} className={'rounded-lg border border-line p-4 ' + (order.status === 'cancelled' ? 'opacity-60' : '')}>
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${BADGES[order.status]}`}>{t(LABELS[order.status])}</span>
                <span className="text-xs text-stone-500">#{order.id} · {new Date(order.created_at).toLocaleString()}</span>
                <span className="ms-auto flex gap-1.5">
                  {order.status === 'new' ? (
                    <>
                      <button type="button" className="btn px-2.5 py-1 text-xs" onClick={() => void change(order, 'done')}>{t('Mark done')}</button>
                      <button type="button" className="btn px-2.5 py-1 text-xs text-red-700" onClick={() => void change(order, 'cancelled')}>{t('Cancel order')}</button>
                    </>
                  ) : (
                    <button type="button" className="btn px-2.5 py-1 text-xs" onClick={() => void change(order, 'new')}>{t('Reopen')}</button>
                  )}
                </span>
              </div>
              <dl className="grid gap-2 sm:grid-cols-2">
                {Object.entries(order.payload).map(([label, value]) => (
                  <div key={label} className="min-w-0">
                    <dt dir="auto" className="text-xs capitalize text-stone-500">{label.replaceAll('-', ' ')}</dt>
                    <dd dir="auto" className="break-words text-sm">{value}</dd>
                  </div>
                ))}
              </dl>
            </article>
          ))}
          {hasMore && <button type="button" className="btn w-full" onClick={() => void loadMore()}>{t('Show older submissions')}</button>}
        </div>
      </section>
    </div>
  )
}
