import { useEffect, useState } from 'react'
import { fmt, getAuth, getJSON, setAuth } from '../api.js'
import Login from '../components/Login.jsx'
import { Logo, LogoMark } from '../components/Logo.jsx'
import ChatWidget from './ChatWidget.jsx'

// Everything on this page except the chat and the signed-in account panel is static demo content.
const NAV = ['Accounts', 'Cards', 'Loans', 'Deposits', 'Investments', 'Insurance', 'NRI', 'Offers']
const QUICK = [
  ['💳', 'Credit cards', 'Lifetime-free and rewards cards'], ['🏠', 'Home loans', 'From 8.40% p.a.*'], ['📈', 'Fixed deposits', 'Up to 7.25% p.a.*'],
  ['⚡', 'UPI & payments', 'Pay anyone, any bank'], ['🧾', 'Pay bills', 'Electricity, mobile, DTH'], ['📍', 'Locate us', '1,240 branches · 3,900 ATMs'],
]
const PRODUCTS = [
  { tag: 'Savings', title: 'INB Smart Savings Account', text: 'Zero-balance option, free UPI and IMPS, and up to 3.5% interest on your balance.', cta: 'Open in 10 minutes' },
  { tag: 'Cards', title: 'INB Rewards Credit Card', text: '5x reward points on dining and travel, fuel surcharge waiver, and contactless payments.', cta: 'Check eligibility' },
  { tag: 'Loans', title: 'Personal Loan in minutes', text: 'Up to ₹40 lakh, tenure up to 6 years, instant disbursal for pre-approved customers.', cta: 'See your offer' },
]
const RATES = [['7 days to 45 days', '3.50%', '4.00%'], ['1 year to < 2 years', '6.80%', '7.30%'], ['2 years to < 3 years', '7.00%', '7.50%'], ['3 years to 5 years', '6.75%', '7.25%']]

