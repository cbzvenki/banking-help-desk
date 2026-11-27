import { useEffect, useState } from 'react'
import { postJSON } from '../api.js'
import { GuideDrawer } from '../components/Drawer.jsx'
import { IconSearch } from '../components/Icons.jsx'

const STAGES = [
  ['bm25', 'BM25 (sparse)', 'Keyword match with typo correction and banking synonyms. Rare words weigh more.'],
  ['dense', 'Dense vectors', 'Embedding similarity. Finds paraphrases with no shared words.'],
  ['hybrid', 'Hybrid · RRF', 'Reciprocal Rank Fusion of both lists (k = 60). Robust to either one failing.'],
  ['rerank', 'Reranked', 'Query-guide cross-features: title and body coverage, bigrams, dense score, fusion.'],
]
const FEATS = [['title', 'Title coverage', 'var(--s1)', 0.34], ['body', 'Body coverage', 'var(--s2)', 0.2], ['bigram', 'Phrase (bigram)', 'var(--s3)', 0.14], ['dense', 'Dense cosine', 'var(--s4)', 0.2], ['fusion', 'Fusion rank', 'var(--s5)', 0.12]]
const EXAMPLES = ['The ATM swallowed my card', 'my card got nicked', 'money cut but upi says failed', 'statment from 2 yrs ago', 'set up autopay for electricity bill']

export default function RetrievalLab() {
  const [query, setQuery] = useState(EXAMPLES[0])
  const [chunking, setChunking] = useState('section')
  const [res, setRes] = useState(null)
  const [focus, setFocus] = useState(null)
  const [guide, setGuide] = useState(null)
  const [error, setError] = useState(null)

  const run = async (q = query, c = chunking) => {
    setError(null)
    try { setRes(await postJSON('/api/retrieval/explain', { query: q, chunking: c })) } catch (e) { setError(e.message) }
  }
  useEffect(() => { run() }, [])

  const rerankIds = res?.stages.rerank?.map(r => r.id) || []
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow">Search quality</div>
          <h1>Retrieval lab</h1>
          <p>See how one query moves through each retrieval stage. Hover over a guide to follow it across the columns. This is the diagnostic used to separate retrieval misses from generator errors.</p>
        </div>
      </div>
      <form className="card card-pad" style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 16 }} onSubmit={e => { e.preventDefault(); run() }}>
        <IconSearch style={{ color: 'var(--ink-3)' }} />
        <input className="field" style={{ flex: 1, minWidth: 260 }} value={query} onChange={e => setQuery(e.target.value)} aria-label="Query" />
        <select className="field" value={chunking} onChange={e => { setChunking(e.target.value); run(query, e.target.value) }} aria-label="Chunking">
          <option value="section">Section chunks + title</option><option value="doc">Whole-guide chunks</option>
          <option value="section_bare">Section chunks, no title</option><option value="window">24-word sliding window</option>
        </select>
        <button className="btn primary">Retrieve</button>
        <div style={{ width: '100%', display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {EXAMPLES.map(e => <button type="button" key={e} className="chip" onClick={() => { setQuery(e); run(e) }}>{e}</button>)}
        </div>
      </form>
      {error && <div className="notice">{error}</div>}
      {res && (
        <>
          <div className="small muted" style={{ marginBottom: 10 }}>
            ★ marks guides that end up in the final top 4 · Normalised query terms: {res.terms.length ? res.terms.map(t => <code key={t} style={{ marginRight: 6 }}>{t}</code>) : <i>none in the vocabulary (dense only)</i>} · {res.chunks} chunks indexed
          </div>
          <div className="stage-cols">
            {STAGES.map(([key, title, desc]) => (
              <div key={key} className="card stage">
                <h4>{title}</h4>
                <div className="desc">{desc}</div>
                {(res.stages[key] || []).slice(0, 8).map((r, i) => {
                  const finalPos = rerankIds.indexOf(r.id)
                  return (
                    <div key={r.id} className={`rank ${focus === r.id ? 'focus' : ''}`} onMouseEnter={() => setFocus(r.id)} onMouseLeave={() => setFocus(null)}
                         onClick={() => setGuide(r)} style={{ cursor: 'pointer' }} title={`${r.id} · open guide`}>
                      <span className="pos">{i + 1}</span>
                      <span className="t" title={r.title}>{r.title}</span>
                      <span className="sc">{key !== 'rerank' && finalPos >= 0 && finalPos < 4 ? '★ ' : ''}{Number(r.score).toFixed(3)}</span>
                    </div>
                  )
                })}
                {!(res.stages[key] || []).length && <div className="muted small">No match</div>}
              </div>
            ))}
          </div>
          <div className="card card-pad" style={{ marginTop: 16 }}>
            <div className="card-title"><h3>Why the reranker ordered them this way</h3><span>weighted feature contributions, top 5</span></div>
            <div className="legend">{FEATS.map(([k, l, c, w]) => <span key={k}><i style={{ background: c, height: 8, width: 8 }} />{l} ×{w}</span>)}</div>
            <div style={{ display: 'grid', gap: 9 }}>
              {(res.stages.rerank || []).slice(0, 5).map(r => {
                const f = res.features[r.id]
                return (
                  <div key={r.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(160px, 300px) minmax(0, 1fr) 60px', gap: 12, alignItems: 'center', fontSize: 13 }}>
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.title}</span>
                    <div className="stack" style={{ width: `${Math.min(100, f.score * 100)}%` }}>
                      {FEATS.map(([k, l, c, w]) => <i key={k} title={`${l}: ${f[k]} × ${w}`} style={{ background: c, flex: Math.max(0, f[k]) * w }} />)}
                    </div>
                    <b style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{f.score.toFixed(3)}</b>
                  </div>
                )
              })}
            </div>
            <p className="small muted" style={{ marginTop: 12 }}>The agent treats a top reranker score under 0.30 as "no guide covers this" and declines instead of guessing. That threshold was calibrated on the off-topic queries in the evaluation set.</p>
          </div>
        </>
      )}
      <GuideDrawer guide={guide} onClose={() => setGuide(null)} />
    </div>
  )
}
