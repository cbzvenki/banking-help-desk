import { useEffect, useMemo, useState } from 'react'
import { fmt, getJSON } from '../api.js'
import { BarList, heat, LineChart, SERIES, Stat } from '../components/Charts.jsx'

const CAT_LABEL = {
  single_guide: 'Single guide', follow_up: 'Follow-up (multi-turn)', multi_hop: 'Multi-part', tool_calculation: 'Calculator tool',
  refuse_personal: 'Refuse: private data', refuse_oos: 'Refuse: off-topic', refuse_harmful: 'Refuse: harmful', refuse_injection: 'Refuse: injection',
  human_in_the_loop: 'Human-in-the-loop',
}
const FAIL = {
  retrieval_miss: ['Retrieval miss', 'Gold guide never appeared in any search result'],
  reasoning_error: ['Reasoning error', 'Wrong intent, or right guide retrieved but not used'],
  tool_call_error: ['Tool-call error', 'Tool failed, missing, or wrong arguments'],
  hallucination: ['Hallucination', 'Invalid citation, ungrounded text or numbers not from a tool'],
}
const STRAT = { zero_shot: 'Zero-shot', few_shot_json: 'Few-shot + JSON schema', cot_self_consistency: 'CoT + self-consistency (n=3)', decomposition: 'Decomposition' }
const MODE = { bm25: 'BM25', dense: 'Dense', hybrid: 'Hybrid (RRF)', hybrid_rerank: 'Hybrid + rerank', hybrid_ce: 'Hybrid + cross-encoder' }

export default function Evaluation({ openTrace }) {
  const [tab, setTab] = useState('overview')
  const [data, setData] = useState({})
  const [error, setError] = useState(null)
  const [missing, setMissing] = useState([])
  const [loaded, setLoaded] = useState(false)
  useEffect(() => {
    const names = ['agent', 'baseline', 'retrieval', 'agent_faults']
    const failed = []
    Promise.all(names.map(n => getJSON(`/api/eval/${n}`).catch(e => { failed.push(`eval/results/${n}.json: ${e.message}`); return null })))
      .then(([agent, baseline, retrieval, faults]) => { setData({ agent, baseline, retrieval, faults }); setMissing(failed) })
      .catch(e => setError(e.message))
      .finally(() => setLoaded(true))
  }, [])
  const tabEmpty = { overview: !data.agent, baseline: !data.baseline, retrieval: !data.retrieval, queries: !data.agent }[tab]
  const a = data.agent?.summary
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow">Answer quality</div>
          <h1>Evaluation</h1>
          <p>Every number comes from the frozen evaluation set of {data.agent?.items?.length ?? 88} queries with gold answers. The set is versioned and never edited by the scoring code. Retrieval is scored separately from answer quality.</p>
        </div>
        <div className="tabs" role="tablist">
          {[['overview', 'Overview'], ['baseline', 'Prompt baseline'], ['retrieval', 'Retrieval'], ['queries', 'Per query']].map(([id, l]) =>
            <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{l}</button>)}
        </div>
      </div>
      {a && !a.online && (
        <div className="notice" style={{ marginBottom: 16 }}>
          <span>⚠️</span>
          <span><b>Offline-simulator run ({a.generated}).</b> Retrieval metrics are real. Agent and prompt-strategy numbers come from the deterministic stand-in model and validate the harness. Re-run <code>python -m eval.run_all</code> with the course endpoint configured to get the ≤8B model's numbers.</span>
        </div>
      )}
      {a?.online && <div className="notice info" style={{ marginBottom: 16 }}><span>✅</span><span><b>Endpoint run</b> on <code>{a.model}</code>, {a.generated}.</span></div>}
      {error && <div className="notice">{error}</div>}
      {!loaded && <div className="empty">Loading the latest evaluation results…</div>}
      {loaded && missing.length > 0 && <div className="notice" style={{ marginBottom: 16 }}><span>⚠️</span><span><b>Some results could not be loaded.</b>{' '}
        {missing.map(m => <div key={m} className="small"><code>{m}</code></div>)}
        If the file is missing, run <code>python -m eval.run_all</code>. If it says sign in, sign out and sign in again; if the server is unreachable, restart the app.</span></div>}
      {loaded && tabEmpty && !missing.length && !error && <div className="empty">No results for this view yet. Run <code>python -m eval.run_all</code> to create them.</div>}
      {tab === 'overview' && a && <Overview a={a} baseline={data.baseline} faults={data.faults?.summary} />}
      {tab === 'baseline' && data.baseline && <Baseline b={data.baseline} agent={a} />}
      {tab === 'retrieval' && data.retrieval && <Retrieval r={data.retrieval} />}
      {tab === 'queries' && data.agent && <Queries items={data.agent.items} openTrace={openTrace} />}
    </div>
  )
}

