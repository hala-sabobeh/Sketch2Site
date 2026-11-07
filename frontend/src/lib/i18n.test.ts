import { describe, expect, it } from 'vitest'
import { ARABIC, translate } from './i18n'

const sources = import.meta.glob(['../components/*.tsx', '../App.tsx'], { query: '?raw', eager: true, import: 'default' }) as Record<string, string>

function usedTexts(source: string): string[] {
  const texts: string[] = []
  for (const match of source.matchAll(/\bt\(\s*(?:'((?:[^'\\]|\\.)*)'|"([^"]*)")/g)) texts.push(match[1] ?? match[2])
  return texts
}

describe('translations', () => {
  it('covers every interface text', () => {
    const missing = Object.values(sources).flatMap(usedTexts).map((text) => text.replace(/\\'/g, "'")).filter((text) => !(text in ARABIC))
    expect(missing).toEqual([])
    expect(Object.values(sources).flatMap(usedTexts).length).toBeGreaterThan(50)
  })

  it('keeps every placeholder in the Arabic text', () => {
    for (const [english, arabic] of Object.entries(ARABIC)) {
      const names = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort()
      expect(names(arabic), english).toEqual(names(english))
    }
  })

  it('fills in values and falls back to English for unknown text', () => {
    expect(translate('ar', 'Live at {url}', { url: 'x' })).toBe('الموقع يعمل على x')
    expect(translate('en', 'Live at {url}', { url: 'x' })).toBe('Live at x')
    expect(translate('ar', 'A message from the server')).toBe('A message from the server')
  })
})
