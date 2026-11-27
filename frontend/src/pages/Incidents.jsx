import { Fragment, useEffect, useState } from 'react'
import { fmt, getJSON } from '../api.js'
import { BarList, Stat, heat, useTip } from '../components/Charts.jsx'
import { GuideDrawer } from '../components/Drawer.jsx'
import Drawer from '../components/Drawer.jsx'

const COMPONENTS = [
  { id: 'ingress', label: 'Ingress gateway', src: 'ingress.log', fmt: 'NGINX access + error log' },
  { id: 'netbanking', label: 'Netbanking', src: 'netbanking.log', fmt: 'Java · Spring Boot, multi-line' },
  { id: 'mobile', label: 'Mobile Banking BFF', src: 'mobile.jsonl', fmt: 'Node.js · JSON lines' },
  { id: 'postgres', label: 'PostgreSQL', src: 'postgres.log', fmt: 'PostgreSQL server log' },
  { id: 'redis', label: 'Redis', src: 'redis.log', fmt: 'Redis server log' },
  { id: 'nat-gateway', label: 'NAT gateway', src: 'nat-gateway.log', fmt: 'NAT port metrics' },
  { id: 'kubernetes', label: 'Kubernetes', src: 'k8s-events.log', fmt: 'Cluster events' },
]
const KIND = {
  signal: { color: 'var(--s2)', label: 'Failure signal' },
  anomaly: { color: 'var(--s1)', label: 'Error volume above baseline' },
  mitigation: { color: 'var(--s7)', label: 'Mitigation' },
  recovery: { color: 'var(--s3)', label: 'Back to baseline' },
}
const OUTCOME = {
  success: ['good', 'Completed'], failed_not_debited: ['muted', 'Failed · not debited'], failed_debited: ['warn', 'Failed · debited, auto-reversal'],
  pending: ['warn', 'Pending with network'], pending_reversal_initiated: ['warn', 'Pending · reversal started'],
  duplicate_debit: ['bad', 'Debited twice'], duplicate_debit_reversed: ['warn', 'Debited twice · duplicate reversed'], unknown: ['muted', 'Unknown'],
}

