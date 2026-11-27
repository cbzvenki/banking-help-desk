import { useEffect, useState } from 'react'
import { getJSON, postJSON } from '../api.js'
import Answer from '../components/Answer.jsx'

const STATUS = { waiting_for_agent: ['Needs an agent', 'warn'], accepted: ['Accepted', 'info'], agent_replied: ['Replied', 'info'], resolved: ['Resolved', 'good'], cancelled: ['Cancelled', 'bad'] }
const REASON = {
  'customer asked for an agent': 'Asked for a person', 'customer accepted agent offer': 'Accepted offer of a person',
  'customer asked for an action': 'Needs a bank action', 'no guide found': 'No guide answered it', 'card block': 'Card block',
  dispute: 'Charge dispute', 'payment complaint': 'Payment complaint', 'transaction request': 'Transaction request', general: 'General request',
}
/** A readable label for why the chat was handed over (the planner may also give its own short reason). */
const reasonLabel = r => { const t = (r || '').trim(); return REASON[t.toLowerCase()] || (t ? t[0].toUpperCase() + t.slice(1) : 'Handed over') }
const ago = ts => { const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60)); return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : `${Math.round(m / 60)} h ago` }

/** Chats the help desk handed to a person. The engineer sees the conversation (masked), the logged error it matched
 *  with its cause and a ready reply, and the most relevant guides as reply suggestions. */
