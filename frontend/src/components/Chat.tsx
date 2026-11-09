import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../lib/i18n'
import { RichText } from './RichText'
import { imageFiles, MAX_CHAT_IMAGES, splitAttachments } from '../lib/images'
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
  onSend: (text: string, images?: string[]) => boolean
  onAttach?: (file: File) => Promise<string>
  readOnly?: boolean
  draftAddition?: { text: string; id: number } | null
}

export function Chat({ messages, draftReply = null, aiState, aiAvailable, onSend, readOnly = false, draftAddition = null, onAttach }: Props) {
  const { t, lang } = useI18n()
  const [text, setText] = useState('')
  const [sendError, setSendError] = useState<string | null>(null)
  const [attachments, setAttachments] = useState<string[]>([])
  const [uploading, setUploading] = useState(0)
  const [dragging, setDragging] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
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

  const attach = async (files: File[]) => {
    if (!onAttach || readOnly || !files.length) return
    const room = MAX_CHAT_IMAGES - attachments.length - uploading
    if (files.length > room) setSendError(t('You can attach up to {count} images.', { count: MAX_CHAT_IMAGES }))
    const chosen = files.slice(0, Math.max(0, room))
    setUploading((n) => n + chosen.length)
    for (const file of chosen) {
      try {
        const url = await onAttach(file)
        setAttachments((list) => (list.includes(url) ? list : [...list, url]))
      } catch (e) {
        setSendError(t((e as Error).message))
      } finally {
        setUploading((n) => n - 1)
      }
    }
  }

  const submit = (value: string, withImages = true) => {
    const message = value.trim()
    const images = withImages ? attachments : []
    if ((!message && !images.length) || thinking || readOnly || uploading) return
    if (onSend(message, images)) {
      setText('')
      if (withImages) setAttachments([])
      setSendError(null)
    } else {
      setText(message)
      setSendError(t('Not connected to the backend. Your message is still here; try again when reconnected.'))
    }
  }

  return (
    <div
      className={'flex h-full flex-col ' + (dragging ? 'ring-2 ring-inset ring-ink' : '')}
      onDragOver={(e) => {
        if (!onAttach || readOnly || !Array.from(e.dataTransfer.types).includes('Files')) return
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        setDragging(false)
        const files = imageFiles(e.dataTransfer.files)
        if (!files.length) return
        e.preventDefault()
        void attach(files)
      }}
    >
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
                  onClick={() => submit(s, false)}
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
                {m.role === 'assistant' ? <RichText text={m.text} /> : <UserText text={m.text} />}
              </div>
              {m.role === 'assistant' && m.suggestions && m.suggestions.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {m.suggestions.map((suggestion, index) => (
                    <button
                      key={`${i}-${index}`}
                      type="button"
                      className="rounded-full border border-stone-300 bg-white px-2.5 py-1 text-start text-xs text-stone-700 transition hover:border-ink hover:bg-stone-100 disabled:opacity-40"
                      onClick={() => submit(suggestion, false)}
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
      {(attachments.length > 0 || uploading > 0) && (
        <div className="flex flex-wrap gap-2 border-t border-line bg-white px-3 pt-2">
          {attachments.map((url) => (
            <div key={url} className="relative">
              <img src={url} alt="" className="h-14 w-14 rounded-md border border-line object-cover" />
              <button
                type="button"
                aria-label={t('Remove image')}
                className="absolute -end-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-ink text-xs text-white"
                onClick={() => setAttachments((list) => list.filter((item) => item !== url))}
              >
                ×
              </button>
            </div>
          ))}
          {uploading > 0 && (
            <div className="flex h-14 items-center px-2 text-xs text-stone-500">{t('Uploading image...')}</div>
          )}
        </div>
      )}
      <form
        className="flex items-end gap-2 border-t border-line bg-white px-3 py-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit(text)
        }}
      >
        {onAttach && (
          <>
            <button
              type="button"
              className="btn px-2.5"
              title={t('Attach image')}
              aria-label={t('Attach image')}
              disabled={readOnly || attachments.length + uploading >= MAX_CHAT_IMAGES}
              onClick={() => fileRef.current?.click()}
            >
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
                <path d="M21 12.5l-8.6 8.6a5.5 5.5 0 01-7.8-7.8l9.2-9.2a3.7 3.7 0 015.2 5.2l-9.2 9.2a1.8 1.8 0 01-2.6-2.6l8.5-8.5" />
              </svg>
            </button>
            <input
              ref={fileRef}
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif"
              multiple
              className="hidden"
              onChange={(e) => {
                void attach(imageFiles(e.target.files))
                e.target.value = ''
              }}
            />
          </>
        )}
        <textarea
          ref={inputRef}
          dir="auto"
          rows={1}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            setSendError(null)
          }}
          onPaste={(e) => {
            const files = imageFiles(e.clipboardData.items)
            if (!files.length || !onAttach) return
            e.preventDefault()
            void attach(files)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit(text)
            }
          }}
          placeholder={
            aiAvailable
              ? t('Describe your website or a change, or attach an image... (Enter to send, Shift+Enter for a new line)')
              : t('Add OPENROUTER_API_KEY to backend/.env to enable the assistant')
          }
          className="max-h-[180px] flex-1 resize-none rounded-md border border-line px-3 py-2 text-sm leading-relaxed outline-none focus:border-ink"
        />
        <button
          type="submit"
          className="btn btn-primary"
          disabled={(!text.trim() && !attachments.length) || thinking || readOnly || uploading > 0}
        >
          {t('Send')}
        </button>
      </form>
      {sendError && <p role="status" className="bg-white px-3 pb-2 text-xs text-red-700">{sendError}</p>}
    </div>
  )
}

function UserText({ text }: { text: string }) {
  const parts = splitAttachments(text)
  return (
    <div className="space-y-2">
      {parts.images.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {parts.images.map((url) => (
            <a key={url} href={url} target="_blank" rel="noreferrer">
              <img src={url} alt="" className="h-24 max-w-[10rem] rounded-md object-cover" />
            </a>
          ))}
        </div>
      )}
      {parts.text && <div>{parts.text}</div>}
    </div>
  )
}
