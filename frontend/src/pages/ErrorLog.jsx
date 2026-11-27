import { useEffect, useState } from 'react'
import { getJSON } from '../api.js'
import { Stat } from '../components/Charts.jsx'

const SEV = { critical: 'bad', high: 'bad', medium: 'warn', low: 'muted' }
const when = ts => (ts ? new Date(ts * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '–')

/** Admin error log: the app's own failures and degraded answers, classified by category and severity. */
export default function ErrorLog() {
  const [data, setData] = useState(null)
  const [cat, setCat] = useState('')
  const [error, setError] = useState('')
  const load = () => getJSON(`/api/errors?limit=200${cat ? `&category=${cat}` : ''}`).then(d => { setData(d); setError('') }).catch(e => setError(e.message))
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t) }, [cat])   // eslint-disable-line react-hooks/exhaustive-deps

  const label = Object.fromEntries((data?.categories || []).map(c => [c.category, c.label]))
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow">Monitoring</div>
          <h1>Error log</h1>
          <p>Every failure or degraded answer, classified by category and severity. Personal details are redacted.
            Also written to <code>.state/logs/errors.log</code>; <code>python -m eval.error_report</code> turns it into the error report.</p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          {cat && <button className="btn" onClick={() => setCat('')}>Show all</button>}
          <button className="btn" onClick={load}>Refresh</button>
        </div>
      </div>
      {error && <div className="card empty small">{error}</div>}
      {!data && !error && <div className="card empty small">Loading the error log…</div>}
      {data && <div className="grid">
        <div className="grid errlog-stats">
          <Stat label="Errors logged" value={data.total} sub="all time" />
          {['critical', 'high', 'medium', 'low'].map(s => <Stat key={s} label={s[0].toUpperCase() + s.slice(1)} value={data.by_severity[s]} sub="severity" />)}
        </div>
        <div className="card">
          <div className="card-head" style={{ padding: '14px 16px 4px' }}><b>Classification</b> <span className="small muted">click a row to filter the list below</span></div>
          <table className="data errlog-cats">
            <thead><tr><th>Category</th><th>Severity</th><th>Count</th><th>Last seen</th><th>What it means</th><th>What the app does</th></tr></thead>
            <tbody>{data.categories.map(c => (
              <tr key={c.category} className={`clickable ${cat === c.category ? 'sel' : ''}`} onClick={() => setCat(cat === c.category ? '' : c.category)}>
                <td><b>{c.label}</b></td>
                <td><span className={`badge ${SEV[c.severity]}`}>{c.severity}</span></td>
                <td className="num">{c.count}</td>
                <td className="nowrap small">{when(c.last)}</td>
                <td className="small">{c.meaning}</td>
                <td className="small muted">{c.handling}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <div className="card">
          <div className="card-head" style={{ padding: '14px 16px 4px' }}><b>Recent errors</b>{cat && <span className="small muted"> · {label[cat]}</span>}</div>
          {!data.recent.length ? <div className="empty small">No errors logged{cat ? ' in this category' : ''}.</div> : (
            <div className="scroll audit-scroll">
              <table className="data audit">
                <thead><tr><th>When</th><th>Category</th><th>Severity</th><th>Where</th><th>Message</th><th>Session</th></tr></thead>
                <tbody>{data.recent.map(r => (
                  <tr key={r.id}>
                    <td className="nowrap">{when(r.ts)}</td>
                    <td>{r.label}</td>
                    <td><span className={`badge ${SEV[r.severity]}`}>{r.severity}</span></td>
                    <td className="mono small">{r.source}</td>
                    <td className="q">{r.message}</td>
                    <td className="mono small muted">{(r.session || '').slice(0, 10)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </div>
      </div>}
    </div>
  )
}
