import { Fragment } from 'react'

export interface Segment {
  text: string
  bold: boolean
}

export type Block =
  | { kind: 'p'; lines: Segment[][] }
  | { kind: 'ul' | 'ol'; items: Segment[][] }

const BULLET = /^\s*[-*•]\s+/
const NUMBER = /^\s*\d+[.)]\s+/

export function segments(line: string): Segment[] {
  const parts = line.split(/\*\*(.+?)\*\*/g)
  return parts
    .map((text, index) => ({ text, bold: index % 2 === 1 }))
    .filter((part) => part.text.length > 0)
}

export function parseRichText(text: string): Block[] {
  const blocks: Block[] = []
  for (const line of text.replace(/\r/g, '').split('\n')) {
    const kind = BULLET.test(line) ? 'ul' : NUMBER.test(line) ? 'ol' : line.trim() ? 'p' : null
    const last = blocks[blocks.length - 1]
    if (kind === null) {
      if (last) blocks.push({ kind: 'p', lines: [] })
      continue
    }
    if (kind === 'p') {
      if (last?.kind === 'p') last.lines.push(segments(line))
      else blocks.push({ kind: 'p', lines: [segments(line)] })
      continue
    }
    const item = segments(line.replace(kind === 'ul' ? BULLET : NUMBER, ''))
    if (last?.kind === kind) last.items.push(item)
    else blocks.push({ kind, items: [item] })
  }
  return blocks.filter((block) => (block.kind === 'p' ? block.lines.length > 0 : block.items.length > 0))
}

function Line({ parts }: { parts: Segment[] }) {
  return (
    <>
      {parts.map((part, index) => (part.bold ? <strong key={index}>{part.text}</strong> : <Fragment key={index}>{part.text}</Fragment>))}
    </>
  )
}

export function RichText({ text }: { text: string }) {
  return (
    <div className="space-y-2">
      {parseRichText(text).map((block, index) => {
        if (block.kind === 'p') {
          return (
            <p key={index}>
              {block.lines.map((line, row) => (
                <Fragment key={row}>
                  {row > 0 && <br />}
                  <Line parts={line} />
                </Fragment>
              ))}
            </p>
          )
        }
        const List = block.kind
        return (
          <List key={index} className={(block.kind === 'ul' ? 'list-disc' : 'list-decimal') + ' space-y-1 ps-5'}>
            {block.items.map((item, row) => (
              <li key={row}>
                <Line parts={item} />
              </li>
            ))}
          </List>
        )
      })}
    </div>
  )
}
