import { createRoot } from 'react-dom/client'
import { portal } from './api.js'
import App from './App.jsx'
import AuthGate from './portals/AuthGate.jsx'
import CustomerSite from './portals/CustomerSite.jsx'
import EngineerApp from './portals/EngineerApp.jsx'
import './styles.css'
import './portals/inb.css'

// Three portals, three URLs: /customer (also /), /engineer and /admin. Each has its own sign-in.
const titles = { customer: 'India National Bank | Personal Banking', engineer: 'INB Support Console', admin: 'INB Banking Help Desk · Admin' }
document.title = titles[portal]
const root = createRoot(document.getElementById('root'))
if (portal === 'engineer') root.render(<EngineerApp />)
else if (portal === 'admin') root.render(<AuthGate>{auth => <App auth={auth} />}</AuthGate>)
else root.render(<CustomerSite />)
