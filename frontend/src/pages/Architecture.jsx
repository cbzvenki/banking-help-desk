const FLOW = [
  { tag: 'Guard', color: 'var(--s4)', title: 'Screen & redact', text: 'PII redaction (Luhn-checked cards, Aadhaar, PAN, phone, OTP). Injection, harmful, private-data and off-topic screen.' },
  { tag: 'Planner', color: 'var(--s7)', title: 'Plan in JSON', text: 'Intent (answer / refuse / escalate / clarify), sub-questions, and up to 6 tool calls. Schema-validated, with retries.' },
  { tag: 'Executor', color: 'var(--s2)', title: 'Run tools', text: 'Hybrid search, read guide, calculators, transaction and incident tools, status, hand over to a person. Timeouts, loop guard, 10-step and token caps.' },
  { tag: 'Writer', color: 'var(--s1)', title: 'Grounded draft', text: 'Numbered steps with [n] citations, using only retrieved guides and tool output.' },
  { tag: 'Critic', color: 'var(--s3)', title: 'Check & revise', text: 'Code checks (citations, grounding, numbers, safety) plus a model critique. Up to 2 revisions, then extractive fallback.' },
]

const REQS = [
  { n: 'I', title: 'Task decomposition and frozen evaluation set', status: 'done', items: [
    'docs/01_task_specification.md: scope, what the assistant must refuse, and what a correct answer is',
    'eval/eval_set.jsonl: 88 realistic queries with gold guides and gold answers across 9 categories, including multi-turn, multi-part, calculator, refusal and human-in-the-loop',
  ] },
  { n: 'II', title: 'Prompt-engineering baseline', status: 'done', items: [
    'eval/run_baseline.py: one prompt, no agent, over the v1 BM25 retriever',
    'Four strategies: zero-shot, few-shot with JSON schema, chain-of-thought with self-consistency (n=3), decomposition',
    'Failure characterisation: invalid JSON, invalid citation, missed and over-refusal, wrong guide, incomplete multi-part, arithmetic without a tool',
  ] },
  { n: 'III', title: 'RAG over a real corpus', status: 'done', items: [
    '500 banking help PDFs in 20 topics, extended to 553 in 24 topics (customer articles, standard FAQs, internal runbooks and postmortems). Chunking experiments: whole guide, section with title, section without title, sliding window',
    'Hybrid retrieval: BM25 plus dense (course bge-small endpoint, local LSA fallback) fused with RRF, then a feature reranker',
    'Citation-grounded answers. recall@1/3/5/10, MRR and nDCG@5 measured separately from answer quality (eval/run_retrieval.py)',
  ] },
  { n: 'IV', title: 'Agentic layer', status: 'done', items: [
    'Hand-rolled planner → executor → critic loop (helpdesk/agent.py) with 11 tools; engineer-only tools are blocked in code for customers',
    'Persistent state across turns (SQLite): follow-ups resolved from memory, guides already shown are skipped',
    'Error handling: tool failures and timeouts, malformed JSON (repair, then retry with feedback), infinite loops (duplicate-call guard), 10-step and 12k-token caps',
  ] },
  { n: 'V', title: 'Evaluation and observability', status: 'done', items: [
    'End-to-end accuracy, task completion rate, average tool calls, cost and latency per query (eval/run_agent.py)',
    'Failure taxonomy: retrieval miss, reasoning error, tool-call error, hallucination',
    'OpenTelemetry tracing with a per-answer timing view, an admin audit log, and OTLP export to Jaeger or Langfuse',
  ] },
  { n: 'VI', title: 'Ship it', status: 'done', items: [
    'React front end, FastAPI back end, Dockerfile and docker-compose (app + Jaeger)',
    'Per-client token-bucket rate limiting, TTL answer cache, on-disk embedding and corpus caches',
    'Three portals on separate URLs with their own sign-in: customer website (/customer), support console (/engineer, customer data masked on the server) and admin dashboard (/admin)',
    'Responsible AI: prompt-injection tests against the corpus, PII handling, refusal policy, human-in-the-loop boundary for consequential actions',
  ] },
  { n: '+', title: 'Scope extension: transaction failures', status: 'done', items: [
    'Netbanking (Spring Boot, multi-line logs) and Mobile Banking (Node.js, JSON logs) on a shared Kubernetes cluster, ingress, NAT gateway, PostgreSQL and Redis',
    '10 failure scenarios with seven log formats each, plus a customer article, runbook and postmortem per scenario (helpdesk/incidents/)',
    'RCA engine: parsing, anomaly detection, hypothesis ranking with temporal precedence, traceId / txnRef correlation; 57-query second gold set (eval/run_incidents.py)',
  ] },
]

