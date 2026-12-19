# ShopNest shopper app (React)

The customer-facing side of the support agent: a "Your orders" page and a support chat,
the way an end customer would see it. It talks to the Python API in
`src/support_agent/api.py` (`support-agent-api`). How to run it is in the main
[README](../README.md#shopper-app-react-what-a-real-customer-sees).

Plain JavaScript, React 19 and Vite. No router, no state library, no CSS framework, so
every file is small enough to read in one go.

## Files

| File | What it does |
|---|---|
| `src/main.jsx` | Mounts `<App />` into `index.html`. |
| `src/App.jsx` | Holds the state: the customer list, who is signed in, their orders, whether the chat is open. |
| `src/api.js` | Every call to the Python API. Components never build URLs themselves. |
| `src/components/Header.jsx` | Top bar with the "Hello, Asha" menu: a demo sign-in to pick the shopper. |
| `src/components/OrdersPage.jsx` | The order cards, each with a "Get help with this order" button. |
| `src/components/ChatPanel.jsx` | The chat: messages, suggestions, typing dots, the input box. Keeps the `conversation_id` the API returns, so follow-ups like "when will it arrive?" work. |
| `src/components/RichText.jsx` | Shows a reply's short lists and **bold** as real HTML, without ever using innerHTML. |
| `src/format.js` | Dates, money and order status labels. |
| `src/styles.css` | All the styling, in the same neutral colors as the visual guide. |
| `vite.config.js` | Dev server on port 5173; forwards `/api` to the API on port 8000. |

## How one message travels

1. You type in `ChatPanel` and press Send.
2. `api.js` posts `{customer_id, message, conversation_id}` to `/api/chat`.
3. The API finds that conversation's `ChatSession` (or starts one) and runs the
   LangGraph agent for the signed-in customer only.
4. The turn is logged and scored by the online evals behind the scenes.
5. The API returns `{conversation_id, answer}` and the bubble appears.

Switching shopper gives `ChatPanel` a new React `key`, so the old chat is thrown away,
and the API never reuses one customer's conversation for another.

## Ideas to practise testing on

- Playwright end-to-end tests: sign in as C003, ask about O1001 (someone else's order),
  and assert the reply doesn't leak it.
- Component tests with Vitest and React Testing Library for `RichText` and `format.js`.
- An accessibility check of the chat panel with axe.
