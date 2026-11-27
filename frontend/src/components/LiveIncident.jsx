import { useEffect, useState } from 'react'
import { getAuth, getJSON } from '../api.js'

/** Admin demo control: replay a recorded incident from now, so the outage is live on the real clock. */
export default function LiveIncident() {
  const [state, setState] = useState(null)
  const [pick, setPick] = useState('INC-06')
  const [busy, setBusy] = useState(false)
  const load = () => getJSON('/api/demo/live-incident').then(setState).catch(() => {})
  useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t) }, [])
  const call = async method => {
    setBusy(true)
    try {
      const token = getAuth()?.token
      await fetch('/api/demo/live-incident', { method, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: method === 'POST' ? JSON.stringify({ incident_id: pick }) : undefined })
      await load()
    } finally { setBusy(false) }
  }
  if (!state) return null
  const live = state.live?.active ? state.live : null
  return (
    <div className={`live-ctl ${live ? 'on' : ''}`}>
      <div className="live-head"><i className="dot" /><span>{live ? <>Live incident <b>{live.id}</b> since {live.since.slice(11)}</> : 'Live incident demo'}</span></div>
      {live
        ? <><small>{live.reported}. Ends {live.until.slice(11)}.</small>
            <button className="btn small" disabled={busy} onClick={() => call('DELETE')}>Stop</button></>
        : <div className="live-row">
            <select value={pick} onChange={e => setPick(e.target.value)} aria-label="Incident to replay">
              {state.incidents.map(i => <option key={i.id} value={i.id}>{i.id} · {i.reported.slice(0, 38)}</option>)}
            </select>
            <button className="btn small" disabled={busy} onClick={() => call('POST')}>Start</button>
          </div>}
    </div>
  )
}