export default function Incidents({ ask, console: inConsole = false }) {
  const [list, setList] = useState(null)
  const [active, setActive] = useState(() => location.hash.split('/')[1] || 'INC-06')
  const [data, setData] = useState(null)
  const [tab, setTab] = useState('timeline')
  const [guide, setGuide] = useState(null)
  const [tx, setTx] = useState(null)
  const [scores, setScores] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => { getJSON('/api/incidents').then(setList).catch(e => setError(e.message)) }, [])
  useEffect(() => { getJSON('/api/eval/incidents').then(setScores).catch(() => setScores(null)) }, [])
  useEffect(() => {
    setData(null)
    getJSON(`/api/incidents/${active}`).then(setData).catch(e => setError(e.message))
    history.replaceState(null, '', `#incidents/${active}`)
  }, [active])

  async function openTx(ref) {
    setTx({ ref, loading: true })
    try { setTx(await getJSON(`/api/transactions/${ref}`)) } catch (e) { setTx({ ref, fetchError: e.message }) }
  }

  const rca = scores?.rca
  return (
    <div className={`page incidents ${inConsole ? 'in-console' : ''}`}>
      {inConsole ? (
        <div className="page-head work">
          <div>
            <h1>Incident RCA</h1>
            <p>Pick an incident to see its root cause, the evidence across Netbanking, Mobile Banking and the shared platform, and the runbook.</p>
          </div>
        </div>
      ) : (
        <div className="page-head">
          <div>
            <div className="eyebrow">Operations</div>
            <h1>Incident RCA across Netbanking and Mobile Banking</h1>
            <p>Both apps share one Kubernetes cluster, ingress gateway, NAT gateway, PostgreSQL and Redis. When a customer's payment fails, the help desk
              correlates seven log formats to tell the customer what happened to their money, and gives engineers the root cause with evidence.</p>
          </div>
        </div>
      )}

      {rca && !inConsole && (
        <div className="grid stats-row" style={{ marginBottom: 16 }}>
          <Stat label="Root cause found (top-1)" value={fmt.pct(rca.all.top1)} sub={`${rca.all.n} incidents: 10 shipped + ${rca.variants.n} re-generated variants`} meter={rca.all.top1} />
          <Stat label="Median detection lag" value={`${rca.all.detect_lag_min_median} min`} sub={`max ${rca.all.detect_lag_min_max} min · window overlap ${fmt.pct(rca.all.window_iou)}`} />
          <Stat label="Transaction outcomes" value={fmt.pct(scores.transactions.accuracy)} sub={`${scores.transactions.n} references traced across formats`} meter={scores.transactions.accuracy} />
          <Stat label="Help desk answers" value={fmt.pct(scores.agent.accuracy)} sub={`${scores.agent.n} gold queries · customer ${fmt.pct(scores.agent.by_role.customer)} · engineer ${fmt.pct(scores.agent.by_role.engineer)}`} meter={scores.agent.accuracy} />
          <Stat label="Analysis time" value={fmt.ms(rca.all.ms_per_incident)} sub={`~${fmt.num(rca.all.events_per_incident)} log events per incident, no model calls`} />
        </div>
      )}

      <div className="inc-layout">
        <aside className="inc-list" aria-label="Incidents">
          {error && <div className="empty small">{error}</div>}
          {!list && !error && <div className="empty small">Loading incidents…</div>}
          {list?.incidents.map(i => (
            <button key={i.id} className={`inc-item ${active === i.id ? 'active' : ''}`} onClick={() => { setActive(i.id); setTab('timeline') }}>
              <div className="inc-row"><b>{i.id}</b><span className="small muted">{i.detected.start?.slice(11, 16)}–{i.detected.end?.slice(11, 16)}</span></div>
              <div className="inc-sym">{i.reported}</div>
              <span className="badge bad">{shortLabel(i.root_cause?.category)}</span>
              {list.live?.active && list.live.id === i.id && <span className="badge bad" style={{ marginLeft: 6 }}>Live now since {list.live.since.slice(11)}</span>}
            </button>
          ))}
        </aside>

        <section className="inc-main">
          {!data ? <div className="card empty">Correlating logs…</div> : (
            <>
              <RootCause data={data} onGuide={setGuide} ask={ask} />
              <div className="card card-pad">
                <div className="card-title"><h3>Shared platform · where it started</h3><span>hover a component</span></div>
                <Topology data={data} />
              </div>
              <div className="grid g2">
                <div className="card card-pad">
                  <div className="card-title"><h3>Customer impact</h3><span>failed or pending share of requests, by journey</span></div>
                  <Impact data={data} />
                </div>
                <div className="card card-pad">
                  <div className="card-title"><h3>Customers who asked the help desk</h3><span>click to trace</span></div>
                  <div className="refs">
                    {data.featured_refs.map(r => (
                      <button key={r.ref} className="ref" onClick={() => openTx(r.ref)}>
                        <code>{r.ref}</code><span className="small muted">{r.journey} · {r.channel === 'mobile' ? 'app' : 'Netbanking'} · {r.time.slice(0, 5)}</span>
                      </button>
                    ))}
                    {!data.featured_refs.length && <div className="small muted">No requests reached the apps during this incident, so customers have no reference to quote. They are answered from the service status instead.</div>}
                  </div>
                </div>
              </div>

              <div className="card card-pad">
                <div className="card-title">
                  <div className="tabs" role="tablist">
                    {[['timeline', 'Timeline'], ['heatmap', 'Error heatmap'], ['hypotheses', 'Hypotheses & evidence'], ['traces', 'Request traces'], ['logs', 'Raw logs']].map(([id, l]) => (
                      <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{l}</button>
                    ))}
                  </div>
                  <span>{fmt.num(data.parse.events)} events parsed · {data.parse.multiline_events} multi-line folded · {data.parse.non_json_lines} non-JSON lines</span>
                </div>
                {tab === 'timeline' && <Timeline data={data} />}
                {tab === 'heatmap' && <Heatmap data={data} />}
                {tab === 'hypotheses' && <Hypotheses data={data} />}
                {tab === 'traces' && <Chains data={data} />}
                {tab === 'logs' && <Logs id={data.id} />}
              </div>

              {scores && <Scorecard scores={scores} active={data.id} />}
            </>
          )}
        </section>
      </div>
      <GuideDrawer guide={guide} onClose={() => setGuide(null)} />
      {tx && <TxDrawer tx={tx} onClose={() => setTx(null)} />}
    </div>
  )
}

