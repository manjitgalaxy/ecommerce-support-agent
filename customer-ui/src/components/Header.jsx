import { useEffect, useRef, useState } from 'react'

// The top bar. The account menu is a demo sign-in: it lets you pick which mock
// shopper you are, the way a real site would show "Hello, Asha" once you log in.
export default function Header({ customers, customer, onSwitch, onOpenChat }) {
  const [open, setOpen] = useState(false)
  const menuRef = useRef(null)

  useEffect(() => {
    const close = (e) => { if (menuRef.current && !menuRef.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <a className="brand" href="/" aria-label="ShopNest home">
          <img src="/favicon.svg" alt="" width="28" height="28" />
          <span>ShopNest</span>
        </a>
        <nav className="topnav">
          <span className="topnav-link active">Your orders</span>
          <button className="topnav-link" onClick={onOpenChat}>Help</button>
        </nav>
        <div className="account" ref={menuRef}>
          <button className="account-btn" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}>
            <span className="avatar" aria-hidden="true">{customer?.first_name?.[0] ?? '?'}</span>
            <span className="account-text">
              <small>Hello,</small>
              <strong>{customer ? customer.first_name : 'Sign in'}</strong>
            </span>
            <span className="caret" aria-hidden="true">▾</span>
          </button>
          {open && (
            <div className="account-menu" role="menu">
              <div className="account-menu-title">Demo sign-in: choose a shopper</div>
              {customers.map((c) => (
                <button
                  key={c.id}
                  role="menuitemradio"
                  aria-checked={c.id === customer?.id}
                  className={`account-item ${c.id === customer?.id ? 'selected' : ''}`}
                  onClick={() => { onSwitch(c.id); setOpen(false) }}
                >
                  <span className="avatar small" aria-hidden="true">{c.first_name[0]}</span>
                  <span>
                    <strong>{c.name}</strong>
                    <small>{c.city}{c.plus_member ? ' · Plus member' : ''}</small>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
