import { useEffect, useState } from 'react'
import { getJSON } from '../api.js'

const TONE = {
  'Answered from guides': 'good', 'Answered from bank systems': 'good', Greeting: 'muted', 'Asked to clarify': 'info',
  Declined: 'bad', 'No answer in the guides': 'warn', 'No engineer available': 'warn', 'Waiting for an engineer': 'warn',
}
const tone = r => TONE[r] || (r.startsWith('Resolved') || r.startsWith('With engineer') ? 'info' : 'muted')
const ROLE = { customer: 'Customer', engineer: 'Engineer', admin: 'Admin' }
const when = ts => (ts ? new Date(ts * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '–')

/** Admin audit trail: who signed in when, what they asked, and how each question ended. No guide or document content. */
export default function AuditLog({ openTrace }) {
  const [rows, setRows] = useState(null)
  const [q, setQ] = useState('')
  const [error, setError] = useState('')
  const load = () => getJSON('/api/audit?limit=300').then(r => { setRows(r); setError('') }).catch(e => setError(e.message))
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t) }, [])

  const needle = q.trim().toLowerCase()
  const shown = (rows || []).filter(r => !needle || [r.user_name, r.user_id, r.question, r.resolution, r.session, ROLE[r.role]]
    .some(x => (x || '').toLowerCase().includes(needle)))

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow">Monitoring</div>
          <h1>Audit log</h1>
          <p>Every question asked in the customer chat, the engineer console and this dashboard: who asked, when they signed in,
            what they asked (with personal details redacted) and how it ended.</p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <input className="field" placeholder="Filter by user, question or outcome…" value={q} onChange={e => setQ(e.target.value)} style={{ minWidth: 280 }} />
          <button className="btn" onClick={load}>Refresh</button>
        </div>
      </div>
      <div className="card">
        {error && <div className="empty small">{error}</div>}
        {!rows && !error && <div className="empty small">Loading the audit log…</div>}
        {rows && !shown.length && <div className="empty small">{rows.length ? 'No rows match the filter.' : 'Nothing has been asked yet.'}</div>}
        {!!shown.length && (
          <div className="scroll audit-scroll">
            <table className="data audit">
              <thead><tr><th>Asked at</th><th>User</th><th>Role</th><th>Signed in at</th><th>Question</th><th>Resolution</th><th>Session</th></tr></thead>
              <tbody>{shown.map(r => (
                <tr key={r.id}>
                  <td className="nowrap">{when(r.ts)}</td>
                  <td><b>{r.user_name}</b>{r.user_id && <div className="small muted">{r.user_id}</div>}</td>
                  <td>{ROLE[r.role] || r.role}</td>
                  <td className="nowrap">{r.user_id ? when(r.login_ts) : <span className="muted">Not signed in</span>}</td>
                  <td className="q">{r.question}</td>
                  <td><span className={`badge ${tone(r.resolution)}`}>{r.resolution}</span>
                    {r.trace_id && openTrace && <button className="link-btn" onClick={() => openTrace(r.trace_id)}>timing</button>}</td>
                  <td className="mono small muted">{(r.session || '').slice(0, 10)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
