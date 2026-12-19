// Shows the assistant's reply. Models sometimes answer with short lists or **bold**,
// so this turns those into real list items and <strong> tags. It builds React
// elements (no innerHTML), so nothing in a reply can inject HTML into the page.

function inline(text, keyBase) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4
      ? <strong key={`${keyBase}-${i}`}>{part.slice(2, -2)}</strong>
      : part,
  )
}

const BULLET = /^\s*(?:[-*•]|\d+[.)])\s+/

export default function RichText({ text }) {
  const blocks = []
  let list = null
  text.split('\n').forEach((raw, i) => {
    const line = raw.trimEnd()
    if (BULLET.test(line)) {
      if (!list) {
        list = { ordered: /^\s*\d/.test(line), items: [] }
        blocks.push(list)
      }
      list.items.push(line.replace(BULLET, ''))
    } else {
      list = null
      if (line.trim()) blocks.push({ text: line, key: i })
    }
  })
  return blocks.map((b, i) => {
    if (b.items) {
      const Tag = b.ordered ? 'ol' : 'ul'
      return <Tag key={i}>{b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}</Tag>
    }
    return <p key={i}>{inline(b.text, i)}</p>
  })
}
