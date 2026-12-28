import {
  REQ_KEY,
  S,
  storeSet,
  storeDel,
  node,
  nodeFresh,
  coordTxs,
  decided,
  notify,
} from './state.js';
import { $, h, setText, setClass, setHidden, setDisabled, tag } from './dom.js';
import { api, post, errText } from './api.js';
import { selectTx } from './transactions.js';

/* ----- đặt combo ----- */
export function newToken() {
  const d = new Date(),
    p = (x, n = 2) => String(x).padStart(n, '0');
  const rnd = Math.random().toString(36).slice(2, 6);
  return `booking-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}-${rnd}`;
}

// Sau khi tải lại trang, yêu cầu đang gửi có thể đã đến máy chủ.
const effStatus = (req) =>
  req && req.status === 'sending' && !S.inflight ? 'unknown' : req ? req.status : null;

function saveReq(req) {
  S.req = req;
  if (req) storeSet(REQ_KEY, req);
  else storeDel(REQ_KEY);
}

export function setBk(text, cls) {
  S.bkMsg = text ? { text, cls: cls || '' } : null;
}

function liveRecord(req) {
  const list = coordTxs();
  return list && req ? list.find((t) => t.token === req.token) || null : null;
}

function resultSummary(req, live) {
  const src = live || req;
  if (!src || !src.state) return null;
  const acks = Array.isArray(src.ack) ? src.ack.length : 0;
  if (src.state === 'COMMITTED')
    return src.complete
      ? { text: 'COMMITTED — đủ ACK Airline và Hotel.', cls: 'ok' }
      : { text: `Đã quyết định COMMIT, đang chờ xác nhận (ACK ${acks}/2).`, cls: 'warn' };
  if (src.state === 'ABORTED')
    return src.complete
      ? { text: 'ABORTED — đã phát quyết định tới cả hai bên (ACK 2/2).', cls: 'bad' }
      : { text: `Đã quyết định ABORT, đang chờ xác nhận (ACK ${acks}/2).`, cls: 'warn' };
  return {
    text: `Coordinator đang ghi trạng thái ${src.state} — chưa phải quyết định cuối.`,
    cls: 'warn',
  };
}
/* Chỉ mở lại biểu mẫu khi quyết định khớp cả mã và nội dung yêu cầu đang chờ. */
function settleFromCoordinator() {
  const req = S.req;
  if (S.inflight || effStatus(req) !== 'unknown' || !nodeFresh(node('coordinator'))) return;
  const t = liveRecord(req);
  if (
    !t ||
    !decided(t) ||
    !t.payload ||
    t.payload.airline !== req.airline ||
    t.payload.hotel !== req.hotel
  )
    return;
  saveReq({ ...req, status: 'done', tx: t.tx, state: t.state, ack: t.ack, complete: t.complete });
  S.draftToken = newToken();
  S.formMode = null;
  setBk(`Coordinator ghi quyết định cuối: ${t.state}.`, t.state === 'COMMITTED' ? 'ok' : 'bad');
}

