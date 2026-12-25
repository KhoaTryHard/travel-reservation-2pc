import { NAMES, NODE_LABEL, S, node, fresh, coordTxs, decided, notify } from './state.js';
import { $, h, setText, setClass, setHidden, shortId, stateCls, tag, syncList } from './dom.js';
import { api } from './api.js';

function partState(name, tx) {
  const n = node(name);
  if (!n || !n.snapshot) return { text: '?', cls: 'muted' };
  const r = n.snapshot.reservations.find((x) => x.tx === tx);
  return r ? { text: r.state, cls: stateCls(r.state) } : { text: '—', cls: 'muted' };
}
function txStatus(t) {
  if (!decided(t))
    return { text: 'Đang xử lý', long: 'Đang xử lý — chưa có quyết định cuối.', cls: 'warn' };
  const word = t.state === 'COMMITTED' ? 'COMMIT' : 'ABORT';
  return t.complete
    ? {
        text: 'Hoàn tất',
        long: `Đã ${word} — đủ xác nhận (ACK 2/2).`,
        cls: t.state === 'COMMITTED' ? 'ok' : 'bad',
      }
    : {
        text: 'Chờ xác nhận',
        long: `Đã quyết định ${word}, đang chờ xác nhận (ACK ${t.ack.length}/2).`,
        cls: 'warn',
      };
}
const FILTERS = {
  all: () => true,
  processing: (t) => !decided(t),
  commit: (t) => t.state === 'COMMITTED',
  abort: (t) => t.state === 'ABORTED',
  pending: (t) => decided(t) && !t.complete,
};

export async function refreshDetail() {
  const tx = S.selectedTx;
  if (!tx) return;
  try {
    const r = await api('GET', '/api/transactions/' + encodeURIComponent(tx), null, 8000);
    if (tx === S.selectedTx) S.detail = { tx, status: r.status, body: r.data, err: '' };
  } catch (e) {
    if (tx === S.selectedTx)
      S.detail = {
        tx,
        status: 0,
        body: S.detail && S.detail.tx === tx ? S.detail.body : null,
        err: 'Mất kết nối dashboard',
      };
  }
}

