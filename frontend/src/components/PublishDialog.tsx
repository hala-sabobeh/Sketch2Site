import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { PublishedSite, VersionInfo } from '../types'

const NAME_RE = /^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$/

interface Props {
  projectId: string
  published: PublishedSite | null
  siteSuffix: string
  onPublished: (site: PublishedSite | null) => void
  onClose: () => void
}

export function PublishDialog({ projectId, published, siteSuffix, onPublished, onClose }: Props) {
  const { t } = useI18n()
  const [name, setName] = useState(published?.name ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [approved, setApproved] = useState<VersionInfo | null>(null)
  const valid = NAME_RE.test(name) && !name.includes('--')

  const loadApproved = () =>
    api
      .versions(projectId)
      .then((vs) => setApproved(vs.find((v) => v.approved) ?? null))
      .catch(() => setApproved(null))

  useEffect(() => {
    loadApproved()
  }, [projectId])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const approve = () =>
    run(async () => {
      await api.approve(projectId)
      await loadApproved()
    })

  const publish = () =>
    run(async () => {
      onPublished(await api.publish(projectId, name))
    })

  const unpublish = () =>
    run(async () => {
      await api.unpublish(projectId)
      onPublished(null)
    })

  return (
    <div className="fixed inset-0 z-[700] flex items-center justify-center bg-black/30 p-4" onClick={onClose}>
      <div className="w-full max-w-md rounded-xl bg-white p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold">{t('Publish')}</h2>
        <p className="mt-1 text-sm text-stone-500">
          {t('Publishing serves your latest approved version at its own address.')}
        </p>

        <div className="mt-4 flex items-center justify-between rounded-md border border-line px-3 py-2 text-sm">
          <span>
            {approved ? (
              <>
                {t('Approved')}: <span className="font-mono">v{approved.number}</span>{' '}
                {approved.current ? t('(current version)') : t('(an older version)')}
              </>
            ) : (
              t('Nothing approved yet')
            )}
          </span>
          <button className="btn px-2 py-1 text-xs" onClick={approve} disabled={busy}>
            {t('Approve current page')}
          </button>
        </div>

        <label className="mt-4 block text-sm font-medium">{t('Site name')}</label>
        <div dir="ltr" className="mt-1 flex items-center overflow-hidden rounded-md border border-line focus-within:border-ink">
          <span className="pl-3 font-mono text-sm text-stone-400">{published ? new URL(published.url).protocol : window.location.protocol}//</span>
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''))}
            placeholder="bakery"
            className="min-w-0 flex-1 py-2 font-mono text-sm outline-none"
          />
          <span className="pr-3 font-mono text-sm text-stone-400">{siteSuffix}</span>
        </div>
        {name && !valid && (
          <p className="mt-1 text-xs text-red-600">{t('Lowercase letters, numbers and single hyphens only.')}</p>
        )}
        {error && <p className="mt-2 text-sm text-red-600">{error}</p>}

        {published && (
          <div className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm">
            <div className="font-medium text-emerald-800">{t('Live')}</div>
            <a href={published.url} target="_blank" rel="noreferrer" className="break-all font-mono text-emerald-900 underline">
              {published.url}
            </a>
          </div>
        )}

        <div className="mt-5 flex items-center justify-between">
          {published ? (
            <button className="btn text-red-700" onClick={unpublish} disabled={busy}>
              {t('Unpublish')}
            </button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <button className="btn" onClick={onClose}>
              {t('Close')}
            </button>
            <button className="btn btn-primary" onClick={publish} disabled={!valid || busy || !approved}>
              {busy ? t('Publishing...') : published ? t('Republish') : t('Publish')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
