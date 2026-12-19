// All calls to the Python API live here, so components never build URLs themselves.
// In development Vite forwards /api to http://127.0.0.1:8000 (see vite.config.js).

async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      // not JSON: keep the status text
    }
    throw new Error(detail)
  }
  return res.json()
}

export const getCustomers = () => request('/customers')

export const getOrders = (customerId) => request(`/customers/${encodeURIComponent(customerId)}/orders`)

// conversationId is null for the first message; the API returns one to send next time.
export const sendMessage = (customerId, message, conversationId) =>
  request('/chat', {
    method: 'POST',
    body: JSON.stringify({ customer_id: customerId, message, conversation_id: conversationId }),
  })
