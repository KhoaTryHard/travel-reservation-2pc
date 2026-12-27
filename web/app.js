import { NAMES, REQ_KEY, LOAD_KEY, S, selectData, storeGet, node, onChange } from './js/state.js';
import { $, h, setText, setClass, setHidden, sleep, clock } from './js/dom.js';
import { api, ensureSession, errText } from './js/api.js';
import {
  renderServices,
  renderInventory,
  fillFaultPoints,
  updateFaultHint,
  onFault,
  renderFaults,
  onServiceClick,
} from './js/services.js';
import { refreshDetail, selectTx, renderTx, renderDetail } from './js/transactions.js';
import {
  newToken,
  setBk,
  renderBooking,
  onBookingSubmit,
  onRetry,
  onCheck,
  onDiscard,
} from './js/booking.js';
import { onLoad, watchLoad, renderLoad } from './js/load.js';

/* Dashboard 2PC — HTML/CSS/JavaScript thuần, chỉ gọi API cùng nguồn.
 * Nguyên tắc: không bịa số liệu; lỗi mạng ≠ ABORT; dữ liệu cũ có nhãn; không tự đổi token. */
/* ---------- vòng polling: request sau bắt đầu khi request trước đã xong ---------- */
async function pollOnce() {
  try {
    const r = await api('GET', '/api/overview', null, 8000);
    if (r.ok && r.data && r.data.nodes) {
      selectData(r.data.data_id);
      S.overview = r.data;
      S.overviewAt = new Date();
      S.dashDown = false;
      S.dashError = '';
    } else {
      S.dashDown = true;
      S.dashError = errText(r);
    }
  } catch (e) {
    S.dashDown = true;
    S.dashError = 'không kết nối được dashboard';
  }
  try {
    await refreshDetail();
  } catch (e) {
    /* giữ vòng polling */
  }
  try {
    render();
  } catch (e) {
    console.error(e);
  }
}
async function pollLoop() {
  for (;;) {
    await pollOnce();
    await sleep(1000);
  }
}
/* ---------- vẽ giao diện ---------- */
function render() {
  renderHeader();
  renderServices();
  renderInventory();
  renderBooking();
  renderFaults();
  renderLoad();
  renderTx();
  renderDetail();
}
function renderHeader() {
  setText(
    $('#last-update'),
    'Cập nhật lần cuối: ' + (S.overviewAt ? clock(S.overviewAt) : 'chưa có'),
  );
  const ps = $('#poll-state');
  setText(
    ps,
    S.dashDown ? 'Mất kết nối dashboard' : S.overview ? 'Đang cập nhật mỗi giây' : 'Đang kết nối…',
  );
  setClass(ps, 'badge ' + (S.dashDown ? 'bad' : S.overview ? 'ok' : 'muted'));
  const lines = [];
  let bad = false;
  if (S.dashDown) {
    bad = true;
    lines.push(
      `Không đọc được dashboard (${S.dashError}). Số liệu bên dưới là dữ liệu cũ, lần đọc thành công cuối lúc ${clock(S.overviewAt)}. Mất kết nối không có nghĩa là giao dịch đã ABORT.`,
    );
  }
  if (
    S.overview &&
    NAMES.some((n) => node(n) && node(n).lifecycle && node(n).lifecycle.state === 'unmanaged')
  )
    lines.push(
      'Chưa nối bộ quản lý tiến trình: các nút Chạy/Dừng/Khởi động lại bị khóa. Dùng python run_dashboard.py hoặc chạy ba dịch vụ thủ công.',
    );
  if (!S.storageOk)
    lines.push(
      'Không ghi được localStorage: nếu tải lại trang, yêu cầu chưa xác định sẽ không còn trên trình duyệt. Hãy tự ghi lại mã yêu cầu.',
    );
  const b = $('#banner');
  setHidden(b, lines.length === 0);
  setClass(b, 'banner' + (bad ? '' : ' warn'));
  const text = lines.join('\n');
  if (b.dataset.text !== text) {
    b.dataset.text = text;
    b.replaceChildren(...lines.map((l) => h('p', { text: l })));
  }
}
async function init() {
  try {
    await ensureSession();
  } catch {
    setText($('#poll-state'), 'Đang kết nối lại…');
    setTimeout(init, 1000);
    return;
  }
  onChange(render);
  S.req = storeGet(REQ_KEY);
  if (S.req && S.req.status === 'sending') S.req = { ...S.req, status: 'unknown' }; // trang bị tải lại khi đang gửi
  document.addEventListener('click', (ev) => {
    if (ev.target.closest('.service')) onServiceClick(ev);
  });
  $('#bk-form').addEventListener('submit', onBookingSubmit);
  $('#bk-retry').addEventListener('click', onRetry);
  $('#bk-check').addEventListener('click', onCheck);
  $('#bk-discard').addEventListener('click', onDiscard);
  $('#bk-newtoken').addEventListener('click', () => {
    S.draftToken = newToken();
    $('#bk-token').value = S.draftToken;
    setBk('', '');
    render();
  });
  $('#bk-token').addEventListener('input', (e) => {
    S.draftToken = e.target.value;
  });
  $('#ft-service').addEventListener('change', fillFaultPoints);
  $('#ft-point').addEventListener('change', updateFaultHint);
  $('#ft-mode').addEventListener('change', updateFaultHint);
  $('#ft-form').addEventListener('submit', onFault);
  $('#ld-form').addEventListener('submit', onLoad);
  $('#tx-filters').addEventListener('click', (ev) => {
    const b = ev.target.closest('button[data-filter]');
    if (b) {
      S.filter = b.dataset.filter;
      render();
    }
  });
  $('#tx-body').addEventListener('click', (ev) => {
    const tr = ev.target.closest('tr[data-key]');
    if (tr) selectTx(tr.dataset.key);
  });
  window.addEventListener('storage', (ev) => {
    if (ev.key === REQ_KEY) {
      S.req = storeGet(REQ_KEY);
      S.formMode = null;
      render();
    }
  });
  fillFaultPoints();
  const saved = storeGet(LOAD_KEY);
  if (saved && saved.run_id) {
    S.loadRun = { ...saved, state: 'running', processed: 0, results: [] };
    watchLoad();
  }
  render();
  pollLoop();
}
init();
