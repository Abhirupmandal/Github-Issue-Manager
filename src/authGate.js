export const isAuthEndpoint = (url) => typeof url === 'string' && url.includes('/auth/')

export const isAuthPage = (pathname) => {
  const normalized = pathname.replace(/\/+$/, '') || '/'
  return normalized === '/login' || normalized === '/signup'
}

export const redirectToLogin = () => {
  if (typeof window === 'undefined') return
  const { pathname, search } = window.location
  if (isAuthPage(pathname)) return
  const target = pathname + search
  window.location.href = `/login?redirect=${encodeURIComponent(target)}`
}