const SHORT = {
  heavy_db_query: 'Heavy DB query', db_lock_contention: 'DB lock contention', memory_leak: 'Memory leak · OOM', pod_crashloop: 'Pod crash loop',
  cache_eviction: 'Redis eviction', nat_port_exhaustion: 'NAT port exhaustion', ingress_rate_limit: 'Ingress rate limit',
  db_connection_pool_exhaustion: 'DB connection pool', tls_certificate_expiry: 'TLS cert expired', duplicate_debit_retry: 'Duplicate debit · retry',
}
const shortLabel = c => SHORT[c] || c || '–'

function RootCause({ data, onGuide, ask }) {
  const rc = data.root_cause
  const kb = data.kb || {}
  const docs = [['customer', 'Customer article'], ['runbook', 'Runbook'], ['postmortem', 'Postmortem']].filter(([k]) => kb[k])
  return (
    <div className="card rootcause">
      <div className="rc-main">
        <div className="eyebrow">{data.id} · reported: “{data.reported}”</div>
        <h2>{rc.label}</h2>
        <div className="rc-meta">
          <span>Root component <b>{rc.root}</b></span>
          {rc.origin && rc.origin !== rc.root && <span>Triggered by <b>{rc.origin}</b></span>}
          <span>Detected <b>{data.detected.start.slice(11, 16)}–{data.detected.end.slice(11, 16)}</b></span>
          <span>Relative confidence <b>{fmt.pct(rc.confidence)}</b></span>
        </div>
        <div className="meter" style={{ maxWidth: 360 }}><i style={{ width: `${rc.confidence * 100}%` }} /></div>
        <div className="rc-docs">
          {docs.map(([k, l]) => <button key={k} className="btn" onClick={() => onGuide({ id: kb[k].id, title: kb[k].title, topic: l })}>{l} · {kb[k].id}</button>)}
          {ask && <button className="btn primary" onClick={() => ask(`What was the root cause of ${data.id}? Show me the evidence.`, 'engineer')}>Ask the help desk (engineer)</button>}
        </div>
      </div>
      <div className="rc-customer">
        <div className="eyebrow">What the help desk tells customers</div>
        <p>{data.customer_message}</p>
        <div className="small muted">Customer-safe wording: no internal hosts, pods or log lines.</div>
      </div>
    </div>
  )
}

// ---- topology ---------------------------------------------------------------------------------------
const NODES = {
  customers: { x: 60, y: 150, label: 'Customers', sub: 'web + app' },
  ingress: { x: 190, y: 150, label: 'Ingress', sub: 'gateway' },
  netbanking: { x: 340, y: 80, label: 'Netbanking', sub: 'Java · Spring' },
  mobile: { x: 340, y: 220, label: 'Mobile BFF', sub: 'Node.js' },
  postgres: { x: 500, y: 60, label: 'PostgreSQL', sub: 'corebank' },
  redis: { x: 500, y: 150, label: 'Redis', sub: 'sessions · OTP' },
  'nat-gateway': { x: 500, y: 240, label: 'NAT gateway', sub: 'egress' },
  switches: { x: 640, y: 240, label: 'Switches', sub: 'UPI · IMPS · card' },
}
const EDGES = [['customers', 'ingress'], ['ingress', 'netbanking'], ['ingress', 'mobile'], ['netbanking', 'postgres'], ['mobile', 'postgres'],
  ['netbanking', 'redis'], ['mobile', 'redis'], ['netbanking', 'nat-gateway'], ['mobile', 'nat-gateway'], ['nat-gateway', 'switches']]

