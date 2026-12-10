// The session token lives in an HttpOnly cookie, so the browser must send
// cookies on every request. State-changing requests also echo the readable
// csrf_token cookie in X-CSRF-Token, which blocks cross-site request forgery.
// A 401 sends the user to /login.

const AUTH_PAGES = new Set(['/login', '/signup'])
const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])
const CSRF_COOKIE = 'csrf_token'
const CSRF_HEADER = 'X-CSRF-Token'

const readCookie = (name) =>
  document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`))?.[1] ?? ''

const isUnsafe = (method) => !SAFE_METHODS.has((method || 'GET').toUpperCase())

export const isAuthPage = (pathname = '') => AUTH_PAGES.has(pathname.replace(/\/+$/, ''))

export const redirectToLogin = () => {
  const { pathname, search } = window.location
  if (isAuthPage(pathname)) return
  window.location.href = `/login?redirect=${encodeURIComponent(pathname + search)}`
}

export const withCredentials = (fetchImpl) => async (input, init = {}) => {
  const headers = new Headers(init.headers || input?.headers)
  if (isUnsafe(init.method || input?.method)) headers.set(CSRF_HEADER, readCookie(CSRF_COOKIE))
  const response = await fetchImpl(input, { ...init, headers, credentials: 'include' })
  if (response.status === 401) redirectToLogin()
  return response
}

export const installAxiosAuth = (axiosInstance) => {
  axiosInstance.defaults.withCredentials = true
  axiosInstance.interceptors.request.use((config) => {
    if (isUnsafe(config.method)) config.headers.set(CSRF_HEADER, readCookie(CSRF_COOKIE))
    return config
  })
  axiosInstance.interceptors.response.use(
    (response) => response,
    (error) => {
      if (error?.response?.status === 401) redirectToLogin()
      return Promise.reject(error)
    }
  )
}
