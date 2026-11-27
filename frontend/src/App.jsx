import { useEffect, useState } from 'react'
import { getJSON, setAuth } from './api.js'
import { LogoMark } from './components/Logo.jsx'
import { IconChart, IconChat, IconMap, IconPulse, IconSearch, IconShield, IconTrace } from './components/Icons.jsx'
import AuditLog from './pages/AuditLog.jsx'
import ErrorLog from './pages/ErrorLog.jsx'
import Assistant from './pages/Assistant.jsx'
import Evaluation from './pages/Evaluation.jsx'
import RetrievalLab from './pages/RetrievalLab.jsx'
import LiveIncident from './components/LiveIncident.jsx'
import TraceDrawer from './pages/Traces.jsx'
import Safety from './pages/Safety.jsx'
import Architecture from './pages/Architecture.jsx'

const PAGES = [
  { id: 'assistant', label: 'Help Desk Chat', icon: IconChat, group: 'Product' },
  { id: 'audit', label: 'Audit log', icon: IconTrace, group: 'Operations' },
  { id: 'errors', label: 'Error log', icon: IconPulse, group: 'Operations' },
  { id: 'evaluation', label: 'Evaluation', icon: IconChart, group: 'Quality' },
  { id: 'retrieval', label: 'Retrieval lab', icon: IconSearch, group: 'Quality' },
  { id: 'safety', label: 'Responsible AI', icon: IconShield, group: 'Quality' },
  { id: 'architecture', label: 'Architecture', icon: IconMap, group: 'About' },
]

export default function App({ auth }) {
  const pageOf = () => { const p = location.hash.slice(1).split('/')[0] || 'assistant'; return p === 'traces' ? 'audit' : p === 'incidents' ? 'assistant' : p }   // incident RCA lives in the engineer console only
  const [page, setPage] = useState(pageOf)
  const [status, setStatus] = useState(null)
  const [trace, setTrace] = useState(null)   // trace id whose timing is shown in a drawer
  const [prefill, setPrefill] = useState(null)

  useEffect(() => {
    const onHash = () => setPage(pageOf())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  useEffect(() => {
    const load = () => getJSON('/api/status').then(setStatus).catch(() => setStatus(null))
    load()
    const t = setInterval(load, 15000)
    return () => clearInterval(t)
  }, [])

  const go = id => {
    location.hash = id
    setPage(id)
  }

  let group = null
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark inb"><LogoMark size={40} /></span>
          <div><b>Banking Help Desk</b><small>India National Bank · Admin</small></div>
        </div>
        <div className="portal-links">
          <a href="/customer" target="_blank" rel="noopener">Customer site ↗</a>
          <a href="/engineer" target="_blank" rel="noopener">Engineer console ↗</a>
        </div>
        <nav className="nav" aria-label="Main">
          {PAGES.map(p => {
            const label = p.group !== group ? <div className="nav-label" key={`g-${p.group}`}>{p.group}</div> : null
            group = p.group
            const Icon = p.icon
            return [label, (
              <button key={p.id} className={page === p.id ? 'active' : ''} onClick={() => go(p.id)}>
                <Icon /> {p.label}
              </button>
            )]
          })}
        </nav>
        <LiveIncident />
        <div className="side-user"><span>Signed in as <b>{auth?.user?.name}</b></span><button onClick={() => setAuth(null)}>Sign out</button></div>
        <div className="side-card" aria-live="polite">
          <div><span className={`pulse ${status?.online ? '' : 'off'}`} />{status ? (status.online ? 'Hosted ≤8B endpoint' : 'Offline simulator') : 'Connecting…'}</div>
          {status && <>
            <div className="row"><span>Model</span><b>{status.model}</b></div>
            <div className="row"><span>Embeddings</span><b>{status.embedder}</b></div>
            <div className="row"><span>Library</span><b>{status.documents} guides · {status.topics} topics</b></div>
            <div className="row"><span>Retrieval</span><b>{status.retrieval.replace('_', ' + ')}</b></div>
            <div className="row"><span>Guards</span><b>{status.max_steps} steps · {status.token_budget / 1000}k tok</b></div>
            <div className="row"><span>Cache</span><b>{status.cache.hits} hits / {status.cache.hits + status.cache.misses}</b></div>
          </>}
        </div>
      </aside>
      <main className="main">
        {page === 'assistant' && <Assistant status={status} openTrace={setTrace} prefill={prefill} onPrefillUsed={() => setPrefill(null)} />}
        {page === 'evaluation' && <Evaluation openTrace={setTrace} />}
        {page === 'retrieval' && <RetrievalLab />}
        {page === 'audit' && <AuditLog openTrace={setTrace} />}
        {page === 'errors' && <ErrorLog />}
        {page === 'safety' && <Safety openTrace={setTrace} />}
        {page === 'architecture' && <Architecture status={status} />}
      </main>
      {trace && <TraceDrawer traceId={trace} onClose={() => setTrace(null)} />}
    </div>
  )
}
