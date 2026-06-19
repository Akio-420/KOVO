import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { ThemeProvider } from './context/ThemeContext'
import App from './App'
import AuthGate from './components/AuthGate'
import { installFetchAuth } from './lib/auth'
import './index.css'

// Attach the bearer token to every /api request (and handle 401s) before any
// component mounts.
installFetchAuth()

ReactDOM.createRoot(document.getElementById('root')).render(
  <BrowserRouter basename="/dashboard">
    <ThemeProvider>
      <AuthGate>
        <App />
      </AuthGate>
    </ThemeProvider>
  </BrowserRouter>
)
