import { useEffect, useRef, useState } from 'react'
import { sendMessage } from '../api.js'
import RichText from './RichText.jsx'

const SUGGESTIONS = [
  'Where is my order?',
  'Can I return something?',
  'What is your return policy?',
  'Recommend earbuds under $60',
]

// The support chat. App gives it a new `key` when the shopper changes, so the
// conversation always starts fresh for each account (like signing out and in).
export default function ChatPanel({ customer, open, onClose, starter }) {
  const [messages, setMessages] = useState([])        // {role: 'user'|'bot'|'error', text}
  const [conversationId, setConversationId] = useState(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const listRef = useRef(null)
  const inputRef = useRef(null)
  const lastStarter = useRef(null)

  // Keep the newest message in view.
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, busy])

  useEffect(() => { if (open) inputRef.current?.focus() }, [open])

  async function send(text) {
    const message = text.trim()
    if (!message || busy) return
    setDraft('')
    setMessages((m) => [...m, { role: 'user', text: message }])
    setBusy(true)
    try {
      const res = await sendMessage(customer.id, message, conversationId)
      setConversationId(res.conversation_id)
      setMessages((m) => [...m, { role: 'bot', text: res.answer }])
    } catch (e) {
      setMessages((m) => [...m, { role: 'error', text: `Sorry, something went wrong. ${e.message}` }])
    } finally {
      setBusy(false)
      inputRef.current?.focus()
    }
  }

  // "Get help with this order" on the orders page sends its question here.
  useEffect(() => {
    if (open && starter && starter !== lastStarter.current) {
      lastStarter.current = starter
      send(starter.text)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, starter])

  function newChat() {
    setMessages([])
    setConversationId(null)
    setDraft('')
  }

  return (
    <aside className={`chat ${open ? 'open' : ''}`} aria-label="Support chat" aria-hidden={!open}>
      <div className="chat-head">
        <div className="chat-title">
          <span className="bot-avatar" aria-hidden="true">S</span>
          <div>
            <strong>ShopNest Support</strong>
            <small>Usually replies in a few seconds</small>
          </div>
        </div>
        <div className="chat-head-actions">
          <button className="icon-btn" onClick={newChat} title="Start a new chat" aria-label="Start a new chat">↺</button>
          <button className="icon-btn" onClick={onClose} title="Close chat" aria-label="Close chat">✕</button>
        </div>
      </div>

      <div className="chat-body" ref={listRef} aria-live="polite">
        <div className="msg bot">
          <div className="bubble">
            <p>Hi {customer.first_name}! I can help with your orders, returns, cancellations, products and store policies. What can I do for you?</p>
          </div>
        </div>
        {messages.length === 0 && (
          <div className="chips">
            {SUGGESTIONS.map((s) => (
              <button key={s} className="chip" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            <div className="bubble">
              {m.role === 'bot' ? <RichText text={m.text} /> : <p>{m.text}</p>}
            </div>
          </div>
        ))}
        {busy && (
          <div className="msg bot">
            <div className="bubble typing" aria-label="Support is typing"><span /><span /><span /></div>
          </div>
        )}
      </div>

      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); send(draft) }}>
        <input
          ref={inputRef}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Type your message"
          maxLength={2000}
          aria-label="Message"
        />
        <button className="btn primary" type="submit" disabled={busy || !draft.trim()}>Send</button>
      </form>
    </aside>
  )
}
