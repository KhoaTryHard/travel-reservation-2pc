/* ---------- tiện ích DOM ---------- */
export const $ = (sel, root = document) => root.querySelector(sel);
export function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity))
    if (kid != null && kid !== false)
      e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
}
export const setText = (n, t) => {
  if (n.textContent !== t) n.textContent = t;
};
export const setClass = (n, c) => {
  if (n.className !== c) n.className = c;
};
export const setHidden = (n, b) => {
  if (n.hidden !== b) n.hidden = b;
};
export const setDisabled = (n, b) => {
  if (n.disabled !== b) n.disabled = b;
};
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const shortId = (s) => (typeof s === 'string' ? s.slice(0, 8) : '—');
export function clock(x) {
  if (!x) return 'chưa có';
  const d = x instanceof Date ? x : new Date(x);
  return Number.isNaN(d.getTime()) ? 'không rõ' : d.toLocaleTimeString('vi-VN', { hour12: false });
}
export function stateCls(s) {
  if (s === 'COMMITTED') return 'ok';
  if (s === 'ABORTED') return 'bad';
  if (s === 'PREPARED' || s === 'PREPARING' || s === 'ACTIVE') return 'warn';
  return 'muted';
}
export const tag = (text, cls) => h('span', { class: 'tag ' + cls, text });

/* Đồng bộ danh sách theo khóa: giữ nguyên phần tử (focus, vùng chọn) khi polling. */
export function syncList(parent, items, keyOf, create, update) {
  const existing = new Map();
  for (const ch of Array.from(parent.children)) existing.set(ch.dataset.key, ch);
  let prev = null;
  for (const item of items) {
    const key = String(keyOf(item));
    let node = existing.get(key);
    if (node) existing.delete(key);
    else {
      node = create(item);
      node.dataset.key = key;
    }
    update(node, item);
    const expected = prev ? prev.nextSibling : parent.firstChild;
    if (node !== expected) parent.insertBefore(node, expected);
    prev = node;
  }
  existing.forEach((n) => n.remove());
}
