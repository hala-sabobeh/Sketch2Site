import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { SiteOrder } from '../types'

interface Props {
  projectId: string
  tick: number
  onClose: () => void
}

const PAGE_SIZE = 100

export function OrdersDialog({ projectId, tick, onClose }: Props) {
  const { t } = useI18n()
  const [orders, setOrders] = useState<SiteOrder[]>([])
  const [error, setError] = useState<string | null>(null)
  const [hasMore, setHasMore] = useState(false)

  useEffect(() => {
    let active = true
    api.orders(projectId).then((result) => {
      if (active) {
        setOrders(result)
        setHasMore(result.length === PAGE_SIZE)
        setError(null)
      }
    }).catch((e: unknown) => {
      if (active) setError((e as Error).message)
    })
    return () => {
      active = false
    }
  }, [projectId, tick])

  const loadMore = async () => {
    try {
      const older = await api.orders(projectId, orders[orders.length - 1]?.id)
      setOrders((rows) => [...rows, ...older])
      setHasMore(older.length === PAGE_SIZE)
    } catch (e) {
      setError((e as Error).message)
    }
  }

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
        <div className="max-h-[65vh] space-y-3 overflow-y-auto p-5">
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {!error && orders.length === 0 && (
            <p className="text-sm text-stone-500">{t('No submissions yet. New requests will appear here.')}</p>
          )}
          {orders.map((order) => (
            <article key={order.id} className="rounded-lg border border-line p-4">
              <p className="mb-3 text-xs text-stone-500">
                {new Date(order.created_at).toLocaleString()}
              </p>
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
