import { useState } from 'react'

export const SERIES = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)']

export function useTip() {
  const [tip, setTip] = useState(null)
  const show = (e, content) => setTip({ x: e.clientX + 14, y: e.clientY + 14, content })
  const hide = () => setTip(null)
  const node = tip ? <div className="tip" style={{ left: tip.x, top: tip.y }}>{tip.content}</div> : null
  return { show, hide, node }
}

export function Stat({ label, value, sub, meter, badge, className = '' }) {
  return (
    <div className={`card stat ${className}`}>
      <div className="label"><span>{label}</span>{badge}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
      {meter != null && <div className="meter" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(1, meter)) * 100}%` }} /></div>}
    </div>
  )
}

/** Horizontal bars, one series. rows: [{label, value, display?, color?, tip?, highlight?}] */
export function BarList({ rows, max, format = v => v, color = 'var(--s1)' }) {
  const tip = useTip()
  const top = max ?? Math.max(...rows.map(r => r.value), 1e-9)
  return (
    <div className="barlist" role="list">
      {rows.map(r => (
        <div key={r.label} role="listitem" className={`bar-row ${r.highlight ? 'hl' : ''}`}
             onMouseMove={e => tip.show(e, r.tip || <><b>{r.label}</b>: {r.display ?? format(r.value)}</>)} onMouseLeave={tip.hide}>
          <span className="lbl" title={r.label}>{r.label}</span>
          <span className="track"><span className="fill" style={{ width: `${(r.value / top) * 100}%`, background: r.color || color }} /></span>
          <span className="val">{r.display ?? format(r.value)}</span>
        </div>
      ))}
      {tip.node}
    </div>
  )
}

/** Multi-series line chart with crosshair tooltip. series: [{name, color, points:[{x, y}]}] x is categorical. */
export function LineChart({ series, xs, xLabel = '', yMin = 0, yMax = 1, height = 240, format = v => v.toFixed(2) }) {
  const [hover, setHover] = useState(null)
  const W = 560, H = height, L = 40, R = 96, T = 12, B = 30
  const x = i => L + (i * (W - L - R)) / Math.max(1, xs.length - 1)
  const y = v => T + (1 - (v - yMin) / (yMax - yMin)) * (H - T - B)
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(t => yMin + t * (yMax - yMin))
  return (
    <div style={{ position: 'relative' }}>
      <div className="legend">{series.map(s => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
      <svg viewBox={`0 0 ${W} ${H + 10}`} width="100%" role="img" aria-label="line chart"
           onMouseLeave={() => setHover(null)}
           onMouseMove={e => {
             const box = e.currentTarget.getBoundingClientRect()
             const px = ((e.clientX - box.left) / box.width) * W
             let best = 0
             xs.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i })
             setHover(best)
           }}>
        {ticks.map(t => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--line)" />
            <text x={L - 8} y={y(t) + 4} fontSize="11" textAnchor="end" fill="var(--ink-3)">{format(t)}</text>
          </g>
        ))}
        {xs.map((v, i) => <text key={v} x={x(i)} y={H - 10} fontSize="11" textAnchor="middle" fill="var(--ink-3)">{v}</text>)}
        <text x={(L + W - R) / 2} y={H + 4} fontSize="11" textAnchor="middle" fill="var(--ink-3)">{xLabel}</text>
        {hover != null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="var(--line-strong)" strokeDasharray="3 3" />}
        {series.map(s => (
          <g key={s.name}>
            <polyline fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" points={s.points.map((p, i) => `${x(i)},${y(p.y)}`).join(' ')} />
            {s.points.map((p, i) => <circle key={i} cx={x(i)} cy={y(p.y)} r={hover === i ? 5 : 4} fill={s.color} stroke="var(--surface)" strokeWidth="2" />)}
          </g>
        ))}
        {/* direct labels at line ends, nudged apart */}
        {(() => {
          const ends = series.map(s => ({ name: s.name, v: s.points[s.points.length - 1].y, color: s.color })).sort((a, b) => b.v - a.v)
          let last = -1e9
          return ends.map(e => {
            let py = y(e.v) + 4
            if (py - last < 13) py = last + 13
            last = py
            return <text key={e.name} x={W - R + 8} y={py} fontSize="11" fill="var(--ink-2)">{e.name}</text>
          })
        })()}
      </svg>
      {hover != null && (
        <div className="tip" style={{ position: 'absolute', left: `${(x(hover) / W) * 100}%`, top: 30, transform: 'translateX(12px)' }}>
          <b>{xLabel} {xs[hover]}</b>
          {series.map(s => <div key={s.name}><span style={{ color: s.color }}>●</span> {s.name}: {format(s.points[hover].y)}</div>)}
        </div>
      )}
    </div>
  )
}

/** Sequential single-hue cell shade for heat tables. */
export function heat(v, lo, hi) {
  const steps = ['var(--seq-100)', 'var(--seq-200)', 'var(--seq-300)', 'var(--seq-400)', 'var(--seq-500)', 'var(--seq-600)']
  const t = hi === lo ? 1 : (v - lo) / (hi - lo)
  const i = Math.max(0, Math.min(steps.length - 1, Math.round(t * (steps.length - 1))))
  return { background: steps[i], color: i >= 3 ? '#fff' : 'var(--ink)' }
}
