import { useCallback, useEffect, useRef, useState } from 'react'
import { ownerToken } from '../lib/api'
import { withAttachments } from '../lib/images'
import type { AiState, ChatMsg, PublishedSite } from '../types'

export type ConnState = 'connecting' | 'open' | 'closed'

const NO_RETRY_CODES = new Set([4401, 4403, 4404])

export interface SitePage {
  slug: string
  name: string
}

export interface CanvasHandlers {
  onSessionState: (doc: unknown | null) => void
  onCanvasLoad: (doc: unknown | null) => void
}

export interface ProjectSocket {
  conn: ConnState
  editing: boolean
  claimEditing: () => void
  html: string
  htmlSource: 'instant' | 'ai'
  aiState: AiState
  aiMessage: string | null
  aiAvailable: boolean
  messages: ChatMsg[]
  draftReply: string | null
  published: PublishedSite | null
  instantMs: number | null
  themeId: string
  siteSuffix: string
  versionsTick: number
  ordersTick: number
  tablesTick: number
  newOrdersTick: number
  freeLimitNotice: { until: string; id: number } | null
  pages: SitePage[]
  page: string
  showPage: (slug: string) => void
  send: (msg: Record<string, unknown>) => boolean
  sendChat: (text: string, images?: string[]) => boolean
  setCanvasHandlers: (h: CanvasHandlers | null) => void
  setPublished: (site: PublishedSite | null) => void
}

