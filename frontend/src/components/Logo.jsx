/** India National Bank (INB) logo: a navy shield-roundel with a rising-sun arc over three pillars and a base,
 *  a fictional brand made for this demo. `mono` renders it in one colour for dark backgrounds. */
export function LogoMark({ size = 40, mono = false, title = 'India National Bank' }) {
  const navy = mono ? 'currentColor' : '#0b2e5c'
  const gold = mono ? 'currentColor' : '#e0a526'
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={title}>
      <defs>
        <linearGradient id="inb-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={mono ? 'currentColor' : '#16427f'} />
          <stop offset="1" stopColor={navy} />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="60" height="60" rx="16" fill={mono ? 'none' : 'url(#inb-g)'} stroke={mono ? 'currentColor' : 'none'} strokeWidth="3" />
      {/* rising sun */}
      <path d="M17 30a15 15 0 0 1 30 0" fill="none" stroke={gold} strokeWidth="4" strokeLinecap="round" />
      <path d="M24 30a8 8 0 0 1 16 0Z" fill={gold} />
      {/* pediment, pillars and base of a bank */}
      <path d="M14 33.5h36" stroke={mono ? 'currentColor' : '#fff'} strokeWidth="3.2" strokeLinecap="round" />
      <path d="M20 37v10M32 37v10M44 37v10" stroke={mono ? 'currentColor' : '#fff'} strokeWidth="4" strokeLinecap="round" />
      <path d="M14 51h36" stroke={gold} strokeWidth="3.6" strokeLinecap="round" />
    </svg>
  )
}

export function Logo({ size = 40, sub, light = false }) {
  return (
    <span className={`inb-logo ${light ? 'light' : ''}`}>
      <LogoMark size={size} />
      <span className="inb-word">
        <b>India National Bank</b>
        <small>{sub || 'INB · Banking for every Indian'}</small>
      </span>
    </span>
  )
}
