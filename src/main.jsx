import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import axios from 'axios'
import { installAxiosAuth, withCredentials } from './httpAuth.js'

// Send cookies on every request so HttpOnly session tokens work.
installAxiosAuth(axios)
window.fetch = withCredentials(window.fetch)

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
