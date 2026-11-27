/** Renders the assistant's plain-text answer: **bold** headings, numbered steps, [n] citations as buttons. */
function inline(text, onCite, keyBase) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[\d+\]|`[^`]+`)/g)
  return parts.map((p, i) => {
    const k = `${keyBase}-${i}`
    const cite = p.match(/^\[(\d+)\]$/)
    if (cite && !onCite) return <span key={k} className="cite plain">{cite[1]}</span>
    if (cite) return <button key={k} className="cite" onClick={() => onCite?.(Number(cite[1]))} title={`Open source ${cite[1]}`}>{cite[1]}</button>
    if (p.startsWith('**') && p.endsWith('**')) return <b key={k}>{p.slice(2, -2)}</b>
    if (p.length > 2 && p.startsWith('`') && p.endsWith('`')) return <code key={k} className="logline">{p.slice(1, -1)}</code>
    return p
  })
}

/** hideCites: drop the [n] markers (the customer chat lists the guides under the answer instead of numbering them inline). */
export default function Answer({ text, onCite, hideCites }) {
  const blocks = (hideCites ? (text || '').replace(/\s*\[\d+\]/g, '') : text || '').split(/\n{2,}/)
  return (
    <div className="answer">
      {blocks.map((block, bi) => {
        const lines = block.split('\n').filter(Boolean)
        const out = []
        let list = []
        let bullets = []
        const flush = () => {
          if (list.length) out.push(<ol key={`ol-${bi}-${out.length}`}>{list.map((l, i) => <li key={i}>{inline(l, onCite, `${bi}-l${i}`)}</li>)}</ol>)
          if (bullets.length) out.push(<ul key={`ul-${bi}-${out.length}`}>{bullets.map((l, i) => <li key={i}>{inline(l, onCite, `${bi}-b${i}`)}</li>)}</ul>)
          list = []
          bullets = []
        }
        lines.forEach((line, li) => {
          const m = line.match(/^\s*\d+[.)]\s+(.*)$/)
          if (m) { list.push(m[1]); return }
          const b = line.match(/^\s*[-•]\s+(.*)$/)
          if (b) { bullets.push(b[1]); return }
          flush()
          if (/^\*\*[^*]+\*\*$/.test(line.trim())) out.push(<h4 key={`h-${bi}-${li}`}>{line.trim().slice(2, -2)}</h4>)
          else out.push(<p key={`p-${bi}-${li}`}>{inline(line, onCite, `${bi}-${li}`)}</p>)
        })
        flush()
        return out
      })}
    </div>
  )
}
