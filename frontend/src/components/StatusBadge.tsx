import type { ConnState } from '../hooks/useProjectSocket'
import { useI18n } from '../lib/i18n'
import type { AiState } from '../types'

interface Props {
  conn: ConnState
  aiState: AiState
  aiMessage: string | null
  instantMs: number | null
}

export function StatusBadge({ conn, aiState, aiMessage, instantMs }: Props) {
  const { t } = useI18n()
  let dot = 'bg-emerald-500'
  let label = t('Ready')
  let title = t('Draw on the canvas or describe what you want in the chat')

  if (conn !== 'open') {
    dot = 'bg-stone-400 animate-pulse'
    label = conn === 'connecting' ? t('Connecting') : t('Reconnecting')
    title = t('Waiting for the backend')
  } else if (aiState === 'polishing') {
    dot = 'bg-signal animate-pulse'
    label = t('AI polishing')
  } else if (aiState === 'thinking') {
    dot = 'bg-signal animate-pulse'
    label = t('Building your site')
  } else if (aiState === 'error') {
    dot = 'bg-red-500'
    label = t('AI error')
    title = aiMessage ?? t('AI request failed')
  } else if (aiState === 'disabled') {
    dot = 'bg-amber-400'
    label = t('AI off')
    title = t('Set OPENROUTER_API_KEY in backend/.env to enable the AI layer')
  }

  return (
    <div title={title} className="flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1">
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      <span className="text-xs font-medium">{label}</span>
      {instantMs !== null && conn === 'open' && (
        <span className="font-mono text-[11px] text-stone-400">{instantMs.toFixed(1)} ms</span>
      )}
    </div>
  )
}
