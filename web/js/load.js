import {
  LOAD_KEY,
  S,
  storeSet,
  storeDel,
  node,
  nodeFresh,
  coordTxs,
  decided,
  notify,
} from './state.js';
import {
  $,
  h,
  setText,
  setClass,
  setHidden,
  setDisabled,
  sleep,
  shortId,
  stateCls,
  tag,
  syncList,
} from './dom.js';
import { api, post, errText } from './api.js';

/* ----- tải đồng thời ----- */
const loadKind = (r) => (r.result ? r.result.state : r.outcome_unknown ? 'UNKNOWN' : 'ERROR');
function inventoryNow(name) {
  const n = node(name);
  if (!nodeFresh(n)) return null;
  const it = n.snapshot.inventory.find((x) => x.resource === 'DEFAULT');
  return it ? it.available : null;
}
/* Số giao dịch đã commit đủ ACK lúc bắt đầu tải; null nếu chưa đọc mới được hoặc còn commit chờ ACK. */
function committedBaseline() {
  if (!nodeFresh(node('coordinator'))) return null;
  const commits = coordTxs().filter((t) => t.state === 'COMMITTED');
  return commits.every((t) => t.complete) ? commits.length : null;
}
// nút chạy tải. Nếu đang chạy hoặc đang bắt đầu, bỏ qua. 
// Nếu số lượng yêu cầu hoặc số worker không hợp lệ, thông báo lỗi. 
// Nếu gửi được yêu cầu bắt đầu tải, lưu thông tin đợt tải vào S.loadRun và localStorage rồi đọc tiến độ mỗi giây. 
// Nếu bị từ chối vì đang có đợt tải khác, thông báo cảnh báo. Nếu không gửi được, thông báo lỗi.
export async function onLoad(ev) {
  ev.preventDefault();
  if (S.loadStarting || (S.loadRun && S.loadRun.state === 'running')) return;
  const count = Number($('#ld-count').value),
    workers = Number($('#ld-workers').value);
  if (
    !Number.isInteger(count) ||
    count < 1 ||
    count > 50 ||
    !Number.isInteger(workers) ||
    workers < 1 ||
    workers > 8
  ) {
    S.loadMsg = { text: 'Số booking phải là số nguyên 1–50 và số worker 1–8.', cls: 'bad' };
    notify();
    return;
  }
  S.loadStarting = true;
  const before = {
    airline: inventoryNow('airline'),
    hotel: inventoryNow('hotel'),
    done: committedBaseline(),
  };
  S.loadMsg = { text: 'Đang tạo đợt tải…', cls: '' };
  notify();
  try {
    const r = await post('/api/load', { count, workers }, 8000);
    if (r.status === 202 && r.data && r.data.run_id) {
      S.loadRun = {
        run_id: r.data.run_id,
        count,
        workers,
        before,
        state: 'running',
        processed: 0,
        results: [],
      };
      storeSet(LOAD_KEY, { run_id: r.data.run_id, count, workers, before });
      S.loadMsg = null;
      watchLoad();
    } else if (r.status === 409)
      S.loadMsg = {
        text: 'Đang có một đợt tải khác chạy (chỉ cho phép một đợt tại một thời điểm).',
        cls: 'warn',
      };
    else S.loadMsg = { text: 'Không chạy được tải: ' + errText(r), cls: 'bad' };
  } catch (e) {
    S.loadMsg = {
      text: 'Không kết nối được dashboard — chưa biết đợt tải đã bắt đầu hay chưa.',
      cls: 'warn',
    };
  }
  S.loadStarting = false;
  notify();
}
//đọc tiến độ mỗi giây
export async function watchLoad() {
  const id = ++S.loadLoop;
  while (S.loadRun && id === S.loadLoop) {
    try {
      const r = await api('GET', '/api/load/' + encodeURIComponent(S.loadRun.run_id), null, 8000);
      if (id !== S.loadLoop) return;
      if (r.status === 404) {
        S.loadMsg = {
          text: 'Đợt tải không còn trong bộ nhớ dashboard (có thể dashboard đã khởi động lại).',
          cls: 'warn',
        };
        S.loadRun = null;
        storeDel(LOAD_KEY);
        notify();
        return;
      }
      if (r.ok && r.data) {
        S.loadRun = {
          ...S.loadRun,
          state: r.data.state,
          processed: r.data.processed,
          results: r.data.results,
          count: r.data.count,
          workers: r.data.workers,
        };
        S.loadMsg = null;
      }
    } catch (e) {
      S.loadMsg = { text: 'Mất kết nối khi đọc tiến độ — vẫn thử lại mỗi giây.', cls: 'warn' };
    }
    notify();
    if (S.loadRun && S.loadRun.state === 'complete') return;
    await sleep(1000);
  }
}
function reconcile(run) {
  if (!run.before || run.before.airline == null || run.before.hotel == null)
    return {
      text: 'Không đối chiếu tồn: lúc bắt đầu chưa đọc mới được tồn của cả hai RM.',
      cls: 'muted',
    };
  if (run.before.done == null)
    return {
      text: 'Không đối chiếu tồn: lúc bắt đầu còn giao dịch chờ ACK hoặc chưa đọc được Coordinator.',
      cls: 'muted',
    };
  const co = node('coordinator');
  if (!nodeFresh(co))
    return { text: 'Chưa đối chiếu: chưa đọc mới được Coordinator.', cls: 'warn' };
  const prefix = `load:${run.run_id}:`;
  const txs = co.snapshot.transactions.filter(
    (t) => typeof t.token === 'string' && t.token.startsWith(prefix),
  );
  const open = txs.filter((t) => !decided(t)).length,
    waiting = txs.filter((t) => decided(t) && !t.complete).length;
  const byToken = new Set(txs.filter(decided).map((t) => t.token));
  const unknown = run.results.filter(
    (r) => loadKind(r) === 'UNKNOWN' && !byToken.has(r.token),
  ).length;
  if (open || waiting || unknown)
    return {
      text: `Chưa đối chiếu được: ${open} chưa quyết định, ${waiting} chờ ACK, ${unknown} chưa xác định.`,
      cls: 'warn',
    };
  const committed = txs.filter((t) => t.state === 'COMMITTED').length;
  // Tồn hiện tại phải tính cả commit đặt ngoài đợt tải (đặt tay trong hoặc sau khi tải).
  const commits = co.snapshot.transactions.filter((t) => t.state === 'COMMITTED');
  if (commits.some((t) => !t.complete))
    return { text: 'Chưa đối chiếu được: còn giao dịch ngoài đợt tải đang chờ ACK.', cls: 'warn' };
  const total = commits.length - run.before.done,
    other = total - committed;
  const note = other > 0 ? ` và ${other} commit ngoài đợt tải` : '';
  const a = inventoryNow('airline'),
    hh = inventoryNow('hotel');
  if (a == null || hh == null)
    return { text: 'Chưa đối chiếu: chưa đọc mới được tồn của RM.', cls: 'warn' };
  const ok = a === run.before.airline - total && hh === run.before.hotel - total;
  return ok
    ? {
        text: `Khớp: ${committed} commit${note}, tồn Airline ${run.before.airline}→${a}, Hotel ${run.before.hotel}→${hh}.`,
        cls: 'ok',
      }
    : {
        text: `Chưa khớp: ${committed} commit${note} nhưng tồn Airline ${run.before.airline}→${a}, Hotel ${run.before.hotel}→${hh}. Đợi đọc lại rồi kiểm tra.`,
        cls: 'bad',
      };
}
export function renderLoad() {
  const run = S.loadRun,
    running = !!run && run.state === 'running';
  setDisabled($('#ld-submit'), running || S.loadStarting);
  const st = $('#ld-status');
  setText(
    st,
    S.loadMsg
      ? S.loadMsg.text
      : running
        ? `Đang chạy: ${run.processed}/${run.count} yêu cầu (${run.workers} worker)…`
        : run
          ? `Hoàn tất ${run.processed}/${run.count} yêu cầu.`
          : '',
  );
  setClass(st, 'status ' + (S.loadMsg ? S.loadMsg.cls : ''));
  const prog = $('#ld-progress');
  setHidden(prog, !run);
  if (run) {
    prog.max = run.count;
    prog.value = run.processed;
  }
  const counts = { COMMITTED: 0, ABORTED: 0, UNKNOWN: 0, OTHER: 0 };
  if (run)
    for (const r of run.results) {
      const k = loadKind(r);
      counts[k in counts ? k : 'OTHER']++;
    }
  const summary = $('#ld-summary');
  if (!run) setText(summary, '');
  else {
    const rec = run.state === 'complete' ? reconcile(run) : null;
    setText(
      summary,
      `COMMITTED ${counts.COMMITTED} • ABORTED ${counts.ABORTED} • chưa xác định ${counts.UNKNOWN} • lỗi khác ${counts.OTHER}` +
        (rec ? ' — ' + rec.text : ''),
    );
    if (counts.UNKNOWN)
      summary.title = 'Kết quả chưa xác định phải kiểm tra theo token trước khi chốt tổng.';
  }
  setHidden($('#ld-wrap'), !run || run.results.length === 0);
  if (run)
    syncList(
      $('#ld-body'),
      run.results.map((r, i) => ({ r, i })),
      (x) => x.r.token,
      () =>
        h(
          'tr',
          {},
          h('td'),
          h('td', { class: 'mono' }),
          h('td'),
          h('td', { class: 'mono' }),
          h('td'),
        ),
      (tr, { r, i }) => {
        const k = loadKind(r),
          c = tr.children;
        setText(c[0], String(i + 1));
        setText(c[1], 'load:…:' + r.token.split(':').pop());
        const label = k === 'UNKNOWN' ? 'Chưa xác định' : k === 'ERROR' ? 'Lỗi' : k;
        if (c[2].textContent !== label)
          c[2].replaceChildren(
            tag(label, k === 'UNKNOWN' ? 'warn' : k === 'ERROR' ? 'bad' : stateCls(k)),
          );
        const tx = r.result ? r.result.tx : r.tx || '';
        setText(c[3], tx ? shortId(tx) : '—');
        setText(c[4], r.result ? `${(r.result.ack || []).length}/2` : '—');
      },
    );
}
