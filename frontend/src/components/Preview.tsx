import { useEffect, useRef, useState } from 'react'

interface Props {
  html: string
  viewport: 'desktop' | 'mobile'
}

export function Preview({ html, viewport }: Props) {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const [initialHtml] = useState(html)
  const loaded = useRef(false)
  const latest = useRef(html)

  const apply = (markup: string) => {
    const doc = frameRef.current?.contentDocument
    if (!doc || !doc.body) return false
    const parsed = new DOMParser().parseFromString(markup, 'text/html')
    doc.head.innerHTML = parsed.head.innerHTML
    doc.body.innerHTML = parsed.body.innerHTML
    return true
  }

  useEffect(() => {
    latest.current = html
    if (loaded.current) apply(html)
  }, [html])

  return (
    <div className="flex h-full w-full justify-center overflow-hidden bg-stone-100">
      <iframe
        ref={frameRef}
        title="Live preview"
        sandbox="allow-same-origin"
        srcDoc={initialHtml}
        onLoad={() => {
          loaded.current = true
          apply(latest.current)
        }}
        className={
          viewport === 'mobile'
            ? 'my-4 h-[calc(100%-2rem)] w-[390px] rounded-2xl border border-line bg-white shadow-sm'
            : 'h-full w-full bg-white'
        }
      />
    </div>
  )
}
