import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { VersionInfo } from '../types'

interface Props {
  projectId: string
  tick: number
  onClose: () => void
  onError: (msg: string) => void
}

function time(iso: string | null) {
  if (!iso) return ''
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z')
  return d.toLocaleString(undefined, { hour: '2-digit', minute: '2-digit', month: 'short', day: 'numeric' })
}

export function VersionHistory({ projectId, tick, onClose, onError }: Props) {
  const { t } = useI18n()
  const [versions, setVersions] = useState<VersionInfo[]>([])
  const [label, setLabel] = useState('')

  useEffect(() => {
    api.versions(projectId).then(setVersions).catch((e) => onError(e.message))
  }, [projectId, tick, onError])

  const save = async () => {
    try {
      await api.saveVersion(projectId, label.trim() || 'Manual save')
      setLabel('')
    } catch (e) {
      onError((e as Error).message)
    }
  }

  return (
    <aside className="absolute bottom-0 end-0 top-0 z-[600] flex w-80 flex-col border-s border-line bg-white shadow-xl">
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <span className="panel-label">{t('Version history')}</span>
        <button className="text-sm text-stone-500 hover:text-ink" onClick={onClose}>
          {t('Close')}
        </button>
      </div>
      <form
        className="flex gap-2 border-b border-line p-3"
        onSubmit={(e) => {
          e.preventDefault()
          save()
        }}
      >
        <input
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder={t('Name this version')}
          className="flex-1 rounded-md border border-line px-2 py-1.5 text-sm outline-none focus:border-ink"
        />
        <button className="btn" type="submit">
          {t('Save')}
        </button>
      </form>
      <ol className="flex-1 overflow-y-auto">
        {versions.length === 0 && <li className="p-4 text-sm text-stone-500">{t('No versions yet.')}</li>}
        {versions.map((v) => (
          <li key={v.id} className={'border-b border-line px-4 py-3 ' + (v.current ? 'bg-stone-50' : '')}>
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-sm font-medium" title={v.label}>
                  <span className="me-1.5 font-mono text-stone-400">v{v.number}</span>
                  {v.label}
                </div>
                <div className="mt-0.5 flex gap-2 text-xs text-stone-500">
                  <span>{time(v.created_at)}</span>
                  {v.approved && <span className="font-medium text-emerald-700">{t('approved')}</span>}
                  {v.current && <span className="font-medium text-ink">{t('current')}</span>}
                </div>
              </div>
              {!v.current && (
                <button
                  className="btn px-2 py-1 text-xs"
                  onClick={() => api.restore(projectId, v.id).catch((e) => onError(e.message))}
                >
                  {t('Restore')}
                </button>
              )}
            </div>
          </li>
        ))}
      </ol>
    </aside>
  )
}
