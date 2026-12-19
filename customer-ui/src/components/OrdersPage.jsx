import { money, niceDate, orderSummary, statusOf } from '../format.js'

// The "Your orders" page a signed-in shopper lands on. Each order has a
// "Get help" button that opens the chat already asking about that order.
export default function OrdersPage({ customer, orders, loading, error, onHelp }) {
  return (
    <main className="page">
      <div className="page-head">
        <div>
          <h1>Your orders</h1>
          {customer && (
            <p className="muted">
              {customer.name} · {customer.city}
              {customer.plus_member && <span className="plus">ShopNest Plus</span>}
            </p>
          )}
        </div>
        <button className="btn primary" onClick={() => onHelp(null)}>Chat with support</button>
      </div>

      {loading && <p className="muted">Loading your orders…</p>}
      {error && <p className="alert">Couldn't load your orders: {error}</p>}
      {!loading && !error && orders.length === 0 && <p className="muted">You have no orders yet.</p>}

      <div className="orders">
        {orders.map((o) => {
          const st = statusOf(o.status)
          return (
            <article className="order" key={o.id}>
              <div className="order-head">
                <div><small>Order placed</small><span>{niceDate(o.order_date)}</span></div>
                <div><small>Total</small><span>{money(o.total)}</span></div>
                <div className="order-id"><small>Order</small><span>{o.id}</span></div>
              </div>
              <div className="order-body">
                <div className="order-main">
                  <div className="order-status">
                    <span className={`pill ${st.tone}`}>{st.label}</span>
                    <span>{orderSummary(o)}</span>
                    {o.refund_status && <span className="muted">Refund {o.refund_status}</span>}
                  </div>
                  <ul className="items">
                    {o.items.map((it) => (
                      <li key={it.product_id}>
                        <span className="thumb" aria-hidden="true">{it.name[0]}</span>
                        <span className="item-name">{it.name}</span>
                        <span className="muted">{it.quantity > 1 ? `${it.quantity} × ` : ''}{money(it.unit_price)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <div className="order-actions">
                  <button className="btn" onClick={() => onHelp(o)}>Get help with this order</button>
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </main>
  )
}
