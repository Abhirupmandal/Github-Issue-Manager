import { describe, it, expect, vi, beforeEach } from 'vitest'
import axios from 'axios'
import { installAxiosAuth, withCredentials } from './httpAuth.js'

const setLocation = (pathname = '/dashboard', search = '') => {
  Object.defineProperty(window, 'location', {
    value: { pathname, search, href: pathname + search },
    writable: true,
  })
}

describe('fetch credentials and 401 redirect', () => {
  beforeEach(() => setLocation('/issues', '?state=open'))

  it('sends credentials on every fetch', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 200 })

    await withCredentials(fetchMock)('/api/issues')

    expect(fetchMock).toHaveBeenCalledWith('/api/issues', { credentials: 'include' })
    expect(window.location.href).toBe('/issues?state=open')
  })

  it('redirects to login and preserves the target on 401', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 401 })

    await withCredentials(fetchMock)('/api/issues')

    expect(window.location.href).toBe('/login?redirect=%2Fissues%3Fstate%3Dopen')
  })

  it('does not redirect for a 401 from an auth endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 401 })

    await withCredentials(fetchMock)('/auth/me')

    expect(window.location.href).toBe('/issues?state=open')
  })
})

describe('axios credentials and 401 redirect', () => {
  beforeEach(() => setLocation('/settings'))

  it('enables credentials and redirects on 401', async () => {
    const instance = axios.create({
      adapter: () => Promise.reject({
        config: { url: '/api/settings' },
        response: { status: 401 },
      }),
    })
    installAxiosAuth(instance)

    await expect(instance.get('/api/settings')).rejects.toBeTruthy()

    expect(instance.defaults.withCredentials).toBe(true)
    expect(window.location.href).toBe('/login?redirect=%2Fsettings')
  })

  it('does not redirect for a 401 from an auth endpoint', async () => {
    const instance = axios.create({
      adapter: () => Promise.reject({
        config: { url: '/auth/me' },
        response: { status: 401 },
      }),
    })
    installAxiosAuth(instance)

    await expect(instance.get('/auth/me')).rejects.toBeTruthy()

    expect(window.location.href).toBe('/settings')
  })
})
