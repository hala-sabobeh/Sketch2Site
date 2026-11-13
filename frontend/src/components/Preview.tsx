import { useEffect, useRef, useState } from 'react'
import { morphChildren } from '../lib/morph'

interface Props {
  html: string
  viewport: 'desktop' | 'mobile'
  building: boolean
  onNavigate?: (slug: string) => void
}

const DESKTOP_WIDTH = 1280
const PREVIEW_SHELL =
  '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="script-src \'none\'"></head><body></body></html>'

const pageFromHref = (href: string) => {
  if (!href || href.startsWith('#') || /^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith('//')) return null
  const slug = href.split('#')[0].replace(/^\.?\/?/, '').replace(/\/$/, '')
  return /^[a-z0-9-]*$/.test(slug) ? slug : null
}

export function Preview({ html, viewport, building, onNavigate }: Props) {
  const navigateRef = useRef(onNavigate)
  navigateRef.current = onNavigate
  const paneRef = useRef<HTMLDivElement>(null)
  const [pane, setPane] = useState({ w: DESKTOP_WIDTH, h: 800 })
  const frameRef = useRef<HTMLIFrameElement>(null)
  const loaded = useRef(false)
  const latest = useRef(html)
  const buildingRef = useRef(building)
  buildingRef.current = building

  const apply = (markup: string) => {
    const doc = frameRef.current?.contentDocument
    if (!doc || !doc.body) return false
    const parsed = new DOMParser().parseFromString(markup, 'text/html')
    const before = doc.documentElement.scrollHeight
    doc.documentElement.lang = parsed.documentElement.lang
    doc.documentElement.dir = parsed.documentElement.dir
    morphChildren(doc.head, parsed.head)
    morphChildren(doc.body, parsed.body)
    const after = doc.documentElement.scrollHeight
    if (buildingRef.current && after > before) {
      frameRef.current?.contentWindow?.scrollTo({ top: after, behavior: 'smooth' })
    }
    return true
  }

  useEffect(() => {
    latest.current = html
    if (loaded.current) apply(html)
  }, [html])

  useEffect(() => {
    const el = paneRef.current
    if (!el) return
    const observer = new ResizeObserver(() => setPane({ w: el.clientWidth, h: el.clientHeight }))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const scale = Math.min(1, pane.w / DESKTOP_WIDTH)

  return (
    <div ref={paneRef} dir="ltr" className="flex h-full w-full justify-center overflow-hidden bg-stone-100">
      <iframe
        ref={frameRef}
        title="Live preview"
        sandbox="allow-same-origin allow-scripts"
        srcDoc={PREVIEW_SHELL}
        onLoad={() => {
          loaded.current = true
          apply(latest.current)
          frameRef.current?.contentDocument?.addEventListener('click', (event) => {
            const link = (event.target as Element | null)?.closest?.('a')
            const slug = link ? pageFromHref(link.getAttribute('href') ?? '') : null
            if (slug === null) return
            event.preventDefault()
            navigateRef.current?.(slug)
          })
        }}
        style={
          viewport === 'desktop' && scale < 1
            ? { width: DESKTOP_WIDTH, height: pane.h / scale, transform: `scale(${scale})`, transformOrigin: 'top left', flex: 'none', alignSelf: 'flex-start', marginRight: pane.w - DESKTOP_WIDTH }
            : undefined
        }
        className={
          viewport === 'mobile'
            ? 'my-4 h-[calc(100%-2rem)] w-[390px] rounded-2xl border border-line bg-white shadow-sm'
            : 'h-full w-full bg-white'
        }
      />
    </div>
  )
}
