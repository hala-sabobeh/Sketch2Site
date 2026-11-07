function keyOf(node: Node): string | null {
  return node.nodeType === Node.ELEMENT_NODE ? (node as Element).getAttribute('data-id') : null
}

function canReuse(current: Node, next: Node): boolean {
  if (current.nodeType !== next.nodeType || current.nodeName !== next.nodeName) return false
  if (keyOf(current) !== keyOf(next)) return false
  if (current.nodeName === 'IFRAME') return (current as Element).getAttribute('src') === (next as Element).getAttribute('src')
  return true
}

function syncAttributes(current: Element, next: Element) {
  for (const { name } of Array.from(current.attributes)) {
    if (!next.hasAttribute(name)) current.removeAttribute(name)
  }
  for (const { name, value } of Array.from(next.attributes)) {
    if (current.getAttribute(name) !== value) current.setAttribute(name, value)
  }
}

function adopt(document: Document, node: Node): Node {
  return document.importNode(node, true)
}

function morphNode(current: Node, next: Node) {
  if (current.nodeType === Node.ELEMENT_NODE) {
    syncAttributes(current as Element, next as Element)
    if (current.nodeName !== 'IFRAME') morphChildren(current, next)
  } else if (current.nodeValue !== next.nodeValue) {
    current.nodeValue = next.nodeValue
  }
}

export function morphChildren(current: Node, next: Node) {
  const document = current.ownerDocument as Document
  const keyed = new Map<string, Node>()
  for (const child of Array.from(current.childNodes)) {
    const key = keyOf(child)
    if (key) keyed.set(key, child)
  }

  let cursor = current.firstChild
  for (const wanted of Array.from(next.childNodes)) {
    const key = keyOf(wanted)
    const match = key ? keyed.get(key) : cursor
    if (key) keyed.delete(key)
    if (match && match === cursor && canReuse(match, wanted)) {
      morphNode(match, wanted)
      cursor = match.nextSibling
    } else if (match && key && canReuse(match, wanted)) {
      current.insertBefore(match, cursor)
      morphNode(match, wanted)
    } else {
      current.insertBefore(adopt(document, wanted), cursor)
    }
  }

  while (cursor) {
    const following: ChildNode | null = cursor.nextSibling
    current.removeChild(cursor)
    cursor = following
  }
}
