import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../lib/i18n'
import { RichText } from './RichText'
import type { AiState, ChatMsg } from '../types'

const ARABIC_SUGGESTIONS = [
  'موقع لمخبز صغير: شريط تنقل، صورة كبيرة في الأعلى، قائمة بالأسعار، آراء الزبائن، ساعات العمل، نموذج تواصل وتذييل. ألوان دافئة.',
  'موقع شخصي لمهندس ذكاء اصطناعي: قائمة جانبية، نبذة عني، مشاريع على شكل بطاقات، مهارات، وقسم للتواصل. تصميم داكن وعصري.',
  'صفحة تعريفية لتطبيق موبايل: أزرار تحميل، 3 بطاقات للمزايا، أسعار بثلاث باقات، أسئلة شائعة وتذييل.',
  'خلّي الأزرار دائرية وزهرية',
]

const SUGGESTIONS = [
  'A website for a small bakery: navbar, hero with a big photo, menu with prices, customer reviews, opening hours, contact form and footer. Warm colors, serif headings.',
  'A personal portfolio for an AI engineer: sidebar navigation, about me, projects as cards, skills list, contact section. Dark modern style.',
  'A landing page for a mobile app: hero with download buttons, 3 feature cards with icons, pricing with 3 plans, FAQ, footer.',
  'Make the buttons rounded and pink',
]

interface Props {
  messages: ChatMsg[]
  draftReply?: string | null
  aiState: AiState
  aiAvailable: boolean
  onSend: (text: string) => boolean
  readOnly?: boolean
  draftAddition?: { text: string; id: number } | null
}

export function Chat({ messages, draftReply = null, aiState, aiAvailable, onSend, readOnly = false, draftAddition = null }: Props) {
  const { t, lang } = useI18n()
  const [text, setText] = useState('')
  const [sendError, setSendError] = useState<string | null>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const thinking = aiState === 'thinking'
  const [waited, setWaited] = useState(0)

  useEffect(() => {
    setWaited(0)
    if (!thinking) return
    const timer = window.setInterval(() => setWaited((s) => s + 1), 1000)
    return () => window.clearInterval(timer)
  }, [thinking])

  useEffect(() => {
    if (!draftAddition) return
    setText((current) => (current.trim() ? `${current.trim()} ${draftAddition.text}` : draftAddition.text))
    inputRef.current?.focus()
  }, [draftAddition])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages.length, thinking, draftReply])
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`
  }, [text])

  const submit = (value: string) => {
    const message = value.trim()
    if (!message || thinking || readOnly) return
    if (onSend(message)) {
      setText('')
      setSendError(null)
    } else {
      setText(message)
      setSendError(t('Not connected to the backend. Your message is still here; try again when reconnected.'))
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div ref={listRef} className="flex-1 space-y-2 overflow-y-auto px-4 py-3">
        {messages.length === 0 && (
          <div className="space-y-2">
            <p className="text-sm text-stone-500">
              {t('Draw a layout on the canvas, or describe the website you want here. Then keep chatting to change anything.')}
            </p>
            <div className="flex flex-wrap gap-2">
              {(lang === 'ar' ? ARABIC_SUGGESTIONS : SUGGESTIONS).map((s) => (
                <button
                  key={s}
                  dir="auto"
                  className="btn max-w-md text-start text-xs leading-snug"
                  onClick={() => submit(s)}
                  disabled={!aiAvailable}
                  title={s}
                >
                  <span className="line-clamp-2">{s}</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === 'user' ? 'flex justify-end' : 'flex justify-start'}>
            <div className="max-w-[85%] space-y-2">
              <div
                dir="auto"
                className={
                  'whitespace-pre-wrap rounded-lg px-3 py-2 text-sm ' +
                  (m.role === 'user'
                    ? 'bg-ink text-white'
                    : m.error
                      ? 'border border-red-200 bg-red-50 text-red-800'
                      : 'border border-line bg-white text-ink')
                }
              >
                {m.role === 'assistant' ? <RichText text={m.text} /> : m.text}
              </div>
              {m.role === 'assistant' && m.suggestions && m.suggestions.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {m.suggestions.map((suggestion, index) => (
                    <button
                      key={`${i}-${index}`}
                      type="button"
                      className="rounded-full border border-stone-300 bg-white px-2.5 py-1 text-start text-xs text-stone-700 transition hover:border-ink hover:bg-stone-100 disabled:opacity-40"
                      onClick={() => submit(suggestion)}
                      disabled={thinking || !aiAvailable}
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}
        {thinking && draftReply && (
          <div className="flex justify-start">
            <div dir="auto" className="max-w-[85%] rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink">
              <RichText text={draftReply} />
            </div>
          </div>
        )}
        {thinking && !draftReply && <div className="font-mono text-xs text-stone-500">{t('Waiting for the AI model... {seconds}s', { seconds: waited })}</div>}
      </div>
      <form
        className="flex items-end gap-2 border-t border-line bg-white px-3 py-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit(text)
        }}
      >
        <textarea
          ref={inputRef}
          dir="auto"
          rows={1}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            setSendError(null)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit(text)
            }
          }}
          placeholder={
            aiAvailable
              ? t('Describe your website or a change... (Enter to send, Shift+Enter for a new line)')
              : t('Add OPENROUTER_API_KEY to backend/.env to enable the assistant')
          }
          className="max-h-[180px] flex-1 resize-none rounded-md border border-line px-3 py-2 text-sm leading-relaxed outline-none focus:border-ink"
        />
        <button type="submit" className="btn btn-primary" disabled={!text.trim() || thinking || readOnly}>
          {t('Send')}
        </button>
      </form>
      {sendError && <p role="status" className="bg-white px-3 pb-2 text-xs text-red-700">{sendError}</p>}
    </div>
  )
}