const SMALL = [
  ['One job per call', 'Planner, writer and critic prompts are short and single-purpose, each with one worked JSON example.'],
  ['Constrained output', 'response_format json_schema or json_object when the server supports it, pydantic validation, and repair-then-retry with the validation error.'],
  ['Tools, not mental arithmetic', 'EMI and deposit maths go through calculators. The critic checks that the stated numbers match the tool output.'],
  ['Guard rails in code', 'Refusals, PII redaction, the injection filter and the human-in-the-loop rule run outside the model, so they hold even when the model is talked around.'],
  ['Retrieval does the heavy lifting', 'Hybrid search and a reranker put the right guide first, because a weak generator mostly copies what is at the top.'],
  ['Critic plus fallbacks', 'Deterministic grounding and citation checks catch drift. If the writer keeps failing, an extractive answer from the guides is returned.'],
  ['Hard caps', '10 steps, 12k tokens and a duplicate-call guard per query, so a confused model can\'t loop or overspend.'],
]

export default function Architecture({ status }) {
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow">System design</div>
          <h1>Architecture</h1>
          <p>A multi-agent help desk system built only on a hosted ≤8B chat endpoint and an embeddings endpoint. No weights changed, no logits inspected, no frontier model.</p>
        </div>
      </div>
      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <div className="card-title"><h3>Request pipeline</h3><span>one OpenTelemetry trace per request</span></div>
        <div className="flow">
          {FLOW.map(f => (
            <div key={f.tag} className="node" style={{ borderTop: `3px solid ${f.color}` }}>
              <span className="tag" style={{ color: 'var(--ink-3)' }}>{f.tag}</span>
              <h4>{f.title}</h4><p>{f.text}</p>
            </div>
          ))}
        </div>
        <div className="grid g3" style={{ marginTop: 14 }}>
          <div className="node"><span className="tag" style={{ color: 'var(--ink-3)' }}>Knowledge</span><h4>{status?.documents ?? 553} PDFs → {((status?.documents ?? 553) * 3).toLocaleString()} chunks</h4><p>BM25 index + {status?.embedder || 'dense'} vectors, RRF fusion, feature reranker, document sanitiser.</p></div>
          <div className="node"><span className="tag" style={{ color: 'var(--ink-3)' }}>State</span><h4>SQLite memory & handovers</h4><p>Turns per session survive restarts. Handed-over chats wait for a support agent, who replies in the same chat.</p></div>
          <div className="node"><span className="tag" style={{ color: 'var(--ink-3)' }}>Serving</span><h4>FastAPI · React · Docker</h4><p>Streaming answers (SSE), {status?.rate_limit_per_min ?? 30} requests per minute per client, {Math.round((status?.cache?.ttl ?? 900) / 60)}-minute answer cache.</p></div>
        </div>
      </div>
      <div className="grid g2" style={{ alignItems: 'start' }}>
        <div className="card card-pad">
          <div className="card-title"><h3>Track B requirements</h3><span>requirement → where it is met</span></div>
          {REQS.map(r => (
            <div key={r.n} className="req">
              <div className="num">{r.n}</div>
              <div><h4>{r.title} <span className="badge good">met</span></h4><ul>{r.items.map(i => <li key={i}>{i}</li>)}</ul></div>
            </div>
          ))}
        </div>
        <div className="grid">
          <div className="card card-pad">
            <div className="card-title"><h3>What we did to compensate for a small model</h3><span>design choices</span></div>
            {SMALL.map(([t, d]) => <div key={t} className="req" style={{ gridTemplateColumns: '1fr' }}><div><h4>{t}</h4><div className="small" style={{ color: 'var(--ink-2)' }}>{d}</div></div></div>)}
          </div>
          <div className="card card-pad">
            <div className="card-title"><h3>Tools available to the executor</h3><span>{status?.tools?.length ?? 11}</span></div>
            <table className="data"><tbody>{(status?.tools || []).map(t => (
              <tr key={t.name}><td><code>{t.name}</code>{t.name === 'connect_to_agent' && <div><span className="badge warn">human takes over</span></div>}{t.role === 'engineer' && <div><span className="badge outline">engineer only</span></div>}</td><td className="small">{t.description}</td></tr>
            ))}</tbody></table>
          </div>
        </div>
      </div>
    </div>
  )
}