function socketUrl(projectId: string) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/ws/projects/${projectId}`
}

export function useProjectSocket(projectId: string | null): ProjectSocket {
  const wsRef = useRef<WebSocket | null>(null)
  const handlersRef = useRef<CanvasHandlers | null>(null)
  const latestDocRef = useRef<{ doc: unknown | null } | null>(null)

  const [conn, setConn] = useState<ConnState>('connecting')
  const [editing, setEditing] = useState(true)
  const editingRef = useRef(true)
  const [html, setHtml] = useState('')
  const [pages, setPages] = useState<SitePage[]>([])
  const [page, setPage] = useState('')
  const [htmlSource, setHtmlSource] = useState<'instant' | 'ai'>('instant')
  const [aiState, setAiState] = useState<AiState>('idle')
  const [aiMessage, setAiMessage] = useState<string | null>(null)
  const [aiAvailable, setAiAvailable] = useState(false)
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [draftReply, setDraftReply] = useState<string | null>(null)
  const [published, setPublished] = useState<PublishedSite | null>(null)
  const [instantMs, setInstantMs] = useState<number | null>(null)
  const [themeId, setThemeId] = useState('clean')
  const [siteSuffix, setSiteSuffix] = useState('')
  const [versionsTick, setVersionsTick] = useState(0)
  const [ordersTick, setOrdersTick] = useState(0)
  const [tablesTick, setTablesTick] = useState(0)
  const [newOrdersTick, setNewOrdersTick] = useState(0)
  const [freeLimitNotice, setFreeLimitNotice] = useState<{ until: string; id: number } | null>(null)

  useEffect(() => {
    if (!projectId) return
    let closedByUs = false
    editingRef.current = true
    let retry = 0
    let timer: number | undefined

    const markEditing = (active: boolean) => {
      editingRef.current = active
      setEditing(active)
    }

    const handle = (msg: Record<string, any>) => {
      if (Array.isArray(msg.pages)) {
        setPages(msg.pages)
        setPage(typeof msg.page === 'string' ? msg.page : '')
      }
      switch (msg.type) {
        case 'editor.status':
          markEditing(Boolean(msg.active))
          break
        case 'session.state':
          markEditing(msg.editing !== false)
          setHtml(msg.html)
          setThemeId(msg.theme_id)
          setAiAvailable(Boolean(msg.ai_available))
          setAiState(msg.ai_available ? 'idle' : 'disabled')
          setMessages(msg.history ?? [])
          setPublished(msg.published ?? null)
          setSiteSuffix(msg.site_suffix ?? '')
          latestDocRef.current = { doc: msg.doc ?? null }
          handlersRef.current?.onSessionState(msg.doc ?? null)
          break
        case 'preview.instant':
          setHtml(msg.html)
          setHtmlSource('instant')
          if (typeof msg.ms === 'number') setInstantMs(msg.ms)
          break
        case 'preview.ai':
          setHtml(msg.html)
          setHtmlSource('ai')
          break
        case 'preview.update':
          setHtml(msg.html)
          break
        case 'ai.status':
          setAiState(msg.state)
          setAiMessage(msg.message ?? null)
          break
        case 'chat.delta':
          if (typeof msg.text === 'string') setDraftReply(msg.text)
          break
        case 'chat.reply':
          setDraftReply(null)
          setMessages((m) => [...m, {
            role: 'assistant',
            text: msg.text,
            error: Boolean(msg.error),
            suggestions: Array.isArray(msg.suggestions)
              ? msg.suggestions.filter((item: unknown): item is string => typeof item === 'string').slice(0, 3)
              : [],
          }])
          break
        case 'notice':
          if (typeof msg.until === 'string') setFreeLimitNotice({ until: msg.until, id: Date.now() })
          break
        case 'orders.changed':
          setOrdersTick((tick) => tick + 1)
          if (msg.reason !== 'status') setNewOrdersTick((tick) => tick + 1)
          break
        case 'tables.changed':
          setTablesTick((tick) => tick + 1)
          break
        case 'brand.logo.saved':
          setVersionsTick((tick) => tick + 1)
          window.dispatchEvent(new CustomEvent('sketch2site:toast', { detail: 'Logo added to your site.' }))
          break
        case 'canvas.load':
          latestDocRef.current = { doc: msg.doc ?? null }
          handlersRef.current?.onCanvasLoad(msg.doc ?? null)
          break
        case 'versions.changed':
          setVersionsTick((t) => t + 1)
          break
        case 'theme.changed':
          setThemeId(msg.theme_id)
          break
        case 'published':
          setPublished(msg.site ?? null)
          break
        case 'error':
          console.warn('server error', msg)
          window.dispatchEvent(new CustomEvent('sketch2site:toast', {
            detail: typeof msg.message === 'string' ? msg.message : 'The request could not be completed.',
          }))
          break
      }
    }

    const connect = () => {
      setConn('connecting')
      const ws = new WebSocket(socketUrl(projectId))
      wsRef.current = ws
      ws.onopen = () => {
        retry = 0
        ws.send(JSON.stringify({ type: 'auth', token: ownerToken(projectId), claim: editingRef.current }))
        setConn('open')
      }
      ws.onmessage = (ev) => {
        try {
          handle(JSON.parse(ev.data))
        } catch (err) {
          console.warn('bad message', err)
        }
      }
      ws.onclose = (event) => {
        if (wsRef.current === ws) wsRef.current = null
        if (closedByUs) return
        setConn('closed')
        if (NO_RETRY_CODES.has(event.code)) {
          window.dispatchEvent(new CustomEvent('sketch2site:toast', {
            detail: 'This browser no longer has access to this site. Open another one from Sites.',
          }))
          return
        }
        const delay = Math.min(1000 * 2 ** retry, 10000)
        retry += 1
        timer = window.setTimeout(connect, delay)
      }
    }

    connect()
    return () => {
      closedByUs = true
      window.clearTimeout(timer)
      wsRef.current?.close()
      wsRef.current = null
      latestDocRef.current = null
    }
  }, [projectId])

  const claimEditing = useCallback(() => {
    const ws = wsRef.current
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'editor.claim' }))
  }, [])

  const send = useCallback((msg: Record<string, unknown>) => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) return false
    ws.send(JSON.stringify(msg))
    return true
  }, [])

  const sendChat = useCallback(
    (text: string, images: string[] = []) => {
      if (send({ type: 'chat.message', text, images })) {
        setMessages((m) => [...m, { role: 'user', text: withAttachments(text, images) }])
        return true
      }
      return false
    },
    [send],
  )

  const showPage = useCallback((slug: string) => {
    send({ type: 'preview.page', page: slug })
  }, [send])

  const setCanvasHandlers = useCallback((h: CanvasHandlers | null) => {
    handlersRef.current = h
    if (h && latestDocRef.current) h.onSessionState(latestDocRef.current.doc)
  }, [])

  return {
    conn,
    editing,
    claimEditing,
    html,
    htmlSource,
    aiState,
    aiMessage,
    aiAvailable,
    messages,
    draftReply,
    published,
    instantMs,
    themeId,
    siteSuffix,
    versionsTick,
    ordersTick,
    tablesTick,
    newOrdersTick,
    freeLimitNotice,
    pages,
    page,
    showPage,
    send,
    sendChat,
    setCanvasHandlers,
    setPublished,
  }
}