/* ----- bảng giao dịch + chi tiết ----- */
export function selectTx(tx) {
  S.selectedTx = tx;
  S.detail = null;
  notify();
  refreshDetail().then(notify);
}
export function renderTx() {
  const list = coordTxs(),
    co = node('coordinator'),
    f = fresh(co);
  setText($('#tx-fresh'), 'Coordinator: ' + f.text);
  setClass($('#tx-fresh'), 'fresh ' + f.cls);
  for (const b of document.querySelectorAll('#tx-filters button')) {
    const on = String(b.dataset.filter === S.filter);
    if (b.getAttribute('aria-pressed') !== on) b.setAttribute('aria-pressed', on);
  }
  const rows = list ? list.filter(FILTERS[S.filter]) : [];
  const empty = $('#tx-empty');
  let msg = '';
  if (!S.overview) msg = 'Đang chờ dữ liệu đầu tiên…';
  else if (!list)
    msg = 'Không xác định — chưa đọc được Coordinator, không suy ra “chưa có giao dịch”.';
  else if (list.length === 0) msg = 'Chưa có giao dịch nào.';
  else if (rows.length === 0) msg = 'Không có giao dịch khớp bộ lọc.';
  setHidden(empty, !msg);
  setText(empty, msg);
  syncList(
    $('#tx-body'),
    rows,
    (t) => t.tx,
    () =>
      h(
        'tr',
        {},
        h('td', {}, h('button', { type: 'button', class: 'linklike' })),
        h('td', { class: 'mono' }),
        h('td'),
        h('td'),
        h('td'),
        h('td'),
        h('td'),
      ),
    (tr, t) => {
      const c = tr.children,
        btn = c[0].firstChild;
      setText(btn, shortId(t.tx));
      btn.setAttribute('aria-label', 'Xem giao dịch ' + t.tx);
      const sel = t.tx === S.selectedTx;
      if (sel) btn.setAttribute('aria-current', 'true');
      else btn.removeAttribute('aria-current');
      setClass(tr, sel ? 'sel' : '');
      setText(c[1], t.token);
      const put = (cell, text, cls) => {
        const cur = cell.firstChild;
        if (!cur || cur.textContent !== text || cur.className !== 'tag ' + cls)
          cell.replaceChildren(tag(text, cls));
      };
      put(c[2], t.state, stateCls(t.state));
      const a = partState('airline', t.tx),
        hh = partState('hotel', t.tx);
      put(c[3], a.text, a.cls);
      put(c[4], hh.text, hh.cls);
      setText(c[5], `${t.ack.length}/2`);
      const s = txStatus(t);
      put(c[6], s.text, s.cls);
    },
  );
}
function detailModel() {
  const tx = S.selectedTx,
    d = S.detail && S.detail.tx === tx ? S.detail : null;
  if (d && d.body && d.body.nodes)
    return {
      nodes: d.body.nodes,
      transaction: d.body.transaction,
      status: d.status,
      err: d.err,
      source: 'api',
    };
  if (!S.overview) return null;
  const nodes = {};
  for (const name of NAMES) {
    const n = node(name);
    const snap = n.snapshot ? JSON.parse(JSON.stringify(n.snapshot)) : null;
    if (snap)
      for (const key of Object.keys(snap))
        if (Array.isArray(snap[key]) && key !== 'inventory')
          snap[key] = snap[key].filter((x) => x.tx === tx);
    nodes[name] = { ...n, snapshot: snap };
  }
  const tr = nodes.coordinator.snapshot ? nodes.coordinator.snapshot.transactions[0] || null : null;
  return {
    nodes,
    transaction: tr,
    status: d ? d.status : 0,
    err: d ? d.err : '',
    source: 'overview',
  };
}
export function renderDetail() {
  const box = $('#tx-detail'),
    tx = S.selectedTx;
  if (!tx) {
    if (box.dataset.sig !== 'none') {
      box.dataset.sig = 'none';
      box.replaceChildren(
        h('h3', { text: 'Chi tiết giao dịch' }),
        h('p', {
          class: 'note',
          text: 'Chọn một giao dịch trong bảng để xem payload, ACK, reservation, khóa và events từng node.',
        }),
      );
    }
    return;
  }
  const m = detailModel();
  const sig = JSON.stringify([
    tx,
    m && m.status,
    m && m.err,
    m && m.source,
    m && m.transaction,
    m &&
      NAMES.map((n) => {
        const x = m.nodes[n];
        return [x.snapshot, x.stale, x.error && x.error.code, x.last_success_at];
      }),
    S.dashDown,
  ]);
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  const parts = [
    h(
      'h3',
      {},
      'Giao dịch ',
      h('span', { class: 'mono', text: tx }),
      ' ',
      h('button', {
        type: 'button',
        class: 'secondary',
        onclick: () => {
          S.selectedTx = null;
          S.detail = null;
          notify();
        },
        text: 'Bỏ chọn',
      }),
    ),
  ];
  if (!m) {
    parts.push(h('p', { class: 'note', text: 'Chưa có dữ liệu.' }));
    box.replaceChildren(...parts);
    return;
  }
  if (m.status === 404)
    parts.push(
      h('p', {
        class: 'status ok',
        text: 'Coordinator đọc được và xác nhận không có giao dịch này.',
      }),
    );
  if (m.status === 502 || m.status === 504)
    parts.push(
      h('p', {
        class: 'status warn',
        text: 'Không đọc được Coordinator — không kết luận giao dịch không tồn tại. Dữ liệu node khác (nếu có) ở dưới.',
      }),
    );
  if (m.err) parts.push(h('p', { class: 'status warn', text: m.err + ' — hiển thị dữ liệu cũ.' }));
  if (m.source === 'overview' && !m.err)
    parts.push(
      h('p', { class: 'meta', text: 'Chưa lấy được chi tiết từ API; đang dùng dữ liệu overview.' }),
    );
  const t = m.transaction;
  if (t) {
    const s = txStatus(t);
    parts.push(
      h(
        'dl',
        { class: 'kv' },
        h('dt', { text: 'Token' }),
        h('dd', { class: 'mono', text: t.token }),
        h('dt', { text: 'Payload' }),
        h('dd', { text: `Airline ${t.payload.airline} • Hotel ${t.payload.hotel}` }),
        h('dt', { text: 'Quyết định' }),
        h('dd', {}, tag(t.state, stateCls(t.state))),
        h('dt', { text: 'ACK' }),
        h('dd', {
          text: t.ack.length ? `${t.ack.join(', ')} (${t.ack.length}/2)` : 'chưa có (0/2)',
        }),
        h('dt', { text: 'Tình trạng' }),
        h('dd', {}, tag(s.long, s.cls)),
      ),
    );
  }
  for (const name of NAMES) {
    const n = m.nodes[name],
      f = fresh(n),
      snap = n.snapshot;
    const kids = [
      h('h3', {}, NODE_LABEL[name], ' ', h('span', { class: 'fresh ' + f.cls, text: f.text })),
    ];
    if (!snap) kids.push(h('p', { class: 'note', text: 'Không xác định / chưa có snapshot.' }));
    else {
      if (name !== 'coordinator') {
        kids.push(
          h(
            'p',
            { class: 'line' },
            'Reservation: ',
            snap.reservations.length
              ? snap.reservations.map((r) => [
                  tag(r.state, stateCls(r.state)),
                  ` ${r.resource == null ? '(tombstone)' : r.resource} `,
                ])
              : '—',
          ),
        );
        kids.push(
          h(
            'p',
            { class: 'line' },
            'Khóa: ',
            snap.locks.length ? snap.locks.map((l) => `${l.resource} `) : 'không giữ khóa',
          ),
        );
      }
      kids.push(
        snap.events.length
          ? h(
              'div',
              { class: 'tablewrap' },
              h(
                'table',
                { class: 'data', 'aria-label': 'Events của ' + NODE_LABEL[name] },
                h(
                  'thead',
                  {},
                  h(
                    'tr',
                    {},
                    h('th', { text: 'seq' }),
                    h('th', { text: 'Trạng thái' }),
                    h('th', { text: 'Thời điểm (UTC, chỉ để quan sát)' }),
                  ),
                ),
                h(
                  'tbody',
                  {},
                  snap.events
                    .slice()
                    .sort((a, b) => a.seq - b.seq)
                    .map((e) =>
                      h(
                        'tr',
                        {},
                        h('td', { text: String(e.seq) }),
                        h('td', {}, tag(e.state, stateCls(e.state))),
                        h('td', { class: 'mono', text: e.at || '' }),
                      ),
                    ),
                ),
              ),
            )
          : h('p', { class: 'meta', text: 'Chưa có event cho giao dịch này.' }),
      );
    }
    parts.push(h('div', {}, ...kids));
  }
  parts.push(
    h('p', {
      class: 'hint',
      text: 'Events xếp theo seq trong từng node. Không suy ra thứ tự thời gian toàn cục từ timestamp khác node.',
    }),
  );
  box.replaceChildren(...parts);
}
