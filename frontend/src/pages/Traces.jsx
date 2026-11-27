import { useEffect, useMemo, useState } from 'react'
import { fmt, getJSON } from '../api.js'
import Drawer from '../components/Drawer.jsx'

const KIND = [
  { test: n => n.startsWith('llm.'), label: 'Model call', color: 'var(--s1)' },
  { test: n => n.startsWith('tool.'), label: 'Tool call', color: 'var(--s2)' },
  { test: n => ['planner', 'executor', 'writer', 'critic'].includes(n), label: 'Agent stage', color: 'var(--s3)' },
  { test: n => n === 'guard' || n.startsWith('hitl'), label: 'Guard / HITL', color: 'var(--s4)' },
  { test: () => true, label: 'Request', color: 'var(--s7)' },
]
const kindOf = name => KIND.find(k => k.test(name))

/** Timing of one answer as an OpenTelemetry trace: guard, planner, tool and model calls, writer and critic.
 *  Only span names and durations are shown, never span attributes, so no guide or customer content appears here. */
export default function TraceDrawer({ traceId, onClose }) {
  const [spans, setSpans] = useState(null)
  useEffect(() => {
    setSpans(null)
    getJSON(`/api/traces/${traceId}`).then(setSpans).catch(() => setSpans([]))
  }, [traceId])

  const tree = useMemo(() => {
    const children = {}
    ;(spans || []).forEach(s => { (children[s.parent_id || 'root'] ||= []).push(s) })
    const out = []
    const walk = (id, depth) => (children[id] || []).sort((a, b) => a.start_ns - b.start_ns).forEach(s => { out.push({ ...s, depth }); walk(s.span_id, depth + 1) })
    walk('root', 0)
    return out
  }, [spans])
  const list = spans || []
  const t0 = Math.min(...list.map(s => s.start_ns))
  const total = Math.max(...list.map(s => s.end_ns)) - t0 || 1
  const llm = list.filter(s => s.name.startsWith('llm.'))
  const tokens = llm.reduce((n, s) => n + (s.attributes['llm.tokens_in'] || 0) + (s.attributes['llm.tokens_out'] || 0), 0)

  return (
    <Drawer eyebrow="OpenTelemetry trace" title="How long each step took" onClose={onClose}>
      <div className="drawer-body">
        {!spans && <div className="empty small">Loading…</div>}
        {spans && !spans.length && <div className="empty small">This trace is no longer kept.</div>}
        {!!list.length && <>
          <div className="legend">{KIND.map(k => <span key={k.label}><i style={{ background: k.color, height: 8, width: 8, borderRadius: 2 }} />{k.label}</span>)}</div>
          <div className="small muted" style={{ marginBottom: 10 }}>
            Total {fmt.ms(total / 1e6)} · {llm.length} model calls · {fmt.num(tokens)} tokens · {list.filter(s => s.name.startsWith('tool.')).length} tool calls
          </div>
          <div role="list">
            {tree.map(s => {
              const k = kindOf(s.name)
              const left = ((s.start_ns - t0) / total) * 100
              const width = Math.max(0.4, ((s.end_ns - s.start_ns) / total) * 100)
              return (
                <div key={s.span_id} role="listitem" className="wf-row">
                  <div className="wf-name" style={{ paddingLeft: s.depth * 14 }} title={s.name}>{s.name}</div>
                  <div className="wf-track">
                    <div className="wf-bar" style={{ left: `${Math.min(left, 96)}%`, width: `${width}%`, background: k.color }}>
                      <span style={left + width > 82 ? { left: 'auto', right: 'calc(100% + 5px)' } : null}>{fmt.ms((s.end_ns - s.start_ns) / 1e6)}</span>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        </>}
      </div>
    </Drawer>
  )
}
