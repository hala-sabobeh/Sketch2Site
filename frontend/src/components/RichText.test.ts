import { describe, expect, it } from 'vitest'
import { parseRichText, segments } from './RichText'

describe('parseRichText', () => {
  it('turns dash lines into a list and keeps the text around it', () => {
    expect(parseRichText('Three steps:\n- **Cost** first\n- Margin\nThen compare.')).toEqual([
      { kind: 'p', lines: [[{ text: 'Three steps:', bold: false }]] },
      { kind: 'ul', items: [[{ text: 'Cost', bold: true }, { text: ' first', bold: false }], [{ text: 'Margin', bold: false }]] },
      { kind: 'p', lines: [[{ text: 'Then compare.', bold: false }]] },
    ])
  })

  it('reads numbered lists and Arabic text', () => {
    const blocks = parseRichText('1. احسب التكلفة\n2) قارن بالسوق')
    expect(blocks).toEqual([{ kind: 'ol', items: [[{ text: 'احسب التكلفة', bold: false }], [{ text: 'قارن بالسوق', bold: false }]] }])
  })

  it('splits paragraphs on blank lines and keeps plain text unchanged', () => {
    expect(parseRichText('Tokyo.')).toEqual([{ kind: 'p', lines: [[{ text: 'Tokyo.', bold: false }]] }])
    expect(parseRichText('a\n\nb').map((block) => block.kind)).toEqual(['p', 'p'])
  })

  it('treats markup as text, never as HTML', () => {
    expect(segments('<img src=x onerror=alert(1)> **hi**')).toEqual([
      { text: '<img src=x onerror=alert(1)> ', bold: false },
      { text: 'hi', bold: true },
    ])
  })

  it('leaves an unfinished bold marker as text while the reply streams in', () => {
    expect(segments('price is **12')).toEqual([{ text: 'price is **12', bold: false }])
  })
})