export function renderBooking() {
  settleFromCoordinator();
  const req = S.req,
    st = effStatus(req),
    unresolved = st === 'unknown' || st === 'sending';
  const mode = unresolved ? 'locked' : 'free';
  const tokenEl = $('#bk-token'),
    airEl = $('#bk-airline'),
    hotelEl = $('#bk-hotel');
  if (S.formMode !== mode) {
    S.formMode = mode;
    if (mode === 'locked') {
      tokenEl.value = req.token;
      airEl.value = req.airline;
      hotelEl.value = req.hotel;
    } else {
      if (!S.draftToken) S.draftToken = newToken();
      tokenEl.value = S.draftToken;
    }
  }
  const lock = S.inflight || unresolved;
  for (const el of [tokenEl, airEl, hotelEl]) setDisabled(el, lock);
  setDisabled($('#bk-submit'), lock);
  setDisabled($('#bk-newtoken'), lock);
  setDisabled($('#bk-retry'), S.inflight || !req);
  setDisabled($('#bk-check'), S.inflight || !req || st === 'done');
  setDisabled($('#bk-discard'), S.inflight || !req);
  const lockEl = $('#bk-lock');
  setHidden(lockEl, !unresolved);
  setText(
    lockEl,
    unresolved
      ? `Có yêu cầu chưa xác định kết quả (mã ${req.token}). Chọn “Kiểm tra” hoặc “Gửi lại” trước khi đặt mới.`
      : '',
  );
  const status = $('#bk-status');
  const m = S.bkMsg;
  setText(status, m ? m.text : S.inflight ? 'Đang gửi yêu cầu…' : '');
  setClass(status, 'status ' + (m ? m.cls : ''));
  const box = $('#bk-result');
  const live = req ? liveRecord(req) : null;
  const useLive = live && nodeFresh(node('coordinator'));
  if (
    req &&
    st === 'done' &&
    useLive &&
    (live.state !== req.state || live.complete !== req.complete)
  )
    saveReq({ ...req, state: live.state, ack: live.ack, complete: live.complete });
  const sum = req ? resultSummary(req, useLive ? live : st === 'done' ? req : null) : null;
  const sig = JSON.stringify([req, useLive ? [live.state, live.complete] : null, st]);
  if (box.dataset.sig !== sig) {
    box.dataset.sig = sig;
    if (!req) box.replaceChildren();
    else
      box.replaceChildren(
        h(
          'dl',
          { class: 'kv' },
          h('dt', { text: 'Mã yêu cầu' }),
          h('dd', { class: 'mono', text: req.token }),
          h('dt', { text: 'Nội dung' }),
          h('dd', { text: `Airline ${req.airline} • Hotel ${req.hotel}` }),
          h('dt', { text: 'Giao dịch' }),
          h(
            'dd',
            {},
            req.tx
              ? h('button', {
                  type: 'button',
                  class: 'linklike',
                  onclick: () => selectTx(req.tx),
                  text: req.tx,
                })
              : 'chưa biết',
          ),
          h('dt', { text: 'Kết quả' }),
          h(
            'dd',
            {},
            st === 'done' || sum
              ? tag(sum ? sum.text : '—', sum ? sum.cls : 'muted')
              : tag('Chưa xác định kết quả — kiểm tra hoặc gửi lại cùng yêu cầu', 'warn'),
          ),
        ),
      );
  }
}

function readBookingForm() {
  return {
    token: $('#bk-token').value.trim(),
    airline: $('#bk-airline').value,
    hotel: $('#bk-hotel').value,
  };
}

async function sendBooking(payload) {
  if (S.inflight) return;
  S.inflight = true;
  const prev = S.req;
  const sameToken = prev && prev.token === payload.token;
  const req = {
    ...payload,
    status: 'sending',
    tx: sameToken ? prev.tx : null,
    state: null,
    ack: [],
    complete: false,
    savedAt: new Date().toISOString(),
  };
  saveReq(req); // Lưu trước khi gửi để có thể thử lại với cùng mã nếu mất kết nối.
  setBk('', '');
  notify();
  const restore = () => saveReq(prev);
  try {
    const r = await post('/api/bookings', payload, 40000);
    const d = r.data || {};
    if (r.status === 200 && typeof d.state === 'string' && typeof d.tx === 'string') {
      if (d.state === 'COMMITTED' || d.state === 'ABORTED') {
        saveReq({
          ...req,
          status: 'done',
          tx: d.tx,
          state: d.state,
          ack: d.ack || [],
          complete: !!d.complete,
        });
        S.draftToken = newToken();
        S.formMode = null;
        setBk(
          d.state === 'ABORTED'
            ? 'Quyết định ABORTED đã được ghi bền vững. Yêu cầu mới phải dùng mã mới.'
            : '',
          d.state === 'ABORTED' ? 'bad' : 'ok',
        );
      } else {
        saveReq({ ...req, status: 'unknown', tx: d.tx });
        setBk(
          `Coordinator mới ghi ${d.state}, chưa có quyết định cuối. Kiểm tra hoặc gửi lại cùng yêu cầu.`,
          'warn',
        );
      }
    } else if (r.status === 409 && d.error && d.error.code === 'token_conflict') {
      restore();
      setBk(
        'Mã này đã được dùng cho nội dung khác — không tạo giao dịch mới. Dùng nút “Mã mới” cho yêu cầu mới.',
        'bad',
      );
    } else if (r.status === 400 || r.status === 403 || r.status === 413) {
      restore();
      setBk('Yêu cầu bị từ chối trước khi thực hiện: ' + errText(r), 'bad');
    } else {
      saveReq({ ...req, status: 'unknown', tx: d.tx || req.tx || null });
      setBk(
        'Chưa xác định kết quả — kiểm tra hoặc gửi lại cùng yêu cầu. (' + errText(r) + ')',
        'warn',
      );
    }
  } catch (e) {
    saveReq({ ...req, status: 'unknown' });
    setBk(
      'Chưa xác định kết quả — kiểm tra hoặc gửi lại cùng yêu cầu. (Mất phản hồi: ' +
        (e.aborted ? 'hết thời gian chờ' : 'lỗi mạng') +
        ')',
      'warn',
    );
  } finally {
    S.inflight = false;
    notify();
  }
}

