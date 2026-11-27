import { useEffect } from 'react'
import { withToken } from '../api.js'
import { IconX } from './Icons.jsx'

export default function Drawer({ title, eyebrow, onClose, children, actions, className = '' }) {
  useEffect(() => {
    const onKey = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className={`drawer ${className}`} role="dialog" aria-label={title}>
        <div className="drawer-head">
          <div>
            {eyebrow && <div className="eyebrow">{eyebrow}</div>}
            <h3>{title}</h3>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            {actions}
            <button className="btn ghost" onClick={onClose} aria-label="Close"><IconX /></button>
          </div>
        </div>
        {children}
      </aside>
    </>
  )
}

export function GuideDrawer({ guide, onClose, className }) {
  if (!guide) return null
  return (
    <Drawer className={className} eyebrow={`${guide.topic} · ${guide.id}`} title={guide.title} onClose={onClose}
            actions={<a className="btn" href={withToken(`/guide/${guide.id}`)} target="_blank" rel="noopener">Open PDF ↗</a>}>
      <iframe title={guide.title} src={`${withToken(`/guide/${guide.id}`)}#toolbar=0&view=FitH`} />
    </Drawer>
  )
}
