import { clock } from './dom.js';

export const NAMES = ['coordinator', 'airline', 'hotel'];
export const NODE_LABEL = { coordinator: 'Coordinator', airline: 'Airline', hotel: 'Hotel' };
export let REQ_KEY, LOAD_KEY;
let dataId = null;

// Tách bản lưu theo DB. Một tab đang mở không được retry vào lượt mới cùng cổng.
export function selectData(id) {
  if (dataId !== null && id !== dataId) {
    window.location.reload();
    throw new Error('Đã đổi thư mục dữ liệu. Đang tải lại dashboard.');
  }
  dataId = id;
  REQ_KEY = `htpt2pc.request.v1.${id}`;
  LOAD_KEY = `htpt2pc.loadrun.v1.${id}`;
}

export const S = {
  session: null,
  overview: null,
  overviewAt: null,
  dashDown: false,
  dashError: '',
  selectedTx: null,
  detail: null,
  filter: 'all',
  busy: { coordinator: false, airline: false, hotel: false },
  svcMsg: {},
  req: null,
  inflight: false,
  formMode: null,
  draftToken: '',
  bkMsg: null,
  armed: [],
  ftMsg: null,
  ftBusy: false,
  loadRun: null,
  loadLoop: 0,
  loadMsg: null,
  loadStarting: false,
  storageOk: true,
};

/* ---------- lưu trữ cục bộ (có thể thất bại) ---------- */
export function storeGet(k) {
  try {
    const v = localStorage.getItem(k);
    return v ? JSON.parse(v) : null;
  } catch (e) {
    S.storageOk = false;
    return null;
  }
}
export function storeSet(k, v) {
  try {
    localStorage.setItem(k, JSON.stringify(v));
    return true;
  } catch (e) {
    S.storageOk = false;
    return false;
  }
}
export function storeDel(k) {
  try {
    localStorage.removeItem(k);
  } catch (e) {
    S.storageOk = false;
  }
}

/* ---------- mô hình dữ liệu ---------- */
// lấy thông tin node theo tên. Nếu không có, trả về null.
export const node = (name) => (S.overview && S.overview.nodes ? S.overview.nodes[name] : null);
// tạo dòng chữ cho biết dữ liệu node cũ hay mới, có lỗi hay không. Trả về {text, cls}.
export function fresh(n) {
  if (!n) return { text: 'Chưa có dữ liệu', cls: 'muted' };
  if (!n.snapshot)
    return {
      text: `Không xác định${n.error ? ' (' + n.error.code + ')' : ''} — chưa từng đọc được`,
      cls: 'bad',
    };
  if (S.dashDown)
    return {
      text: `Dữ liệu cũ — mất kết nối dashboard, đọc thành công lúc ${clock(n.last_success_at)}`,
      cls: 'warn',
    };
  if (n.stale)
    return {
      text: `Dữ liệu cũ — không đọc được node (${n.error ? n.error.code : '?'}), lần đọc thành công cuối lúc ${clock(n.last_success_at)}`,
      cls: 'warn',
    };
  return { text: `Dữ liệu mới, đọc lúc ${clock(n.last_success_at)}`, cls: 'ok' };
}
// trả về true nếu node có dữ liệu mới, không lỗi và dashboard đang kết nối.
export const nodeFresh = (n) => !!(n && n.snapshot && !n.stale && !S.dashDown);
// danh sách các giao dịch theo thứ tự từ mới đến cũ, có thêm thuộc tính order = seq của sự kiện đầu tiên. Nếu không có dữ liệu, trả về null.
export function coordTxs() {
  const c = node('coordinator');
  if (!c || !c.snapshot) return null;
  const first = new Map();
  for (const ev of c.snapshot.events)
    if (!first.has(ev.tx) || ev.seq < first.get(ev.tx)) first.set(ev.tx, ev.seq);
  return c.snapshot.transactions
    .map((t, i) => ({ ...t, order: first.has(t.tx) ? first.get(t.tx) : i }))
    .sort((a, b) => b.order - a.order);
}
//đã commit hoặc aborted. Trả về true nếu đã kết thúc, false nếu đang chờ.
export const decided = (t) => t.state === 'COMMITTED' || t.state === 'ABORTED';

// Thông báo khi dữ liệu đổi để app.js cập nhật các phần của giao diện.
const changes = new EventTarget();
// đăng kí hàm chạy khi dữ liệu đổi. Hàm nhận 1 event, không có thuộc tính gì.
export function onChange(listener) {
  changes.addEventListener('change', listener);
}
//báo dữ liệu đã đổi r vẽ lại giao diện 
export function notify() {
  changes.dispatchEvent(new Event('change'));
}