function Topology({ data }) {
  const tip = useTip()
  const rc = data.root_cause
  const root = rc.root === 'card-switch-tls' ? 'switches' : rc.root
  const srcOf = Object.fromEntries(COMPONENTS.map(c => [c.id, c.src]))
  const anomalous = id => !!data.anomalies[srcOf[id]]
  const k8s = data.anomalies['k8s-events.log']
  return (
    <div style={{ position: 'relative' }}>
      <svg viewBox="0 0 700 300" width="100%" role="img" aria-label="Platform topology with the root cause highlighted">
        <rect x="150" y="18" width="250" height="272" rx="14" fill="none" stroke={k8s ? 'var(--warn)' : 'var(--line-strong)'} strokeDasharray="5 5" />
        <text x="162" y="36" fontSize="11" fill={k8s ? 'var(--warn)' : 'var(--ink-3)'}>Kubernetes cluster{k8s ? ' · warning events' : ''}</text>
        {EDGES.map(([a, b]) => {
          const hot = a === root || b === root || (rc.origin && (a === rc.origin && b === root))
          return <line key={a + b} x1={NODES[a].x} y1={NODES[a].y} x2={NODES[b].x} y2={NODES[b].y} stroke={hot ? 'var(--bad)' : 'var(--line-strong)'} strokeWidth={hot ? 2.5 : 1.5} strokeDasharray={hot ? '' : '0'} />
        })}
        {Object.entries(NODES).map(([id, n]) => {
          const isRoot = id === root
          const isOrigin = rc.origin && id === rc.origin && !isRoot
          const hot = anomalous(id)
          const fill = isRoot ? 'var(--bad-soft)' : hot ? 'var(--warn-soft)' : 'var(--surface)'
          const stroke = isRoot ? 'var(--bad)' : isOrigin ? 'var(--s7)' : hot ? 'var(--warn)' : 'var(--line-strong)'
          const a = data.anomalies[srcOf[id]]
          return (
            <g key={id} onMouseMove={e => tip.show(e, <><b>{n.label}</b><div>{isRoot ? 'Root cause' : isOrigin ? 'Triggered the root cause' : hot ? 'Symptoms (errors above baseline)' : 'No anomaly'}</div>
              {a && <div>Errors above baseline {a.first}–{a.last}, peak {a.peak}/min</div>}</>)} onMouseLeave={tip.hide}>
              <rect x={n.x - 52} y={n.y - 24} width="104" height="48" rx="11" fill={fill} stroke={stroke} strokeWidth={isRoot || isOrigin ? 2.5 : 1.5} />
              <text x={n.x} y={n.y - 3} fontSize="12.5" fontWeight="650" textAnchor="middle" fill="var(--ink)">{n.label}</text>
              <text x={n.x} y={n.y + 13} fontSize="10.5" textAnchor="middle" fill="var(--ink-3)">{isRoot ? '● root cause' : isOrigin ? '◆ trigger' : hot ? '▲ symptoms' : n.sub}</text>
            </g>
          )
        })}
      </svg>
      <div className="legend">
        <span><i style={{ background: 'var(--bad)' }} />Root cause</span>
        <span><i style={{ background: 'var(--s7)' }} />Trigger</span>
        <span><i style={{ background: 'var(--warn)' }} />Symptoms</span>
        <span><i style={{ background: 'var(--line-strong)' }} />Healthy</span>
      </div>
      {tip.node}
    </div>
  )
}

function Impact({ data }) {
  const rows = data.impact.filter(r => r.requests >= 5 && r.rate > 0.01 && r.journey !== 'Other').slice(0, 9)
  if (!rows.length || data.root_cause.category === 'duplicate_debit_retry') {
    return <BarList rows={data.affected.map(r => ({ label: `${r.channel === 'mobile' ? 'App' : 'Netbanking'} · ${r.journey}`, value: r.duplicates || 0, display: `${r.duplicates} debited twice` }))}
                    color="var(--s2)" />
  }
  return <BarList rows={rows.map(r => ({ label: `${r.channel === 'mobile' ? 'App' : 'Netbanking'} · ${r.journey}`, value: r.rate, display: fmt.pct(r.rate),
    tip: <><b>{r.channel} · {r.journey}</b><div>{r.failed} failed, {r.pending} pending of {r.requests} requests</div></> }))} max={1} color="var(--s2)" />
}

