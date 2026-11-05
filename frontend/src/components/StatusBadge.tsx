import type { ConnState } from '../hooks/useProjectSocket'
import type { AiState } from '../types'

interface Props {
  conn: ConnState
  aiState: AiState
  aiMessage: string | null
  instantMs: number | null
}

export function StatusBadge({ conn, aiState, aiMessage, instantMs }: Props) {
  let dot = 'bg-emerald-500'
  let label = 'Ready'
  let title = 'Draw on the canvas or describe what you want in the chat'

  if (conn !== 'open') {
    dot = 'bg-stone-400 animate-pulse'
    label = conn === 'connecting' ? 'Connecting' : 'Reconnecting'
    title = 'Waiting for the backend'
  } else if (aiState === 'polishing') {
    dot = 'bg-signal animate-pulse'
    label = 'AI polishing'
  } else if (aiState === 'thinking') {
    dot = 'bg-signal animate-pulse'
    label = 'Building your site'
  } else if (aiState === 'error') {
    dot = 'bg-red-500'
    label = 'AI error'
    title = aiMessage ?? 'AI request failed'
  } else if (aiState === 'disabled') {
    dot = 'bg-amber-400'
    label = 'AI off'
    title = 'Set OPENROUTER_API_KEY in backend/.env to enable the AI layer'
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