export default function CustomerSite() {
  const [auth, setAuthState] = useState(getAuth)
  const [loginOpen, setLoginOpen] = useState(false)
  const [accounts, setAccounts] = useState(null)
  const [ask, setAsk] = useState(null)

  useEffect(() => {
    const onAuth = () => setAuthState(getAuth())
    window.addEventListener('inb-auth', onAuth)
    return () => window.removeEventListener('inb-auth', onAuth)
  }, [])
  useEffect(() => {
    if (!auth) { setAccounts(null); return }
    getJSON('/api/customer/accounts').then(setAccounts).catch(() => setAccounts(null))
  }, [auth])

  const first = auth?.user?.name?.split(' ')[0]
  const openChat = q => setAsk({ q, at: Date.now() })

  return (
    <div className="inb">
      <div className="inb-util">
        <div className="inb-wrap">
          <nav aria-label="Segments"><a className="on">Personal</a><a>Priority</a><a>NRI</a><a>Business</a><a>Corporate</a></nav>
          <nav aria-label="Help"><a>Contact us</a><a>Locate us</a><a>Grievance redressal</a><a className="inb-lang">EN | हिं</a></nav>
        </div>
      </div>
      <header className="inb-head">
        <div className="inb-wrap">
          <a className="inb-home" href="/customer" aria-label="India National Bank home"><Logo size={46} /></a>
          <nav className="inb-nav" aria-label="Products">{NAV.map(n => <a key={n}>{n}</a>)}</nav>
          {auth ? (
            <div className="inb-user">
              <span className="inb-avatar" aria-hidden>{first?.[0]}</span>
              <span><small>Welcome back</small><b>{auth.user.name}</b></span>
              <button className="inb-btn ghost" onClick={() => setAuth(null)}>Log out</button>
            </div>
          ) : (
            <button className="inb-btn primary" onClick={() => setLoginOpen(true)}>Log in</button>
          )}
        </div>
      </header>

      <section className="inb-hero">
        <div className="inb-wrap inb-hero-grid">
          <div>
            <div className="inb-kicker">Welcome to India National Bank</div>
            <h1>{first ? <>Namaste, {first}.{' '}<br />Good to see you again.</> : <>Banking that's here for you,{' '}<br />every day, everywhere.</>}</h1>
            <p>Savings, cards, loans and payments from a bank that has served India for generations. Questions about a card, a UPI payment
              or a failed transfer? Our help desk answers in seconds, any time of day.</p>
            <div className="inb-cta">
              <button className="inb-btn gold" onClick={() => (auth ? openChat('Show my recent transactions') : setLoginOpen(true))}>{auth ? 'View my accounts' : 'Log in to Internet Banking'}</button>
              <button className="inb-btn outline-light" onClick={() => openChat('')}>Chat with INB Help Desk</button>
            </div>
            <div className="inb-trust"><span>🔒 256-bit encryption</span><span>🛡️ Zero-liability fraud protection</span><span>🕑 24×7 help desk</span></div>
          </div>
          <div className="inb-hero-card" aria-hidden>
            <div className="inb-card-visual">
              <LogoMark size={34} />
              <div className="chip-gold" />
              <div className="num">•••• •••• •••• 7712</div>
              <div className="row"><span>{auth ? auth.user.name.toUpperCase() : 'YOUR NAME'}</span><span>RuPay · Platinum</span></div>
            </div>
            <div className="inb-rate-pill">FD rates up to <b>7.25%</b> p.a. for senior citizens*</div>
          </div>
        </div>
      </section>

      <div className="inb-alert" role="note">
        <div className="inb-wrap"><b>Stay safe:</b> INB will never call, SMS or e-mail you for your PIN, OTP, password or card CVV. Report fraud on <b>1800-000-0000</b> (demo number).</div>
      </div>

      {auth && (
        <section className="inb-wrap inb-accounts" aria-label="Your accounts">
          <div className="inb-sec-head"><h2>Your accounts</h2><span>Masked for your security · as of 20 Nov 2026, 3:42 pm</span></div>
          <div className="inb-acc-grid">
            {(accounts?.accounts || []).map(a => (
              <div key={a.number} className="inb-acc">
                <small>{a.type}</small>
                <div className="mono">{a.number}</div>
                <b className={a.balance < 0 ? 'neg' : ''}>{a.balance < 0 ? 'Outstanding ' : ''}₹{fmt.num(Math.abs(a.balance), 2)}</b>
              </div>
            ))}
          </div>
          {!!accounts?.recent_transactions?.length && (
            <div className="inb-tx">
              <div className="inb-sec-head"><h3>Recent transactions</h3><span>Something wrong? Ask the help desk about it.</span></div>
              <table>
                <thead><tr><th>Date</th><th>Reference</th><th>Payment</th><th>Amount</th><th>Status</th><th /></tr></thead>
                <tbody>{accounts.recent_transactions.map(t => (
                  <tr key={t.ref}>
                    <td>{t.date.slice(8)} Nov, {t.time}</td><td className="mono">{t.ref}</td>
                    <td>{t.journey} · {t.channel === 'mobile' ? 'Mobile app' : 'Netbanking'}</td>
                    <td>{t.amount ? `₹${fmt.num(t.amount, 2)}` : '–'}</td>
                    <td><span className={`inb-status ${t.outcome.startsWith('success') ? 'ok' : t.outcome.startsWith('pending') ? 'pend' : 'fail'}`}>{OUTCOME[t.outcome] || t.outcome}</span></td>
                    <td><button className="inb-link" onClick={() => openChat(`What happened to my payment ${t.ref}?`)}>Ask about this</button></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <section className="inb-wrap inb-quick" aria-label="Quick links">
        {QUICK.map(([i, t, s]) => <a key={t} className="inb-quick-item"><span className="ico" aria-hidden>{i}</span><b>{t}</b><small>{s}</small></a>)}
      </section>

      <section className="inb-wrap">
        <div className="inb-sec-head"><h2>Made for the way you bank</h2><span>Offers for you</span></div>
        <div className="inb-products">
          {PRODUCTS.map(p => (
            <article key={p.title} className="inb-product">
              <span className="inb-tag">{p.tag}</span><h3>{p.title}</h3><p>{p.text}</p><a className="inb-link">{p.cta} →</a>
            </article>
          ))}
        </div>
      </section>

      <section className="inb-wrap inb-split">
        <div className="inb-rates">
          <div className="inb-sec-head"><h2>Fixed deposit rates</h2><span>Below ₹3 crore · w.e.f. 1 Nov 2026*</span></div>
          <table><thead><tr><th>Tenure</th><th>General</th><th>Senior citizens</th></tr></thead>
            <tbody>{RATES.map(r => <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>)}</tbody></table>
        </div>
        <div className="inb-help">
          <h2>Need help?</h2>
          <p>The INB Help Desk answers questions on cards, UPI, transfers, loans and statements, tells you if a service is disrupted,
            and, once you log in, checks what happened to your own transactions.</p>
          <div className="inb-help-chips">
            {['My UPI payment failed but money was debited', 'How do I block a lost debit card?', 'Is UPI down right now?', 'EMI on a 20 lakh home loan at 8.5% for 20 years'].map(q => (
              <button key={q} onClick={() => openChat(q)}>{q}</button>
            ))}
          </div>
        </div>
      </section>

      <footer className="inb-foot">
        <div className="inb-wrap inb-foot-grid">
          <div><Logo size={38} light /><p>Registered office: INB House, Connaught Place, New Delhi 110001 (demo address).</p></div>
          <div><b>Personal</b><a>Savings accounts</a><a>Credit cards</a><a>Home loans</a><a>Fixed deposits</a></div>
          <div><b>Help</b><a>Contact us</a><a>Grievance redressal</a><a>Report fraud</a><a>Service status</a></div>
          <div><b>About INB</b><a>Investor relations</a><a>Careers</a><a>Privacy policy</a><a>Terms of use</a></div>
        </div>
        <div className="inb-wrap inb-legal">India National Bank (INB) is a fictional bank created for an academic demonstration (IIT Kharagpur capstone project). Rates, products, addresses and numbers on this page are illustrative only. *T&amp;C apply.</div>
      </footer>

      {loginOpen && (
        <div className="inb-modal" role="dialog" aria-label="Log in">
          <div className="inb-modal-bg" onClick={() => setLoginOpen(false)} />
          <Login portal="customer" onDone={() => setLoginOpen(false)} onCancel={() => setLoginOpen(false)} />
        </div>
      )}
      <ChatWidget auth={auth} accounts={accounts} ask={ask} onLogin={() => setLoginOpen(true)} />
    </div>
  )
}

export const OUTCOME = {
  success: 'Successful', failed_not_debited: 'Failed · not debited', failed_debited: 'Failed · debited',
  pending: 'Pending', pending_reversal_initiated: 'Pending · reversal started', duplicate_debit: 'Debited twice', duplicate_debit_reversed: 'Duplicate reversed',
}
