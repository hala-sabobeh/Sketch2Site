// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { morphChildren } from './morph'

function parse(html: string) {
  return new DOMParser().parseFromString(html, 'text/html').body
}

describe('morphChildren', () => {
  let body: HTMLElement

  beforeEach(() => {
    document.body.innerHTML = `
      <h1 data-id="title">Old</h1>
      <iframe data-id="cart" src="/w#one" sandbox="allow-scripts"></iframe>
      <p data-id="note">Note</p>`
    body = document.body
  })

  it('keeps a widget element when only other content changes', () => {
    const frame = body.querySelector('iframe')
    morphChildren(body, parse(`<h1 data-id="title">New</h1><iframe data-id="cart" src="/w#one" sandbox="allow-scripts"></iframe><p data-id="note">Note</p>`))
    expect(body.querySelector('h1')?.textContent).toBe('New')
    expect(body.querySelector('iframe')).toBe(frame)
  })

  it('keeps a widget element when a section is added before it', () => {
    const frame = body.querySelector('iframe')
    morphChildren(body, parse(`<h1 data-id="title">Old</h1><p data-id="added">Added</p><iframe data-id="cart" src="/w#one" sandbox="allow-scripts"></iframe><p data-id="note">Note</p>`))
    expect(body.querySelector('iframe')).toBe(frame)
    expect(body.children[1].textContent).toBe('Added')
  })

  it('replaces a widget when its code changes', () => {
    const frame = body.querySelector('iframe')
    morphChildren(body, parse(`<h1 data-id="title">Old</h1><iframe data-id="cart" src="/w#two" sandbox="allow-scripts"></iframe><p data-id="note">Note</p>`))
    expect(body.querySelector('iframe')).not.toBe(frame)
    expect(body.querySelector('iframe')?.getAttribute('src')).toBe('/w#two')
    expect(body.querySelectorAll('iframe')).toHaveLength(1)
  })

  it('updates attributes and removes content that is gone', () => {
    morphChildren(body, parse(`<h1 data-id="title" class="big">Old</h1>`))
    expect(body.children).toHaveLength(1)
    expect(body.querySelector('h1')?.className).toBe('big')
  })

  it('moves a section without duplicating it', () => {
    morphChildren(body, parse(`<p data-id="note">Note</p><h1 data-id="title">Old</h1>`))
    expect(Array.from(body.children).map((child) => child.getAttribute('data-id'))).toEqual(['note', 'title'])
  })

  it('produces the same page as the new markup', () => {
    const next = parse(`<main data-id="a"><section data-id="b"><h2>One</h2>text<em>two</em></section></main>`)
    morphChildren(body, next)
    expect(body.innerHTML).toBe(next.innerHTML)
  })
})
