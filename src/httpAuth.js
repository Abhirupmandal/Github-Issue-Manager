import { isAuthEndpoint, redirectToLogin } from './authGate.js'

export const handleUnauthorized = (url = '') => {
  if (!isAuthEndpoint(url)) redirectToLogin()
}

export const withCredentials = (fetchImpl) => async (input, init = {}) => {
  const response = await fetchImpl(input, { ...init, credentials: 'include' })
  if (response.status === 401) {
    handleUnauthorized(typeof input === 'string' ? input : input?.url)
  }
  return response
}

export const installAxiosAuth = (axiosInstance) => {
  axiosInstance.defaults.withCredentials = true
  axiosInstance.interceptors.response.use(
    (response) => response,
    (error) => {
      if (error?.response?.status === 401) handleUnauthorized(error.config?.url)
      return Promise.reject(error)
    }
  )
}