// ---- timeline swimlanes -------------------------------------------------------------------------------
function Timeline({ data }) {
  const tip = useTip()
  const mins = data.minutes
  const toMin = t => { const [h, m, s] = t.split(':').map(Number); const [h0, m0] = mins[0].split(':').map(Number); return (h - h0) * 60 + (m - m0) + (s || 0) / 60 }
  const W = 900, L = 150, R = 20, T = 24, row = 34
  const x = v => L + (v / mins.length) * (W - L - R)
  const H = T + COMPONENTS.length * row + 26
  const d0 = toMin(data.detected.start.slice(11, 19)), d1 = toMin(data.detected.end.slice(11, 19))
  const items = data.timeline
  const lane = Object.fromEntries(COMPONENTS.map((c, i) => [c.id, i]))
  return (
    <div>
      <div className="legend">{Object.entries(KIND).map(([k, v]) => <span key={k}><i style={{ background: v.color }} />{v.label}</span>)}
        <span><i style={{ background: 'var(--bad-soft)', border: '1px solid var(--bad)' }} />Detected incident window</span></div>
      <div style={{ overflowX: 'auto' }}>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ minWidth: 640 }} role="img" aria-label="Incident timeline by component">
          <rect x={x(d0)} y={T - 6} width={Math.max(2, x(d1) - x(d0))} height={COMPONENTS.length * row + 4} fill="var(--bad-soft)" opacity=".6" rx="6" />
          {COMPONENTS.map((c, i) => (
            <g key={c.id}>
              <line x1={L} x2={W - R} y1={T + i * row + row / 2} y2={T + i * row + row / 2} stroke="var(--line)" />
              <text x={L - 10} y={T + i * row + row / 2 + 4} fontSize="12" textAnchor="end" fill="var(--ink-2)">{c.label}</text>
            </g>
          ))}
          {mins.map((m, i) => i % 5 === 0 && <text key={m} x={x(i)} y={H - 6} fontSize="10.5" textAnchor="middle" fill="var(--ink-3)">{m}</text>)}
          {items.map((it, i) => {
            const li = lane[it.component] ?? lane.kubernetes
            const cx = x(toMin(it.ts)), cy = T + li * row + row / 2
            const color = KIND[it.kind].color
            return (
              <g key={i} onMouseMove={e => tip.show(e, <div style={{ maxWidth: 420 }}><b>{it.ts} · {KIND[it.kind].label}</b><div>{it.label}</div>{it.raw && <pre className="tip-pre">{it.raw}</pre>}</div>)}
                 onMouseLeave={tip.hide}>
                <circle cx={cx} cy={cy} r="11" fill="transparent" />
                {it.kind === 'signal' ? <rect x={cx - 6} y={cy - 6} width="12" height="12" transform={`rotate(45 ${cx} ${cy})`} fill={color} stroke="var(--surface)" strokeWidth="2" />
                  : <circle cx={cx} cy={cy} r="6.5" fill={color} stroke="var(--surface)" strokeWidth="2" />}
              </g>
            )
          })}
        </svg>
      </div>
      <div className="tl-list">
        {items.filter(i => i.kind !== 'recovery').slice(0, 14).map((it, i) => (
          <div key={i} className="tl-item">
            <span className="mono small">{it.ts}</span>
            <span className="dotmark" style={{ background: KIND[it.kind].color }} />
            <span className="badge outline">{it.component}</span>
            <span>{it.label}</span>
          </div>
        ))}
      </div>
      {tip.node}
    </div>
  )
}

