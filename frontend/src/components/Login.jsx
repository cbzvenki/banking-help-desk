import { useState } from 'react'
import { login } from '../api.js'
import { Logo } from './Logo.jsx'

const COPY = {
  customer: { title: 'Log in to Internet Banking', id: 'Customer ID', hint: 'e.g. INB1001', demo: [['INB1001', 'Customer@123'], ['INB1002', 'Customer@123'], ['INB1003', 'Customer@123']] },
  engineer: { title: 'Support Console sign-in', id: 'Employee ID', hint: 'e.g. eng.arjun', demo: [['eng.arjun', 'Engineer@123'], ['eng.kavya', 'Engineer@123']] },
  admin: { title: 'Help Desk Admin sign-in', id: 'Admin ID', hint: 'admin', demo: [['admin', 'Admin@123']] },
}

/** Sign-in form for one portal. Each portal accepts only its own users (checked on the server). */
export default function Login({ portal, onDone, onCancel, compact = false }) {
  const c = COPY[portal]
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const data = await login(username, password)
      onDone?.(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className={`login-card ${compact ? 'compact' : ''}`} onSubmit={submit}>
      {!compact && <Logo size={44} sub={portal === 'customer' ? undefined : portal === 'engineer' ? 'Support Console · staff only' : 'Banking Help Desk · Admin'} />}
      <h2>{c.title}</h2>
      <label>{c.id}<input autoFocus value={username} onChange={e => setUsername(e.target.value)} placeholder={c.hint} autoComplete="username" required /></label>
      <label>Password<input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" required /></label>
      {error && <div className="login-error" role="alert">{error}</div>}
      <button className="inb-btn primary" disabled={busy}>{busy ? 'Signing in…' : 'Log in'}</button>
      {onCancel && <button type="button" className="inb-btn ghost" onClick={onCancel}>Cancel</button>}
      <div className="login-note">
        <b>Never share your password, PIN or OTP.</b> INB staff will never ask for them.
        <div className="demo-creds">Demo sign-in: {c.demo.map(([u, p]) => (
          <button type="button" key={u} onClick={() => { setUsername(u); setPassword(p) }}><code>{u}</code></button>
        ))} <span>password <code>{c.demo[0][1]}</code></span></div>
      </div>
    </form>
  )
}
