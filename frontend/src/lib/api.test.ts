// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { claimPrivateLink, forgetProject, ownerToken, privateLink, rememberedProject, rememberProject, storedProjects } from './api'

describe('saved sites', () => {
  beforeEach(() => {
    localStorage.clear()
    window.location.hash = ''
  })

  it('keeps earlier sites when a new one is created', () => {
    rememberProject('first', 'token-1')
    rememberProject('second', 'token-2')
    expect(rememberedProject()).toBe('second')
    expect(ownerToken('first')).toBe('token-1')
    expect(ownerToken('second')).toBe('token-2')
  })

  it('opening a saved site does not lose its token', () => {
    rememberProject('first', 'token-1')
    rememberProject('first')
    expect(ownerToken('first')).toBe('token-1')
  })

  it('reads the site saved by the older version of the app', () => {
    localStorage.setItem('sketch2site.project', 'old')
    localStorage.setItem('sketch2site.project.orders-token', 'old-token')
    expect(storedProjects()).toEqual([{ id: 'old', token: 'old-token' }])
  })

  it('claims a private link and removes it from the address bar', () => {
    window.location.hash = '#project=shared&key=shared-token'
    expect(claimPrivateLink()).toBe('shared')
    expect(ownerToken('shared')).toBe('shared-token')
    expect(window.location.hash).toBe('')
  })

  it('builds a private link that can be claimed', () => {
    rememberProject('site', 'a+b/c')
    window.location.hash = new URL(privateLink('site')).hash
    localStorage.clear()
    expect(claimPrivateLink()).toBe('site')
    expect(ownerToken('site')).toBe('a+b/c')
  })

  it('forgets a deleted site', () => {
    rememberProject('first', 'token-1')
    forgetProject('first')
    expect(storedProjects()).toEqual([])
    expect(rememberedProject()).toBeNull()
  })
})