export function onBookingSubmit(ev) {
  ev.preventDefault();
  if (S.inflight) return;
  const p = readBookingForm(),
    req = S.req,
    st = effStatus(req);
  if (!p.token) {
    setBk('Cần nhập mã yêu cầu.', 'bad');
    notify();
    return;
  }
  if (req && (st === 'unknown' || st === 'sending')) {
    setBk(
      'Còn yêu cầu chưa xác định kết quả. Hãy Gửi lại/Kiểm tra hoặc Hủy bản lưu trước khi đặt yêu cầu mới.',
      'warn',
    );
    notify();
    return;
  }
  if (req && req.token === p.token && (req.airline !== p.airline || req.hotel !== p.hotel)) {
    setBk(
      `Mã ${p.token} đã dùng cho Airline ${req.airline} • Hotel ${req.hotel}. Không dùng lại mã yêu cầu với nội dung khác — bấm “Mã mới”.`,
      'bad',
    );
    notify();
    return;
  }
  sendBooking(p);
}

export function onRetry() {
  if (S.inflight || !S.req) return;
  const { token, airline, hotel } = S.req;
  sendBooking({ token, airline, hotel }); // Dùng lại đúng mã và nội dung đã lưu.
}

export async function onCheck() {
  const req = S.req;
  if (S.inflight || !req) return;
  setBk('Đang đọc Coordinator…', '');
  notify();
  try {
    const r = await api('GET', '/api/overview', null, 8000);
    const co = r.ok && r.data && r.data.nodes ? r.data.nodes.coordinator : null;
    if (!co || co.stale || !co.snapshot) {
      setBk('Chưa đọc được Coordinator nên chưa kết luận gì. Có thể gửi lại cùng yêu cầu.', 'warn');
    } else {
      const t = co.snapshot.transactions.find((x) => x.token === req.token);
      if (!t)
        setBk(
          'Coordinator đọc được nhưng chưa có giao dịch với mã này (begin chưa đến nơi). Gửi lại cùng yêu cầu là an toàn nhờ idempotency.',
          'warn',
        );
      else if (decided(t)) {
        saveReq({
          ...req,
          status: 'done',
          tx: t.tx,
          state: t.state,
          ack: t.ack,
          complete: t.complete,
        });
        S.draftToken = newToken();
        S.formMode = null;
        setBk(
          `Coordinator ghi quyết định cuối: ${t.state}.`,
          t.state === 'COMMITTED' ? 'ok' : 'bad',
        );
      } else {
        saveReq({ ...req, tx: t.tx });
        setBk(
          `Coordinator đang ghi ${t.state} — chưa phải quyết định cuối. Không coi là ABORT.`,
          'warn',
        );
      }
    }
  } catch (e) {
    setBk('Không kết nối được dashboard — chưa kết luận gì.', 'warn');
  }
  notify();
}

export function onDiscard() {
  if (S.inflight || !S.req) return;
  if (
    !window.confirm(
      'Chỉ xóa bản lưu trên trình duyệt này. Giao dịch đã gửi (nếu có) vẫn tồn tại ở backend. Tiếp tục?',
    )
  )
    return;
  saveReq(null);
  S.draftToken = newToken();
  S.formMode = null;
  setBk('Đã xóa bản lưu yêu cầu trên trình duyệt.', '');
  notify();
}
