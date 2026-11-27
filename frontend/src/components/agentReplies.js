import { useEffect, useRef, useState } from 'react'
import { getJSON } from '../api.js'

/** Replies a support agent wrote in this chat after it was handed to a person.
 *  Checks the server once for every conversation (so a reloaded page still finds its handover), then keeps polling
 *  while a handover is open or `watching` is true. New replies go to onReplies(replies, initial). */
export function useAgentReplies(session, watching, onReplies) {
  const [handoff, setHandoff] = useState(null)
  const last = useRef(0)
  const first = useRef(true)
  const current = useRef(session)
  const cb = useRef(onReplies)
  cb.current = onReplies
  const open = !!handoff && !['resolved', 'cancelled'].includes(handoff.status)

  const poll = () => {
    const s = current.current
    return getJSON(`/api/chat/${encodeURIComponent(s)}/agent?after=${last.current}`).then(d => {
      if (s !== current.current) return   // the chat moved on to a new conversation meanwhile
      setHandoff(d.handoff)
      const fresh = d.messages.filter(m => m.id > last.current)
      const initial = first.current
      first.current = false
      if (!fresh.length) return
      last.current = fresh[fresh.length - 1].id
      cb.current?.(fresh, initial)
    }).catch(() => {})
  }

  useEffect(() => {   // every conversation is checked once, so a reloaded page still finds its handover
    current.current = session
    last.current = 0
    first.current = true
    setHandoff(null)
    poll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  useEffect(() => {
    if (!watching && !open) return
    poll()
    const t = setInterval(poll, 3000)
    const wake = () => { if (document.visibilityState === 'visible') poll() }   // background tabs poll slowly
    document.addEventListener('visibilitychange', wake)
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', wake) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, watching, open])

  return handoff
}

export const byTime = (a, b) => (a.ts ?? Infinity) - (b.ts ?? Infinity)