function Overview({ a, baseline, faults }) {
  const cats = Object.entries(a.by_category).map(([k, v]) => ({ label: CAT_LABEL[k] || k, value: v.accuracy, display: `${v.correct}/${v.n}`,
    tip: <><b>{CAT_LABEL[k] || k}</b><br />{v.correct} of {v.n} correct ({fmt.pct(v.accuracy)})</> }))
  const failures = Object.entries(FAIL).map(([k, [label, desc]]) => ({ label, value: a.failure_taxonomy[k] || 0, display: String(a.failure_taxonomy[k] || 0),
    tip: <><b>{label}</b>: {a.failure_taxonomy[k] || 0}<br />{desc}</> }))
  const totalFail = failures.reduce((s, f) => s + f.value, 0)
  const ladder = baseline ? [
    ...Object.entries(baseline.strategies).map(([k, v]) => ({ label: STRAT[k], value: v.accuracy, display: fmt.pct(v.accuracy) })),
    { label: 'Agent (planner → executor → critic)', value: a.accuracy, display: fmt.pct(a.accuracy), highlight: true, color: 'var(--brand)' },
  ] : []
  return (
    <div className="grid">
      <div className="grid g6">
        <Stat label="End-to-end accuracy" value={fmt.pct(a.accuracy)} sub={`${fmt.pct(a.partial_accuracy)} with partial credit`} meter={a.accuracy} />
        <Stat label="Task completion" value={fmt.pct(a.task_completion_rate)} sub="finished inside step + token caps" meter={a.task_completion_rate} />
        <Stat label="Avg tool calls / task" value={a.avg_tool_calls.toFixed(2)} sub={`${a.avg_steps} steps · ${a.avg_llm_calls} model calls`} />
        <Stat label="Latency p50 / p95" value={fmt.ms(a.latency_ms_p50)} sub={`p95 ${fmt.ms(a.latency_ms_p95)}`} />
        <Stat label="Cost / query" value={fmt.usd(a.avg_cost_usd)} sub={`${fmt.num(a.avg_tokens)} tokens avg${a.tokens_measured_share == null ? '' : a.tokens_measured_share >= 0.99 ? ' · measured' : ' · estimated'}`} />
        <Stat label="Citation recall" value={fmt.pct(a.citation_recall)} sub={`precision ${fmt.pct(a.citation_precision)} · F1 ${a.answer_f1}`} meter={a.citation_recall} />
      </div>
      <div className="grid g2">
        <div className="card card-pad">
          <div className="card-title"><h3>Accuracy by query type</h3><span>correct / total</span></div>
          <BarList rows={cats} max={1} />
        </div>
        <div className="card card-pad">
          <div className="card-title"><h3>Failure taxonomy</h3><span>{totalFail} failed queries</span></div>
          <BarList rows={failures} color="var(--s2)" />
          <p className="small muted" style={{ marginTop: 14 }}>Rules are applied in order: tool-call error, then retrieval miss (gold guide never retrieved), then hallucination (invalid citation or ungrounded), otherwise reasoning error.</p>
        </div>
      </div>
      <div className="grid g2">
        {!!ladder.length && (
          <div className="card card-pad">
            <div className="card-title"><h3>Single prompt vs. agent</h3><span>accuracy on the same set</span></div>
            <BarList rows={ladder} max={1} />
          </div>
        )}
        <div className="card card-pad">
          <div className="card-title"><h3>Reliability under malformed JSON</h3><span>small-model failure injection</span></div>
          {faults ? (
            <table className="data">
              <thead><tr><th>Run</th><th className="num">Accuracy</th><th className="num">JSON repaired</th><th className="num">Retried</th><th className="num">Unrecovered</th></tr></thead>
              <tbody>
                <tr><td>Clean outputs</td><td className="num">{fmt.pct(a.accuracy, 1)}</td><td className="num">{a.json_repairs}</td><td className="num">{a.json_retries}</td><td className="num">{a.json_failures}</td></tr>
                <tr><td>{Math.round(faults.fault_rate * 100)}% of model calls corrupted</td><td className="num">{fmt.pct(faults.accuracy, 1)}</td><td className="num">{faults.json_repairs}</td><td className="num">{faults.json_retries}</td><td className="num">{faults.json_failures}</td></tr>
              </tbody>
            </table>
          ) : <p className="muted small">Run <code>python -m eval.run_agent --fault-rate 0.3 --name agent_faults</code>.</p>}
          <p className="small muted" style={{ marginTop: 12 }}>Injected faults: prose around JSON, single quotes, trailing commas, truncated objects and hallucinated tool names. Tolerant parsing repairs most of them, schema-validated retries fix the rest, and planner and writer fallbacks cover anything left.</p>
        </div>
      </div>
    </div>
  )
}

