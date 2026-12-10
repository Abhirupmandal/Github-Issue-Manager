import { describe, it, expect, vi, beforeEach } from 'vitest'
import { isAuthEndpoint, isAuthPage, redirectToLogin } from './authGate.js'

describe('authGate', () => {
  beforeEach(() => {
    Object.defineProperty(window, 'location', {
      value: { href: '' },
      writable: true,
    })
  })

  it('treats /auth/ URLs as auth endpoints', () => {
    expect(isAuthEndpoint('http://localhost:5000/auth/login')).toBe(true)
    expect(isAuthEndpoint('http://localhost:5000/auth/me')).toBe(true)
  })

  it('does not treat API URLs as auth endpoints', () => {
    expect(isAuthEndpoint('http://localhost:5000/api/issues')).toBe(false)
  })

  it('redirects to /login with redirect target', () => {
    window.location.pathname = '/dashboard'
    window.location.search = ''
    redirectToLogin()
    expect(window.location.href).toBe('/login?redirect=%2Fdashboard')
  })

  it('does not redirect on login page', () => {
    window.location.pathname = '/login'
    window.location.search = ''
    const before = window.location.href
    redirectToLogin()
    expect(window.location.href).toBe(before)
  })

  it('identifies auth pages', () => {
    expect(isAuthPage('/login')).toBe(true)
    expect(isAuthPage('/login/')).toBe(true)
    expect(isAuthPage('/signup')).toBe(true)
    expect(isAuthPage('/dashboard')).toBe(false)
  })
})