function Heatmap({ data }) {
  const tip = useTip()
  const max = Math.max(1, ...Object.values(data.heatmap).flat())
  const mins = data.minutes
  const er = ch => data.traffic[ch].requests.map((n, i) => (n ? data.traffic[ch].errors[i] / n : 0))
  return (
    <div>
      <div className="heatgrid" style={{ gridTemplateColumns: `150px repeat(${mins.length}, minmax(9px, 1fr))` }}>
        {COMPONENTS.map(c => (
          <Fragment key={c.id}>
            <div className="hg-label">{c.label}</div>
            {data.heatmap[c.src].map((v, i) => (
              <div key={i} className="hg-cell" style={v ? heat(v, 0, max) : { background: 'var(--sunken)' }}
                   onMouseMove={e => tip.show(e, <><b>{c.label} · {mins[i]}</b><div>{v} warning/error events</div></>)} onMouseLeave={tip.hide} />
            ))}
          </Fragment>
        ))}
        <div />
        {mins.map((m, i) => <div key={m} className="hg-x">{i % 5 === 0 ? m : ''}</div>)}
      </div>
      <div className="small muted" style={{ margin: '6px 0 14px' }}>Darker = more warning and error events in that minute (one blue scale, light to dark). Grey = none.</div>
      <div className="grid g2">
        <MiniLines title="Error rate at the ingress, by channel" xs={mins} series={[{ name: 'App', color: 'var(--s1)', ys: er('mobile') }, { name: 'Netbanking', color: 'var(--s2)', ys: er('netbanking') }]}
                   format={v => fmt.pct(v)} max={1} />
        <MiniLines title="p95 latency at the ingress, by channel" xs={mins} series={[{ name: 'App', color: 'var(--s1)', ys: data.traffic.mobile.p95_ms }, { name: 'Netbanking', color: 'var(--s2)', ys: data.traffic.netbanking.p95_ms }]}
                   format={v => fmt.ms(v)} />
      </div>
      {tip.node}
    </div>
  )
}

