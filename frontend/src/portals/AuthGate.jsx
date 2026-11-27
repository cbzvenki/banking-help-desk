import { useEffect, useState } from 'react'
import { getAuth, portal } from '../api.js'
import Login from '../components/Login.jsx'

/** Shows the portal's sign-in page until a user of the right role is signed in. */
export default function AuthGate({ children }) {
  const [auth, setAuth] = useState(getAuth)
  useEffect(() => {
    const on = () => setAuth(getAuth())
    window.addEventListener('inb-auth', on)
    return () => window.removeEventListener('inb-auth', on)
  }, [])
  if (!auth || auth.user?.role !== portal) {
    return <div className={`login-page ${portal}`}><Login portal={portal} /></div>
  }
  return children(auth)
}
