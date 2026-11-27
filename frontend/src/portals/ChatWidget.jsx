import { useEffect, useRef, useState } from 'react'
import { getJSON, newSession, sessionId as initialSession, streamChat, withToken } from '../api.js'
import { byTime, useAgentReplies } from '../components/agentReplies.js'
import Answer from '../components/Answer.jsx'
import { IconSend, IconX } from '../components/Icons.jsx'
import { LogoMark } from '../components/Logo.jsx'

const PROGRESS = {
  guard: 'Checking your message…', plan: 'Understanding your question…', tool_call: 'Looking this up…',
  draft: 'Writing a reply…', critique: 'Double-checking the answer…',
}
// [short chip label, the question it sends]
const GENERAL = [['UPI failed, money debited', 'My UPI payment failed but money was debited'], ['Block a lost debit card', 'How do I block a lost debit card?'],
  ['Is UPI down?', 'Is UPI down right now?'], ['Home loan EMI', 'Home loan EMI for 20 lakh at 8.5%']]

/** The customer chat: a floating help-desk panel on the bank's website. */
export default function ChatWidget({ auth, accounts, ask, onLogin }) {
  const [open, setOpen] = useState(false)
  const [session, setSession] = useState(initialSession)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [guide, setGuide] = useState(null)   // { at: message index, id } of the guide shown inside the chat
  const [guides, setGuides] = useState({})   // guide id -> its content (or { error })
  const scroller = useRef(null)
  const signedIn = useRef(!!auth)

  useEffect(() => {   // keep the latest question in view at the top, with the start of its answer below it
    const el = scroller.current
    if (!el) return
    const kids = [...el.children]
    let i = kids.length - 1
    if (i > 0 && kids[i].classList.contains('bot')) i--
    const target = kids[i]
    el.scrollTo({ top: target ? Math.max(0, target.offsetTop - 10) : el.scrollHeight, behavior: 'smooth' })
  }, [messages, open])
  useEffect(() => {   // signing in or out starts a fresh conversation
    if (signedIn.current === !!auth) return
    signedIn.current = !!auth
    setSession(newSession())
    setMessages(auth ? [{ role: 'note', text: `You're logged in as ${auth.user.name}. You can now ask about your own accounts and transactions.` }] : [])
  }, [auth])
  useEffect(() => {
    if (!ask) return
    setOpen(true)
    if (ask.q) setTimeout(() => send(ask.q), 80)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ask])

  // a guide opens inside the chat, under the answer that cited it, so the conversation never leaves the screen
  function showGuide(at, src) {
    if (!src?.id) return
    if (guide && guide.at === at && guide.id === src.id) { setGuide(null); return }
    setGuide({ at, id: src.id })
    if (!guides[src.id]) getJSON(`/api/guide/${src.id}`).then(g => setGuides(m => ({ ...m, [src.id]: g })))
      .catch(e => setGuides(m => ({ ...m, [src.id]: { error: e.message } })))
  }

  const update = (idx, fn) => setMessages(ms => ms.map((m, i) => (i === idx ? fn(m) : m)))

  async function send(text) {
    const question = (text ?? input).trim()
    if (!question || busy) return
    setInput('')
    setBusy(true)
    let idx
    setMessages(ms => { idx = ms.length + 1; const ts = Date.now() / 1000; return [...ms, { role: 'user', text: question, ts }, { role: 'bot', pending: true, progress: 'Connecting…', ts }] })
    try {
      await streamChat({ question, session_id: session, role: 'customer' }, ev => {
        if (ev.type === 'final') update(idx, m => ({ ...m, pending: false, result: ev.result }))
        else if (ev.type === 'error') update(idx, m => ({ ...m, pending: false, error: ev.message }))
        else if (PROGRESS[ev.type]) update(idx, m => ({ ...m, progress: PROGRESS[ev.type] }))
      })
    } catch (e) {
      update(idx, m => ({ ...m, pending: false, error: e.message }))
    } finally {
      setBusy(false)
    }
  }

  // once the chat is handed to a person, show the support agent's replies as they arrive
  const handedOver = messages.some(m => m.result?.handoff)
  const handoff = useAgentReplies(session, handedOver, (replies, initial) => {
    setMessages(ms => {
      const out = [...ms]
      for (const r of replies) {
        const from = r.from
        if (!out.some(m => m.joined === from)) out.push({ role: 'note', joined: from, ts: r.ts - 0.0001, text: `${from} from INB support has joined the chat.` })
        out.push({ role: 'agent', ts: r.ts, from, text: r.text })
      }
      return initial ? out.sort(byTime) : out
    })
    setOpen(true)
  })
  useEffect(() => {   // an engineer accepted the chat: say who joined, before they write anything
    const who = handoff?.agent
    if (!who || handoff.status === 'resolved') return
    setMessages(ms => (ms.some(m => m.joined === who) ? ms
      : [...ms, { role: 'note', joined: who, ts: Date.now() / 1000, text: `${who} from INB support has joined the chat.` }]))
  }, [handoff?.agent, handoff?.status])
  const agentReplied = messages.some(m => m.role === 'agent')
  const lastHandoff = messages.reduce((n, m, i) => (m.result?.handoff || (m.restored && m.result.intent === 'escalate') ? i : n), -1)
  const agentName = handoff?.agent || [...messages].reverse().find(m => m.role === 'agent')?.from
  const handoffText = handoff?.status === 'cancelled' ? 'Sorry, no INB support agent is available right now, so this request was cancelled. You can keep asking the help desk here, or ask for an agent again later.'
    : handoff?.status === 'resolved' ? 'The support agent has closed this chat. You can keep asking the help desk here.'
    : agentReplied || handoff?.agent ? `You are chatting with ${agentName || 'an INB support agent'} from INB support.`
    : 'Waiting for an INB support agent to accept your chat… they will reply here.'

  const mine = (accounts?.recent_transactions || []).filter(t => !t.outcome.startsWith('success')).slice(0, 2)
  const chips = auth
    ? [['My balance', 'What is my account balance?'], ...mine.map(t => [`Payment ${t.ref}`, `What happened to my payment ${t.ref}?`]), GENERAL[2]]
    : GENERAL
  const first = auth?.user?.name?.split(' ')[0]

  return (
    <>
      {!open && (
        <button className="inb-chat-launch" onClick={() => setOpen(true)} aria-label="Chat with INB Help Desk">
          <LogoMark size={30} /><span><b>Need help?</b><small>Chat with INB Help Desk</small></span>
        </button>
      )}
      {open && (
        <section className="inb-chat" aria-label="INB Help Desk chat">
          <header>
            <LogoMark size={34} />
            <div><b>INB Help Desk</b><small><i className="dot" /> Online · replies in seconds</small></div>
            <button className="x" onClick={() => setOpen(false)} aria-label="Minimise chat"><IconX /></button>
          </header>
          <div className="inb-chat-body" ref={scroller}>
            <div className="bubble bot first">
              <b>Namaste{first ? `, ${first}` : ''}! 🙏</b> I'm the India National Bank help desk.
              Ask me about cards, UPI, transfers, loans, statements or whether a service is down.
              {auth ? ' Since you are logged in, I can also check your own accounts and transactions.' : ' To ask about your own accounts or a transaction reference, please log in first.'}
              {!auth && <div><button className="inb-btn small gold" onClick={onLogin}>Log in</button></div>}
            </div>
            {messages.map((m, i) => {
              if (m.role === 'note') return <div key={i} className="chat-note">{m.text}</div>
              if (m.role === 'user') return <div key={i} className="bubble user">{m.text}</div>
              if (m.role === 'agent') return <div key={i} className="bubble agent"><small>👤 {m.from} · INB support agent</small>{m.text}</div>
              if (m.pending) return <div key={i} className="bubble bot typing"><span /><span /><span /><small>{m.progress}</small></div>
              if (m.error) return <div key={i} className="bubble bot err">Sorry, something went wrong: {m.error}</div>
              const r = m.result
              // a message sent while an engineer has the chat: it goes to them, so there is no automatic reply
              if (r.relayed && !r.answer) return <div key={i} className="chat-delivered">✓ Sent to {r.agent || 'INB support'}</div>
              return (
                <div key={i} className={`bubble bot ${r.intent === 'refuse' || r.handoff_reason === 'no_agent' ? 'declined' : ''}`}>
                  <Answer text={r.answer} hideCites />
                  {r.login_required && !auth && <button className="inb-btn small gold" onClick={onLogin}>Log in to continue</button>}
                  {r.offer_agent && i === messages.length - 1 && !busy && (
                    <div className="chat-offer">
                      <button className="inb-btn small gold" onClick={() => send('Yes, connect me to an agent')}>Yes, connect me to an agent</button>
                      <button className="inb-btn small" onClick={() => send('No, thanks')}>No, thanks</button>
                    </div>
                  )}
                  {i === lastHandoff && (handoff || r.handoff) && (
                    <div className={`chat-handoff ${handoff?.status === 'cancelled' ? 'cancelled' : agentReplied || handoff?.agent || handoff?.status === 'resolved' ? 'replied' : ''}`}><i className="dot" />{handoffText}</div>
                  )}
                  {!!r.sources?.length && (
                    <div className="chat-sources">{r.sources.map(s => <button key={s.id} className={guide?.at === i && guide.id === s.id ? 'on' : ''} aria-expanded={guide?.at === i && guide.id === s.id} onClick={() => showGuide(i, s)}>📄 {s.title}</button>)}</div>
                  )}
                  {guide?.at === i && <GuideCard g={guides[guide.id]} id={guide.id} onClose={() => setGuide(null)} />}
                </div>
              )
            })}
            {handoff?.status === 'resolved' && agentReplied && <div className="chat-note">{agentName || 'The support agent'} has closed this chat.</div>}
          </div>
          <div className="inb-chips">{chips.map(([label, q]) => <button key={q} title={q} onClick={() => send(q)} disabled={busy}>{label}</button>)}</div>
          <form className="inb-chat-input" onSubmit={e => { e.preventDefault(); send() }}>
            <input value={input} onChange={e => setInput(e.target.value)} maxLength={600} placeholder="Type your question…" aria-label="Your question" />
            <button disabled={busy || !input.trim()} aria-label="Send"><IconSend /></button>
          </form>
          <div className="inb-chat-foot">Never share your PIN, OTP, password or full card number here. Anything that looks like one is removed.</div>
        </section>
      )}
    </>
  )
}

/** A help guide shown inside the chat: its steps and a PDF download, no separate window. */
function GuideCard({ g, id, onClose }) {
  if (!g) return <div className="chat-guide"><small>Loading the guide…</small></div>
  if (g.error) return <div className="chat-guide"><small>Sorry, this guide could not be loaded.</small></div>
  const steps = g.sections.length > 2 ? g.sections.slice(0, -1) : g.sections
  const next = g.sections.length > 2 ? g.sections[g.sections.length - 1] : null
  return (
    <div className="chat-guide" role="region" aria-label={g.title}>
      <div className="cg-head"><div><small>{g.topic}</small><b>{g.title}</b></div>
        <button className="cg-x" onClick={onClose} aria-label="Hide guide">×</button></div>
      <ol>{steps.map((s, n) => <li key={n}>{s}</li>)}</ol>
      {next && <p><b>What to check next:</b> {next}</p>}
      <a className="cg-dl" href={withToken(`/guide/${id}?download=1`)} download>⬇ Download PDF</a>
    </div>
  )
}
