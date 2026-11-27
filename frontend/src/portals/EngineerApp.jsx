import { useEffect, useState } from 'react'
import { postJSON, setAuth } from '../api.js'
import { LogoMark } from '../components/Logo.jsx'
import Incidents from '../pages/Incidents.jsx'
import AuthGate from './AuthGate.jsx'
import HandoffInbox from './HandoffInbox.jsx'

const AVAILABLE_KEY = 'inb-eng-available'

/** Support engineer console: customer chats handed to a person (each with its matched log error, cause, suggested reply
 *  and guides) and the incident RCA workspace.
 *  Customer data is masked by the server. */
export default function EngineerApp() {
  return <AuthGate>{auth => <Console auth={auth} />}</AuthGate>
}

function Console({ auth }) {
  const [tab, setTab] = useState(() => (location.hash.slice(1) === 'incidents' ? 'incidents' : 'chats'))
  const [waiting, setWaiting] = useState(0)
  const [available, setAvailable] = useState(() => localStorage.getItem(AVAILABLE_KEY) !== 'away')
  const go = t => { location.hash = t; setTab(t) }

  // heartbeat: customers are only handed to a person while at least one engineer has the console open and is available
  useEffect(() => {
    localStorage.setItem(AVAILABLE_KEY, available ? 'available' : 'away')
    const beat = () => postJSON('/api/agents/presence', { available }).catch(() => {})
    beat()
    const t = setInterval(beat, 15000)
    return () => clearInterval(t)
  }, [available])

  async function signOut() {
    await postJSON('/api/agents/presence', { available: false }).catch(() => {})
    setAuth(null)
  }

  return (
    <div className="eng-shell">
      <header className="eng-top">
        <div className="eng-brand"><LogoMark size={34} /><div><b>INB Support Console</b><small>Banking Help Desk · staff only</small></div></div>
        <nav className="eng-tabs">
          <button className={tab === 'chats' ? 'on' : ''} onClick={() => go('chats')}>Customer chats{waiting > 0 && <span className="tab-badge">{waiting}</span>}</button>
          <button className={tab === 'incidents' ? 'on' : ''} onClick={() => go('incidents')}>Incident RCA</button>
        </nav>
        <div className="eng-user">
          <button className={`duty ${available ? 'on' : ''}`} onClick={() => setAvailable(a => !a)} aria-pressed={available}
                  title={available ? 'New customer chats can come to you. Click to go away.' : 'You are not taking new customer chats. Click to become available.'}>
            <i />{available ? 'Available' : 'Away'}
          </button>
          <span className="mask-pill" title="Account and card numbers, contact details, client IPs and secrets are masked by the server">🔒 Customer data masked</span>
          <span><small>Signed in</small><b>{auth.user.name}</b></span>
          <button className="btn" onClick={signOut}>Sign out</button>
        </div>
      </header>
      <main className="eng-main">
        <div style={{ display: tab === 'chats' ? 'block' : 'none', height: '100%' }}><HandoffInbox me={auth.user.name} available={available} onCount={setWaiting} /></div>
        {tab === 'incidents' && <div className="eng-page"><Incidents console /></div>}
      </main>
    </div>
  )
}
