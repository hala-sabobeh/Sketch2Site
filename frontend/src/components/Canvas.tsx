import { useEffect, useRef } from 'react'
import {
  Tldraw,
  getSnapshot,
  loadSnapshot,
  renderPlaintextFromRichText,
  type Editor,
  type TLEditorSnapshot,
  type TLShape,
} from 'tldraw'
import 'tldraw/tldraw.css'
import type { ConnState, ProjectSocket } from '../hooks/useProjectSocket'

const SEND_DELAY_MS = 80
const IDLE_DELAY_MS = 1500
const MAX_POINTS = 64

interface Props {
  conn: ConnState
  send: ProjectSocket['send']
  setHandlers: ProjectSocket['setCanvasHandlers']
  licenseKey?: string
}

function shapeText(editor: Editor, shape: TLShape): string {
  const props = shape.props as { richText?: Parameters<typeof renderPlaintextFromRichText>[1]; name?: string }
  if (props.richText) return renderPlaintextFromRichText(editor, props.richText)
  return props.name ?? ''
}

function shapePoints(editor: Editor, shape: TLShape, x: number, y: number, w: number, h: number) {
  if (shape.type !== 'draw' && shape.type !== 'line') return []
  const vertices = editor.getShapePageTransform(shape).applyToPoints(editor.getShapeGeometry(shape).vertices)
  const step = Math.max(1, Math.ceil(vertices.length / MAX_POINTS))
  return vertices
    .filter((_, i) => i % step === 0 || i === vertices.length - 1)
    .map((p) => [w > 0 ? (p.x - x) / w : 0, h > 0 ? (p.y - y) / h : 0])
}

function toBackendShapes(editor: Editor) {
  return editor.getCurrentPageShapesSorted().flatMap((shape) => {
    const bounds = editor.getShapePageBounds(shape)
    if (!bounds) return []
    const props = shape.props as { geo?: string; size?: string }
    return [
      {
        id: shape.id,
        kind: shape.type,
        geo: props.geo ?? null,
        x: bounds.x,
        y: bounds.y,
        w: bounds.w,
        h: bounds.h,
        text: shapeText(editor, shape),
        size: props.size ?? null,
        points: shapePoints(editor, shape, bounds.x, bounds.y, bounds.w, bounds.h),
      },
    ]
  })
}

async function pagePng(editor: Editor): Promise<string | undefined> {
  const ids = [...editor.getCurrentPageShapeIds()]
  if (!ids.length) return undefined
  try {
    const { blob } = await editor.toImage(ids, { format: 'png', background: true, scale: 1, pixelRatio: 1 })
    return await new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = () => reject(reader.error)
      reader.readAsDataURL(blob)
    })
  } catch {
    return undefined
  }
}

function replaceDocument(editor: Editor, doc: unknown | null) {
  editor.store.mergeRemoteChanges(() => {
    if (doc) loadSnapshot(editor.store, { document: doc as TLEditorSnapshot['document'] })
    else editor.deleteShapes([...editor.getCurrentPageShapeIds()])
  })
}

export function Canvas({ conn, send, setHandlers, licenseKey }: Props) {
  const flushRef = useRef<() => void>(() => undefined)

  useEffect(() => {
    if (conn === 'open') flushRef.current()
  }, [conn])

  const onMount = (editor: Editor) => {
    let seq = 0
    let unsent = false
    let loaded = false
    let sendTimer: number | undefined
    let idleTimer: number | undefined

    const sendShapes = () => {
      seq += 1
      unsent = !send({ type: 'shapes.snapshot', seq, shapes: toBackendShapes(editor) })
    }

    const reportIdle = async () => {
      const sentSeq = seq
      const png = await pagePng(editor)
      if (sentSeq !== seq) return
      send({ type: 'canvas.idle', seq, png, doc: getSnapshot(editor.store).document })
    }

    flushRef.current = () => {
      if (unsent) sendShapes()
    }

    const stopListening = editor.store.listen(
      () => {
        window.clearTimeout(sendTimer)
        window.clearTimeout(idleTimer)
        sendTimer = window.setTimeout(sendShapes, SEND_DELAY_MS)
        idleTimer = window.setTimeout(reportIdle, IDLE_DELAY_MS)
      },
      { source: 'user', scope: 'document' },
    )

    setHandlers({
      onSessionState: (doc) => {
        if (!loaded && doc) replaceDocument(editor, doc)
        loaded = true
      },
      onCanvasLoad: (doc) => {
        window.clearTimeout(sendTimer)
        window.clearTimeout(idleTimer)
        replaceDocument(editor, doc)
        loaded = true
      },
    })

    return () => {
      stopListening()
      window.clearTimeout(sendTimer)
      window.clearTimeout(idleTimer)
      flushRef.current = () => undefined
      setHandlers(null)
    }
  }

  return (
    <div className="absolute inset-0">
      <Tldraw onMount={onMount} licenseKey={licenseKey} />
    </div>
  )
}
