import { useEffect, useState } from 'react'
import { getCustomers, getOrders } from './api.js'
import ChatPanel from './components/ChatPanel.jsx'
import Header from './components/Header.jsx'
import OrdersPage from './components/OrdersPage.jsx'

// The whole shopper app: a header with a demo sign-in, the "Your orders" page,
// and the support chat that slides in from the right.
export default function App() {
  const [customers, setCustomers] = useState([])
  const [customerId, setCustomerId] = useState(localStorage.getItem('shopnest.customer'))
  const [orders, setOrders] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [chatOpen, setChatOpen] = useState(false)
  const [starter, setStarter] = useState(null)   // a question to send when the chat opens

  useEffect(() => {
    getCustomers()
      .then((list) => {
        setCustomers(list)
        setCustomerId((id) => (list.some((c) => c.id === id) ? id : list[0]?.id ?? null))
      })
      .catch((e) => { setError(e.message); setLoading(false) })
  }, [])

  useEffect(() => {
    if (!customerId) return
    localStorage.setItem('shopnest.customer', customerId)
    setLoading(true)
    setError(null)
    getOrders(customerId)
      .then(setOrders)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [customerId])

  const customer = customers.find((c) => c.id === customerId)

  function switchCustomer(id) {
    if (id === customerId) return
    setCustomerId(id)
    setChatOpen(false)
    setStarter(null)
  }

  function openHelp(order) {
    setStarter(order ? { text: `I need help with my order ${order.id}.` } : null)
    setChatOpen(true)
  }

  return (
    <>
      <Header customers={customers} customer={customer} onSwitch={switchCustomer} onOpenChat={() => openHelp(null)} />
      <OrdersPage customer={customer} orders={orders} loading={loading} error={error} onHelp={openHelp} />
      {customer && (
        <>
          <ChatPanel
            key={customer.id}
            customer={customer}
            open={chatOpen}
            onClose={() => setChatOpen(false)}
            starter={starter}
          />
          {!chatOpen && (
            <button className="chat-launcher" onClick={() => openHelp(null)} aria-label="Open support chat">
              <span aria-hidden="true">💬</span> Chat with us
            </button>
          )}
        </>
      )}
    </>
  )
}
