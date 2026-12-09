import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import axios from 'axios'

// Send cookies on every request so HttpOnly session tokens work.
axios.defaults.withCredentials = true
const originalFetch = window.fetch
window.fetch = (input, init = {}) => {
  const next = { ...init, credentials: 'include' }
  return originalFetch(input, next)
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
