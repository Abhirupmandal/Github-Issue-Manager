import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import axios from 'axios'
import { installAxiosAuth, withCredentials } from './httpAuth.js'

// Send the session cookie on every request. Bind fetch so it keeps its window context.
installAxiosAuth(axios)
window.fetch = withCredentials(window.fetch.bind(window))

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
