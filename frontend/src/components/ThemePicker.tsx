import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { ThemeOption } from '../types'

interface Props {
  projectId: string
  onClose: () => void
  onError: (msg: string) => void
}

export function ThemePicker({ projectId, onClose, onError }: Props) {
  const { t } = useI18n()
  const [options, setOptions] = useState<ThemeOption[] | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  useEffect(() => {
    api.themes(projectId).then(setOptions).catch((e) => onError(e.message))
  }, [projectId, onError])

  const pick = async (id: string) => {
    setBusy(id)
    try {
      await api.selectTheme(projectId, id)
      onClose()
    } catch (e) {
      onError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="absolute end-3 top-14 z-[600] w-[min(720px,calc(100vw-24px))] rounded-xl border border-line bg-white p-4 shadow-xl">
      <div className="mb-3 flex items-center justify-between">
        <span className="panel-label">{t('Style options')}</span>
        <button className="text-sm text-stone-500 hover:text-ink" onClick={onClose}>
          {t('Close')}
        </button>
      </div>
      {!options && <p className="text-sm text-stone-500">{t('Rendering options...')}</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {options?.map((o) => (
          <button
            key={o.id}
            onClick={() => pick(o.id)}
            disabled={busy !== null}
            className={
              'group overflow-hidden rounded-lg border text-start transition ' +
              (o.selected ? 'border-ink ring-2 ring-ink' : 'border-line hover:border-stone-400')
            }
          >
            <div dir="ltr" className="relative h-40 overflow-hidden bg-white">
              <iframe
                title={o.label}
                sandbox=""
                srcDoc={o.html}
                tabIndex={-1}
                className="pointer-events-none absolute left-0 top-0 h-[800px] w-[1100px] origin-top-left scale-[0.2]"
              />
            </div>
            <div className="flex items-center justify-between border-t border-line px-3 py-2">
              <span className="text-sm font-medium">{o.label}</span>
              <span className="font-mono text-[11px] text-stone-500">
                {busy === o.id ? t('applying') : o.selected ? t('current') : t('use')}
              </span>
            </div>
          </button>
        ))}
      </div>
    </div>
  )
}
