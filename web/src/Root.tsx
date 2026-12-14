import { useEffect, useState } from 'react'
import App from './App.tsx'
import AdminPage from './components/AdminPage.tsx'

// Two pages, no router needed: the game, and the tier review at #admin.
export default function Root() {
  const [hash, setHash] = useState(() => window.location.hash)
  useEffect(() => {
    const onChange = () => setHash(window.location.hash)
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return hash === '#admin' ? <AdminPage /> : <App />
}