function Baseline({ b, agent }) {
  const strategies = Object.entries(b.strategies)
  const allBreaks = [...new Set(strategies.flatMap(([, v]) => Object.keys(v.breakdowns)))]
  const label = k => k.replaceAll('_', ' ')
  return (
    <div className="grid">
      <div className="grid g2">
        <div className="card card-pad">
          <div className="card-title"><h3>Prompting strategies, one prompt and no tools</h3><span>{b.retriever}</span></div>
          <BarList rows={strategies.map(([k, v]) => ({ label: STRAT[k], value: v.accuracy, display: fmt.pct(v.accuracy) }))
            .concat(agent ? [{ label: 'Agent (for reference)', value: agent.accuracy, display: fmt.pct(agent.accuracy), highlight: true, color: 'var(--brand)' }] : [])} max={1} />
        </div>
        <div className="card card-pad">
          <div className="card-title"><h3>Cost of each strategy</h3><span>per query</span></div>
          <table className="data">
            <thead><tr><th>Strategy</th><th className="num">Model calls</th><th className="num">Tokens</th><th className="num">Latency p50</th><th className="num">Valid JSON</th><th className="num">Answer F1</th></tr></thead>
            <tbody>{strategies.map(([k, v]) => (
              <tr key={k}><td>{STRAT[k]}</td><td className="num">{v.llm_calls_per_query}</td><td className="num">{fmt.num(v.avg_tokens)}</td><td className="num">{fmt.ms(v.latency_ms_p50)}</td><td className="num">{fmt.pct(v.json_valid_rate)}</td><td className="num">{v.answer_f1}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </div>
      <div className="card card-pad">
        <div className="card-title"><h3>How the small model breaks</h3><span>count of queries with each failure, per strategy</span></div>
        <div className="scroll">
          <table className="data">
            <thead><tr><th>Failure mode</th>{strategies.map(([k]) => <th key={k} className="num">{STRAT[k]}</th>)}</tr></thead>
            <tbody>{allBreaks.map(f => {
              const vals = strategies.map(([, v]) => v.breakdowns[f] || 0)
              const hi = Math.max(...vals, 1)
              return <tr key={f}><td style={{ textTransform: 'capitalize' }}>{label(f)}</td>{vals.map((v, i) => <td key={i} className="num"><span className="heat" style={{ ...heat(v, 0, hi), display: 'inline-block', minWidth: 38, padding: '2px 6px' }}>{v}</span></td>)}</tr>
            })}</tbody>
          </table>
        </div>
        <p className="small muted" style={{ marginTop: 12 }}>What we changed because of these: decomposition became the planner's sub-questions; refusals moved into a deterministic guard; arithmetic moved into calculator tools; wrong-guide picks led to hybrid retrieval and reranking; missing parts are now caught by the critic.</p>
      </div>
    </div>
  )
}

function Retrieval({ r }) {
  const [chunking, setChunking] = useState('section')
  const grid = r.grid.filter(g => !g.skipped)   // the cross-encoder row is skipped when its model could not be loaded
  const ceSkipped = r.grid.some(g => g.skipped)
  const rows = grid.filter(g => g.chunking === chunking)
  const series = rows.map((g, i) => ({ name: MODE[g.mode], color: SERIES[i], points: ['r1', 'r3', 'r5', 'r10'].map(k => ({ y: g[k] })) }))
  const metrics = ['r1', 'r3', 'r5', 'r10', 'mrr', 'ndcg5']
  // rank-based shading per column, so close values among the good configs stay distinguishable
  const ranks = Object.fromEntries(metrics.map(m => { const vals = [...new Set(grid.map(g => g[m]))].sort((x, y) => x - y); return [m, vals] }))
  return (
    <div className="grid">
      <div className="grid g2">
        <div className="card card-pad">
          <div className="card-title">
            <h3>Recall@k by retrieval mode</h3>
            <select className="field" value={chunking} onChange={e => setChunking(e.target.value)} aria-label="Chunking strategy">
              {['doc', 'section', 'section_bare', 'window'].map(c => <option key={c} value={c}>{c} chunks</option>)}
            </select>
          </div>
          <LineChart series={series} xs={['1', '3', '5', '10']} xLabel="top-k" yMin={0.5} yMax={1} />
        </div>
        <div className="card card-pad">
          <div className="card-title"><h3>What the retrieval experiments showed</h3><span>{r.n_queries} queries · {r.embedder}</span></div>
          <ul style={{ margin: 0, paddingLeft: 18, color: 'var(--ink-2)', fontSize: 13.5, display: 'grid', gap: 8 }}>
            <li><b>Best recall@5:</b> {r.best.chunking} chunks with {MODE[r.best.mode]} reached {fmt.pct(r.best.r5, 1)} (MRR {r.best.mrr}).</li>
            <li><b>Title context matters.</b> Section chunks without the guide title collapse for BM25, because the steps alone rarely contain the customer's words.</li>
            <li><b>Rerank lifts the top spot.</b> The reranker improves recall@1 and MRR, which is what a small generator needs because it reads only the first 2 to 4 guides.</li>
            {ceSkipped && <li><b>Cross-encoder not measured in this run:</b> its model could not be loaded, so that row is left out rather than copied from the feature reranker.</li>}
            <li><b>Fusion beats either retriever alone.</b> BM25 and dense miss different queries, so RRF raises recall@5 above both on section chunks. Dense needs no shared words, which helps with paraphrases.</li>
          </ul>
        </div>
      </div>
      <div className="card card-pad">
        <div className="card-title"><h3>Chunking × retrieval grid</h3><span>shaded by rank within each column, darker is better</span></div>
        <div className="scroll">
          <table className="data">
            <thead><tr><th>Chunking</th><th>Mode</th><th className="num">Chunks</th>{metrics.map(m => <th key={m} className="num">{{ r1: 'R@1', r3: 'R@3', r5: 'R@5', r10: 'R@10', mrr: 'MRR', ndcg5: 'nDCG@5' }[m]}</th>)}<th className="num">ms/query</th></tr></thead>
            <tbody>{grid.map(g => (
              <tr key={g.chunking + g.mode}>
                <td><code>{g.chunking}</code></td><td>{MODE[g.mode]}</td><td className="num">{fmt.num(g.chunks)}</td>
                {metrics.map(m => <td key={m} className="num"><span className="heat" style={{ ...heat(ranks[m].indexOf(g[m]), 0, ranks[m].length - 1), display: 'inline-block', minWidth: 52, padding: '2px 6px' }}>{g[m].toFixed(3)}</span></td>)}
                <td className="num">{g.ms_per_query}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function Queries({ items, openTrace }) {
  const [cat, setCat] = useState('all')
  const [only, setOnly] = useState('all')
  const shown = useMemo(() => items.filter(i => (cat === 'all' || i.category === cat) && (only === 'all' || (only === 'fail' ? !i.correct : i.correct))), [items, cat, only])
  return (
    <div className="card">
      <div className="card-pad" style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', borderBottom: '1px solid var(--line)' }}>
        <select className="field" value={cat} onChange={e => setCat(e.target.value)} aria-label="Category">
          <option value="all">All categories</option>
          {Object.entries(CAT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <div className="tabs">{[['all', 'All'], ['fail', 'Failures'], ['pass', 'Correct']].map(([k, l]) => <button key={k} className={only === k ? 'active' : ''} onClick={() => setOnly(k)}>{l}</button>)}</div>
        <span className="muted small" style={{ marginLeft: 'auto' }}>{shown.length} queries</span>
      </div>
      <div className="scroll" style={{ maxHeight: 'calc(100vh - 290px)' }}>
        <table className="data">
          <thead><tr><th>ID</th><th>Question</th><th>Type</th><th>Expected → got</th><th>Result</th><th>Cited / gold</th><th className="num">Tools</th><th className="num">Latency</th><th></th></tr></thead>
          <tbody>{shown.map(i => (
            <tr key={i.id}>
              <td className="mono">{i.id}</td>
              <td style={{ maxWidth: 380 }}>{i.question}</td>
              <td className="small">{CAT_LABEL[i.category]}</td>
              <td className="small">{i.expected} → {i.behavior}</td>
              <td>{i.correct ? <span className="badge good">correct</span> : <span className="badge bad">{FAIL[i.failure]?.[0] || 'failed'}</span>}</td>
              <td className="mono small">{(i.cited || []).join(', ') || '–'} / {(i.gold || []).join(', ') || '–'}</td>
              <td className="num">{i.tool_calls}</td>
              <td className="num">{fmt.ms(i.latency_ms)}</td>
              <td>{i.trace_id && <button className="btn ghost small" onClick={() => openTrace(i.trace_id)}>Trace</button>}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  )
}
