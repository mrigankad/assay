import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import App from './App'
import './index.css'

createRoot(document.getElementById('root')!).render(
    <StrictMode>
        <BrowserRouter>
            <App />
            <Toaster
                position="bottom-center"
                toastOptions={{
                    duration: 4000,
                    style: { background: '#0E1510', color: '#FFFFFF', borderRadius: 10, fontSize: 14 },
                    success: { iconTheme: { primary: '#C6F432', secondary: '#0E1510' } },
                    error: { iconTheme: { primary: '#C8321F', secondary: '#FFFFFF' } },
                }}
            />
        </BrowserRouter>
    </StrictMode>,
)
