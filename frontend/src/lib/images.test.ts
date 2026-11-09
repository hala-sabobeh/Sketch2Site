import { describe, expect, it } from 'vitest'
import { splitAttachments, withAttachments } from './images'

const URL_A = '/api/public/images/abc/0123456789abcdef0123456789abcdef.png'
const URL_B = '/api/public/images/abc/fedcba9876543210fedcba9876543210.webp'

describe('chat image attachments', () => {
  it('round-trips text and images the way the server stores them', () => {
    const stored = withAttachments('make it like this', [URL_A, URL_B])
    expect(stored).toBe(`make it like this\n[image] ${URL_A}\n[image] ${URL_B}`)
    expect(splitAttachments(stored)).toEqual({ text: 'make it like this', images: [URL_A, URL_B] })
  })

  it('handles an image without text', () => {
    expect(splitAttachments(withAttachments('', [URL_A]))).toEqual({ text: '', images: [URL_A] })
  })

  it('leaves ordinary text and other addresses alone', () => {
    const text = 'Add this photo to the page: ' + URL_A + '\n[image] https://x.test/a.png'
    expect(splitAttachments(text)).toEqual({ text, images: [] })
  })
})