function MiniLines({ title, xs, series, format, max }) {
  const [hover, setHover] = useState(null)
  const W = 440, H = 170, L = 48, R = 12, T = 10, B = 24
  const top = max ?? Math.max(1, ...series.flatMap(s => s.ys)) * 1.08
  const x = i => L + (i / (xs.length - 1)) * (W - L - R)
  const y = v => T + (1 - v / top) * (H - T - B)
  return (
    <div style={{ position: 'relative' }}>
      <div className="small" style={{ fontWeight: 650, marginBottom: 4 }}>{title}</div>
      <div className="legend">{series.map(s => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" onMouseLeave={() => setHover(null)}
           onMouseMove={e => { const b = e.currentTarget.getBoundingClientRect(); const px = ((e.clientX - b.left) / b.width) * W; setHover(Math.max(0, Math.min(xs.length - 1, Math.round(((px - L) / (W - L - R)) * (xs.length - 1))))) }}>
        {[0, 0.5, 1].map(t => <g key={t}><line x1={L} x2={W - R} y1={y(t * top)} y2={y(t * top)} stroke="var(--line)" /><text x={L - 6} y={y(t * top) + 4} fontSize="10" textAnchor="end" fill="var(--ink-3)">{format(t * top)}</text></g>)}
        {xs.map((m, i) => i % 10 === 0 && <text key={m} x={x(i)} y={H - 6} fontSize="10" textAnchor="middle" fill="var(--ink-3)">{m}</text>)}
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="var(--line-strong)" strokeDasharray="3 3" />}
        {series.map(s => <polyline key={s.name} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" points={s.ys.map((v, i) => `${x(i)},${y(v)}`).join(' ')} />)}
        {hover != null && series.map(s => <circle key={s.name} cx={x(hover)} cy={y(s.ys[hover])} r="4" fill={s.color} stroke="var(--surface)" strokeWidth="2" />)}
      </svg>
      {hover != null && <div className="tip" style={{ position: 'absolute', left: `${(x(hover) / W) * 100}%`, top: 40, transform: 'translateX(10px)' }}>
        <b>{xs[hover]}</b>{series.map(s => <div key={s.name}><span style={{ color: s.color }}>●</span> {s.name}: {format(s.ys[hover])}</div>)}</div>}
    </div>
  )
}

function Hypotheses({ data }) {
  const [open, setOpen] = useState(0)
  return (
    <div>
      <p className="small muted" style={{ marginTop: 0 }}>Every failure mode in the runbooks is scored on evidence strength, supporting signals, whether it started before the symptoms
        (temporal precedence) and how many of the anomalous components it explains. Weak look-alike evidence (a stray deadlock, a bot hitting a rate limit) is normal and is ranked down.</p>
      <BarList rows={data.hypotheses.map((h, i) => ({ label: h.label, value: h.confidence, display: fmt.pct(h.confidence), highlight: i === 0,
        tip: <><b>{h.label}</b><div>strength {h.strength} · support {h.support} · precedence {h.precedence} · coverage {h.coverage}</div></> }))} max={1}
               color="var(--s1)" />
      <div className="hyp-list">
        {data.hypotheses.map((h, i) => (
          <div key={h.category} className={`hyp ${open === i ? 'open' : ''}`}>
            <button className="hyp-head" onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
              <span className={`badge ${i === 0 ? 'bad' : 'muted'}`}>{i === 0 ? 'Root cause' : `#${i + 1}`}</span>
              <b>{h.label}</b>
              <span className="small muted">onset {h.onset} · {h.evidence.length} signals</span>
            </button>
            {open === i && (
              <div className="hyp-body">
                {h.evidence.map(e => (
                  <div key={e.signal} className="evidence">
                    <div className="ev-line"><b>{e.label}</b><span className="small muted">{e.count} events · first {e.first} · {Object.keys(e.components).join(', ')}</span></div>
                    {e.samples.slice(0, 2).map(s => (
                      <div key={s.id} className="logsample"><span className="badge outline">{s.source}</span><pre>{s.raw}</pre></div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

function Chains({ data }) {
  if (!data.chains.length) return <div className="empty small">No failed request reached the applications in this incident (traffic was rejected at the gateway), so there is nothing to follow across formats.</div>
  return (
    <div>
      <p className="small muted" style={{ marginTop: 0 }}>One failed request followed across formats: the ingress line, the Spring Boot or Node.js events with the same traceId, and the database / cache / NAT
        errors in the same seconds. This is the join an engineer used to do by hand.</p>
      <div className="grid g2">
        {data.chains.map(c => (
          <div key={c.trace} className="chain">
            <div className="ev-line"><code>{c.ref}</code><span className="small muted">traceId {c.trace}</span></div>
            {c.hops.map((h, i) => (
              <div key={i} className="hop">
                <span className={`hop-dot ${h.level === 'ERROR' || h.level === 'FATAL' ? 'bad' : h.level === 'WARN' ? 'warn' : ''}`} />
                <div><div className="small"><span className="badge outline">{h.source}</span> <span className="mono">{h.ts}</span> <b>{h.level}</b></div>
                  <pre>{h.raw}</pre></div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

function Logs({ id }) {
  const [source, setSource] = useState('netbanking.log')
  const [q, setQ] = useState('')
  const [level, setLevel] = useState('')
  const [res, setRes] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => getJSON(`/api/incidents/${id}/logs?source=${source}&q=${encodeURIComponent(q)}&level=${level}&limit=300`).then(setRes).catch(() => setRes(null)), 200)
    return () => clearTimeout(t)
  }, [id, source, q, level])
  const comp = COMPONENTS.find(c => c.src === source)
  return (
    <div>
      <div className="log-tools">
        <div className="tabs">{COMPONENTS.map(c => <button key={c.src} className={source === c.src ? 'active' : ''} onClick={() => setSource(c.src)}>{c.src}</button>)}</div>
      </div>
      <div className="log-tools">
        <input className="input" placeholder="Filter (regex), e.g. deadlock|timeout|TXN-MB-" value={q} onChange={e => setQ(e.target.value)} aria-label="Filter log lines" />
        <select className="input" value={level} onChange={e => setLevel(e.target.value)} aria-label="Level" style={{ maxWidth: 140 }}>
          <option value="">All levels</option><option value="error">ERROR</option><option value="warn">WARN</option><option value="fatal">FATAL</option>
        </select>
        <span className="small muted">{comp?.fmt} · {res ? `${fmt.num(res.matched)} of ${fmt.num(res.total)} lines` : '…'}</span>
      </div>
      <div className="logview" role="log">
        {res?.lines.map((l, i) => <div key={i} className={`ll ${/ERROR|FATAL|"level":"error"|\[error\]|Warning| 5\d\d | 429 /.test(l) ? 'err' : /WARN|"level":"warn"|#/.test(l) ? 'wrn' : ''}`}>{l}</div>)}
      </div>
    </div>
  )
}

function Scorecard({ scores, active }) {
  const rows = scores.rca.per_incident
  return (
    <div className="card card-pad">
      <div className="card-title"><h3>RCA scorecard</h3><span>engine output vs. the generator's answer key (truth.json is never read by the engine) · {scores.online ? scores.model : 'offline'} run</span></div>
      <div style={{ overflowX: 'auto' }}>
        <table className="data">
          <thead><tr><th>Incident</th><th>Expected</th><th>Found</th><th>Detection lag</th><th>Window overlap</th><th>Journeys (P / R)</th><th>Margin</th><th>Events</th><th>Time</th></tr></thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.id} className={r.id === active ? 'hl' : ''}>
                <td><b>{r.id}</b></td><td>{shortLabel(r.expected)}</td>
                <td><span className={`badge ${r.top1 ? 'good' : 'bad'}`}>{r.top1 ? '✓ ' : '✗ '}{shortLabel(r.predicted)}</span></td>
                <td>{r.detect_lag_min} min</td><td>{fmt.pct(r.window_iou)}</td><td>{fmt.pct(r.journey_precision)} / {fmt.pct(r.journey_recall)}</td>
                <td>{r.margin}</td><td>{fmt.num(r.events)}</td><td>{fmt.ms(r.ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="small muted" style={{ marginTop: 8 }}>Robustness: the same ten failure modes re-generated with {scores.rca.variants.n / 10} other random seeds (different volumes, timings and noise):
        top-1 {fmt.pct(scores.rca.variants.top1)} on {scores.rca.variants.n} variants. Journey precision below 100% means the engine also flags journeys that only slowed down.</div>
    </div>
  )
}

function TxDrawer({ tx, onClose }) {
  const [tone, label] = OUTCOME[tx.outcome] || ['muted', '…']
  return (
    <Drawer eyebrow="Transaction trace" title={tx.ref} onClose={onClose}>
      <div className="tx">
        {tx.loading && <div className="empty small">Tracing…</div>}
        {tx.fetchError && <div className="empty small">{tx.fetchError}</div>}
        {tx.outcome && (
          <>
            <div className="tx-head">
              <span className={`badge ${tone}`}>{label}</span>
              <span className="small muted">{tx.journey} · {tx.channel === 'mobile' ? 'mobile app' : 'Netbanking'} · {tx.day} {tx.time}{tx.amount ? ` · ₹${fmt.num(tx.amount, 2)}` : ''}</span>
            </div>
            <div className="card card-pad soft">
              <div className="eyebrow">Customer view</div>
              <p style={{ margin: '4px 0' }}>{tx.summary}</p>
              {tx.incident && <p className="small" style={{ margin: 0 }}>{tx.incident.customer_message}</p>}
            </div>
            <div className="eyebrow" style={{ marginTop: 14 }}>Engineer view · {tx.events.length} events across formats</div>
            {tx.events.map((e, i) => (
              <div key={i} className="hop">
                <span className={`hop-dot ${e.level === 'ERROR' || e.level === 'FATAL' ? 'bad' : e.level === 'WARN' ? 'warn' : ''}`} />
                <div><div className="small"><span className="badge outline">{e.source}</span> <span className="mono">{e.ts}</span> <b>{e.level}</b></div><pre>{e.raw}</pre></div>
              </div>
            ))}
          </>
        )}
      </div>
    </Drawer>
  )
}
