import { describe, it, expect, vi, beforeEach } from 'vitest'
import axios from 'axios'
import { installAxiosAuth, isAuthPage, withCredentials } from './httpAuth.js'

const setLocation = (pathname = '/dashboard', search = '') => {
  Object.defineProperty(window, 'location', {
    value: { pathname, search, href: pathname + search },
    writable: true,
  })
}

const setCookie = (cookie) => {
  Object.defineProperty(document, 'cookie', {
    value: cookie,
    writable: true,
    configurable: true,
  })
}

const failingAxios = (url) => axios.create({
  adapter: () => Promise.reject({
    config: { url },
    response: { status: 401 },
  }),
})

const echoAxios = () => axios.create({
  adapter: (config) => Promise.resolve({
    data: config.headers.get('X-CSRF-Token') || null,
    status: 200,
    statusText: 'OK',
    headers: {},
    config,
  }),
})

describe('cookie requests', () => {
  beforeEach(() => {
    setLocation('/issues', '?state=open')
    setCookie('csrf_token=token123')
  })

  it('sends credentials on every fetch', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 200 })

    await withCredentials(fetchMock)('/api/issues')

    const init = fetchMock.mock.calls[0][1]
    expect(init.credentials).toBe('include')
    expect(init.headers.get('X-CSRF-Token')).toBeNull()
  })

  it('sends the CSRF header on a fetch write', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 200 })

    await withCredentials(fetchMock)('/api/settings/update', { method: 'POST' })

    const init = fetchMock.mock.calls[0][1]
    expect(init.headers.get('X-CSRF-Token')).toBe('token123')
  })

  it('enables credentials on axios', () => {
    const instance = axios.create()

    installAxiosAuth(instance)

    expect(instance.defaults.withCredentials).toBe(true)
  })

  it('sends the CSRF header on an axios write', async () => {
    const instance = echoAxios()
    installAxiosAuth(instance)

    const response = await instance.post('/api/settings/update', {})

    expect(response.data).toBe('token123')
  })

  it('does not send the CSRF header on an axios read', async () => {
    const instance = echoAxios()
    installAxiosAuth(instance)

    const response = await instance.get('/api/issues')

    expect(response.data).toBeNull()
  })
})

describe('expired session redirect', () => {
  beforeEach(() => setLocation('/issues', '?state=open'))

  it('redirects on a 401 fetch and keeps the target', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ status: 401 })

    await withCredentials(fetchMock)('/api/issues')

    expect(window.location.href).toBe('/login?redirect=%2Fissues%3Fstate%3Dopen')
  })

  it('redirects on a 401 axios response', async () => {
    const instance = failingAxios('/api/settings')
    installAxiosAuth(instance)

    await expect(instance.get('/api/settings')).rejects.toBeTruthy()

    expect(window.location.href).toBe('/login?redirect=%2Fissues%3Fstate%3Dopen')
  })
})

describe('login pages', () => {
  it('recognises login and signup pages', () => {
    expect(isAuthPage('/login')).toBe(true)
    expect(isAuthPage('/login/')).toBe(true)
    expect(isAuthPage('/signup')).toBe(true)
    expect(isAuthPage('/dashboard')).toBe(false)
  })

  it('keeps a failed sign-in on the login page', async () => {
    setLocation('/login', '')
    const fetchMock = vi.fn().mockResolvedValue({ status: 401 })

    await withCredentials(fetchMock)('/auth/login')

    expect(window.location.href).toBe('/login')
  })
})