export default function HandoffInbox({ me, available = true, onCount }) {
  const [data, setData] = useState({ waiting: 0, items: [], on_duty: [] })
  const [error, setError] = useState('')
  const [sel, setSel] = useState(null)
  const [reply, setReply] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => getJSON('/api/handoffs').then(d => { setData(d); onCount?.(d.waiting) }).catch(() => {})
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t) }, [])
  const items = data.items
  const h = items.find(x => x.id === sel) || items[0]
  useEffect(() => { setReply('') }, [h?.id])

  async function accept() {
    if (!h) return
    setBusy(true)
    setError('')
    try { await postJSON(`/api/handoffs/${h.id}/accept`, {}); await load() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  async function send(resolve) {
    if (!h) return
    setBusy(true)
    try {
      if (reply.trim()) await postJSON(`/api/handoffs/${h.id}/reply`, { text: reply })
      if (resolve) await postJSON(`/api/handoffs/${h.id}/resolve`, {})
      setReply('')
      await load()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const duty = (
    <div className={`duty-bar ${available ? '' : 'away'}`}>
      {available
        ? <>You are <b>available</b>. Customers who need a person are offered one while at least one engineer is available{data.on_duty?.length ? ` (on duty now: ${data.on_duty.join(', ')})` : ''}.</>
        : <>You are set to <b>Away</b>. {data.on_duty?.length ? `New chats go to ${data.on_duty.join(', ')}.` : 'No engineer is available, so customers are told that no agent is free instead of being left waiting.'}</>}
    </div>
  )
  if (!items.length) {
    return <div className="eng-page ho-empty">{duty}<div className="card card-pad empty">No customer chats yet. When a customer needs a person and an engineer is available, the chat appears here for you to accept.</div></div>
  }
  const mine = !h.agent || h.agent === me
  const issue = h.matched_issue
  return (
    <div className="eng-page ho-wrap">
    {duty}
    <div className="ho-grid">
      <aside className="card ho-list">
        <div className="card-title" style={{ padding: '12px 14px 4px' }}><h3>Customer chats</h3><span>{data.waiting} waiting</span></div>
        {items.map(x => (
          <button key={x.id} className={`ho-item ${x.id === h.id ? 'on' : ''}`} onClick={() => setSel(x.id)}>
            <div className="row"><b>{x.customer || 'Visitor'}</b><span className={`badge ${STATUS[x.status]?.[1]}`}>{STATUS[x.status]?.[0]}</span></div>
            <div className="small">{x.summary}</div>
            <div className="small muted">{reasonLabel(x.reason)} · {ago(x.ts)}{x.incident ? ` · ${x.incident}` : ''}{x.agent ? ` · ${x.agent === me ? 'you' : x.agent}` : ''}</div>
          </button>
        ))}
      </aside>
      <section className="card ho-chat">
        <div className="card-title ho-head"><h3>{h.customer || 'Visitor'}</h3><span>{h.id} · {reasonLabel(h.reason)}{h.agent ? ` · with ${h.agent === me ? 'you' : h.agent}` : ''}</span></div>
        <div className="ho-convo">
          {h.conversation.map((m, i) => (
            <div key={i} className={`ho-msg ${m.sender === 'customer' ? 'cust' : m.sender.startsWith('agent') ? 'agent' : 'bot'}`}>
              <small>{m.sender === 'customer' ? 'Customer' : m.sender === 'assistant' ? 'Help desk (automatic)' : `You (${m.sender.split(':')[1]})`}</small>
              {m.sender === 'assistant' ? <Answer text={m.text.replace(/\s*\[\d+\]/g, '')} /> : <div>{m.text}</div>}
            </div>
          ))}
        </div>
        {error && <div className="ho-error" role="alert">{error}</div>}
        {h.status === 'resolved' ? <div className="small muted" style={{ padding: 16 }}>Resolved{h.agent ? ` by ${h.agent === me ? 'you' : h.agent}` : ''}.</div>
        : !h.agent ? (
          <div className="ho-accept">
            <div><b>This customer wants to talk to a person</b>
              <p>“{h.summary}”</p>
              <small>When you accept, the customer sees that {me} from INB support has joined the chat.</small></div>
            <button className="btn primary" disabled={busy} onClick={accept}>Accept chat</button>
          </div>
        ) : !mine ? (
          <div className="small muted" style={{ padding: 16 }}>{h.agent} is handling this chat.</div>
        ) : (
          <div className="ho-reply">
            <textarea value={reply} onChange={e => setReply(e.target.value)} rows={4} placeholder="Write to the customer. They see it in their chat." />
            <div className="row">
              <button className="btn primary" disabled={busy || !reply.trim()} onClick={() => send(false)}>Send reply</button>
              <button className="btn" disabled={busy} onClick={() => send(true)}>{reply.trim() ? 'Send and resolve' : 'Mark resolved'}</button>
            </div>
          </div>
        )}
      </section>
      <aside className="ho-side">
        {issue && (
          <div className="card card-pad ho-issue">
            <div className="card-title"><h3>Matches logged issue {issue.incident}{issue.live && <span className="badge bad" style={{ marginLeft: 8 }}>Live now</span>}</h3><span>{issue.window}</span></div>
            <p className="small"><b>Error the customer hit:</b> {issue.error} <span className="muted">({issue.where})</span></p>
            {issue.error_line && <pre className="mono small ho-log">{issue.error_line}</pre>}
            <p className="small"><b>Why:</b> {issue.root_cause}{issue.confidence != null && <span className="muted"> · {Math.round(issue.confidence * 100)}% confidence</span>}</p>
            <p className="small"><b>Affected:</b> {issue.affected.join(', ')}</p>
            <button className="btn small primary" disabled={!mine || !h.agent} onClick={() => setReply(issue.suggested_reply)}>Use suggested reply</button>
          </div>
        )}
        <div className="card card-pad">
          <div className="card-title"><h3>Suggested guides</h3><span>from the help library</span></div>
          {!h.suggested_guides.length && <p className="small muted" style={{ margin: 0 }}>No guide matches this chat closely. Reply in your own words, or check the account in the core banking system.</p>}
          {h.suggested_guides.map(g => (
            <div key={g.id} className="ho-guide">
              <b>{g.title}</b> <span className="small muted">{g.id}</span>
              <ol className="small">{g.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
              <button className="btn small" disabled={!mine || !h.agent} onClick={() => setReply(r => (r ? r + '\n\n' : '') + g.reply)}>Add to reply</button>
            </div>
          ))}
        </div>
      </aside>
    </div>
    </div>
  )
}
