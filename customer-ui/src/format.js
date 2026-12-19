// Small helpers for showing dates, money and order status the way a shop would.

export const money = (n) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n)

export const niceDate = (iso) => {
  if (!iso) return ''
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

const STATUS = {
  processing: { label: 'Processing', tone: 'neutral' },
  shipped: { label: 'Shipped', tone: 'blue' },
  out_for_delivery: { label: 'Out for delivery', tone: 'blue' },
  delivered: { label: 'Delivered', tone: 'green' },
  cancelled: { label: 'Cancelled', tone: 'grey' },
  returned: { label: 'Returned', tone: 'grey' },
}

export const statusOf = (s) => STATUS[s] ?? { label: s, tone: 'neutral' }

export function orderSummary(order) {
  if (order.status === 'delivered') return `Delivered ${niceDate(order.delivered_date)}`
  if (order.est_delivery && ['shipped', 'out_for_delivery', 'processing'].includes(order.status))
    return `Arriving by ${niceDate(order.est_delivery)}`
  return statusOf(order.status).label
}
