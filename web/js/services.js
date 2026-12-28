import { NODE_LABEL, S, node, fresh, notify } from './state.js';
import { $, h, setText, setClass, setHidden, setDisabled, shortId, clock, tag } from './dom.js';
import { post, errText } from './api.js';

const FAULT_POINTS = {
  coordinator: ['after_votes', 'after_decision', 'after_ack_airline'],
  airline: ['before_prepare', 'after_prepare', 'before_commit', 'after_commit'],
  hotel: ['before_prepare', 'after_prepare', 'before_commit', 'after_commit'],
};
const FAULT_HINT = {
  after_votes:
    'Coordinator đã nhận đủ phiếu nhưng chưa ghi quyết định. Hai RM giữ PREPARED và khóa; khởi động lại Coordinator với cùng DB sẽ ghi ABORTED rồi phát lại.',
  after_decision:
    'Coordinator đã ghi quyết định bền vững trước pha 2. Khởi động lại với cùng DB: giữ quyết định, phát lại đến khi đủ ACK, tồn chỉ giảm một lần.',
  after_ack_airline:
    'Coordinator lỗi ngay sau khi ghi ACK của Airline. Khởi động lại sẽ phát lại phần còn thiếu cho Hotel.',
  before_prepare:
    'RM nhận prepare nhưng chưa xử lý. crash: Coordinator coi là không đồng ý → ABORT. delay quá 2 giây: RPC timeout, thông điệp muộn bị tombstone chặn.',
  after_prepare:
    'Nếu đã ghi PREPARED, RM giữ khóa khi khởi động lại và hỏi Coordinator qua status. Chỉ nhả khóa khi biết quyết định cuối.',
  before_commit:
    'RM nhận commit nhưng chưa áp dụng. Coordinator thử lại cho tới khi RM trả COMMITTED.',
  after_commit: 'RM đã commit nhưng mất phản hồi (mất ACK). Phát lại không được trừ tồn lần hai.',
};
const LIFE = {
  starting: ['Đang khởi động', 'warn'],
  running: ['Đang chạy', 'ok'],
  stopping: ['Đang dừng', 'warn'],
  stopped: ['Đã dừng', 'muted'],
  failed: ['Bị lỗi / đã thoát', 'bad'],
};
// lấy trạng thái tiến trình của node. Nếu không có, trả về {state: 'unmanaged', managed: false}.
function lifeOf(name) {
  const n = node(name);
  return (n && n.lifecycle) || { state: 'unmanaged', managed: false };
}
//
export function renderServices() {
  for (const card of document.querySelectorAll('.service')) {
    const name = card.dataset.name,
      n = node(name),
      lc = lifeOf(name);
    setText($('.port', card), n && n.url ? n.url : 'Đang chờ địa chỉ…');
    const healthOk = !!(n && n.health && n.health.ok === true && !n.stale && !S.dashDown);
    const healthBad = !!(n && (n.stale || n.error));
    let lifeText, lifeCls;
    if (!n) {
      lifeText = 'Chưa có dữ liệu';
      lifeCls = 'muted';
    } else if (!lc.managed && lc.state === 'failed') {
      lifeText = 'Bộ quản lý tiến trình bị lỗi';
      lifeCls = 'bad';
    } else if (!lc.managed) {
      lifeText = healthOk ? 'Phản hồi (không do dashboard quản lý)' : 'Không phản hồi';
      lifeCls = healthOk ? 'ok' : 'bad';
    } else {
      [lifeText, lifeCls] = LIFE[lc.state] || [String(lc.state), 'muted'];
    }
    setText($('[data-role=life]', card), lifeText);
    setClass($('[data-role=life]', card), 'badge ' + lifeCls);
    let health = '';
    if (n) {
      if (healthOk) health = 'Health: tốt';
      else if (healthBad)
        health =
          `Health: lỗi${n.error ? ' — ' + n.error.code : ''}` +
          (lc.managed && lc.state === 'running' ? ' (tiến trình còn sống nhưng health lỗi)' : '');
      if (S.dashDown) health = 'Health: không rõ (mất kết nối dashboard)';
    }
    setText($('[data-role=health]', card), health);
    const meta = [];
    if (lc.managed) {
      meta.push(lc.pid ? `PID ${lc.pid}` : 'không có tiến trình');
      if (lc.port) meta.push(`cổng ${lc.port}`);
    }
    if (n && n.last_success_at) meta.push(`đọc thành công lúc ${clock(n.last_success_at)}`);
    if (lc.managed && lc.log) meta.push(`log: ${lc.log}`);
    setText($('[data-role=meta]', card), meta.join(' • '));
    const err = lc.error || (healthBad && n.error ? n.error.message : '');
    const errEl = $('[data-role=error]', card);
    setHidden(errEl, !err);
    setText(errEl, err ? String(err) : '');
    const busy = S.busy[name] || lc.state === 'starting' || lc.state === 'stopping';
    const can =
      !lc.managed || busy
        ? { start: false, stop: false, restart: false }
        : lc.state === 'running'
          ? { start: false, stop: true, restart: true }
          : { start: true, stop: false, restart: true };
    for (const btn of card.querySelectorAll('button[data-action]'))
      setDisabled(btn, !can[btn.dataset.action]);
    const msg = S.busy[name]
      ? { text: 'Đang xử lý… (chờ tối đa 10–15 giây)', cls: '' }
      : S.svcMsg[name] || {
          text: !lc.managed && n ? 'Chưa nối bộ quản lý tiến trình.' : '',
          cls: '',
        };
    setText($('[data-role=msg]', card), msg.text);
    setClass($('[data-role=msg]', card), 'note ' + (msg.cls || ''));
  }
}
//vẽ tồn đang giữ PREPARED và khóa, tồn chưa giữ, tồn có khóa. Nếu dữ liệu không thay đổi, bỏ qua.
export function renderInventory() {
  for (const card of document.querySelectorAll('.inventory')) {
    const name = card.dataset.name,
      n = node(name),
      f = fresh(n);
    setText($('[data-role=fresh]', card), f.text);
    setClass($('[data-role=fresh]', card), 'fresh ' + f.cls);
    const body = $('[data-role=body]', card);
    let sig, build;
    if (!n || !n.snapshot) {
      sig = n ? 'unknown' : 'none';
      build = () => [
        h('p', {
          class: 'note',
          text: n
            ? 'Không xác định — chưa có snapshot, không hiển thị tồn bằng 0.'
            : 'Chưa có dữ liệu.',
        }),
      ];
    } else {
      const inv = n.snapshot.inventory
        .slice()
        .sort((a, b) =>
          a.resource === 'DEFAULT'
            ? -1
            : b.resource === 'DEFAULT'
              ? 1
              : a.resource.localeCompare(b.resource),
        );
      const rows = inv.map((it) => {
        const held = n.snapshot.reservations.filter(
          (r) => r.state === 'PREPARED' && r.resource === it.resource,
        ).length;
        const lock = n.snapshot.locks.find((l) => l.resource === it.resource);
        return {
          resource: it.resource,
          available: it.available,
          held,
          free: Math.max(it.available - held, 0),
          lock: lock ? lock.tx : null,
        };
      });
      sig = JSON.stringify(rows);
      build = () =>
        rows.map((r) =>
          h(
            'div',
            { class: 'inv-row' },
            h(
              'div',
              {},
              h('p', { class: 'res-name', text: r.resource }),
              h('div', { class: 'bignum', text: String(r.available) }),
              h('div', { class: 'meta', text: 'tồn (chưa trừ commit)' }),
            ),
            h(
              'div',
              { class: 'inv-stats' },
              h('p', {}, 'Đang giữ (PREPARED): ', h('strong', { text: String(r.held) })),
              h('p', {}, 'Chưa giữ: ', h('strong', { text: String(r.free) })),
              r.lock
                ? h(
                    'p',
                    {},
                    tag('Tạm khóa — chờ quyết định', 'warn'),
                    ' ',
                    h('span', { class: 'mono', text: shortId(r.lock) }),
                  )
                : h('p', { class: 'meta', text: 'Không có khóa' }),
            ),
          ),
        );
    }
    if (body.dataset.sig !== sig) {
      body.dataset.sig = sig;
      body.replaceChildren(...build());
    }
  }
}

/* ----- gây lỗi ----- */
export function fillFaultPoints() {
  const svc = $('#ft-service').value,
    sel = $('#ft-point'),
    old = sel.value;
  sel.replaceChildren(...FAULT_POINTS[svc].map((p) => h('option', { value: p, text: p })));
  if (FAULT_POINTS[svc].includes(old)) sel.value = old;
  updateFaultHint();
}
export function updateFaultHint() {
  setText($('#ft-hint'), FAULT_HINT[$('#ft-point').value] || '');
  setDisabled($('#ft-seconds'), $('#ft-mode').value !== 'delay');
}
//nút kích hoạt 1 lần
export async function onFault(ev) {
  ev.preventDefault();
  const service = $('#ft-service').value,
    point = $('#ft-point').value,
    mode = $('#ft-mode').value;
  const body = { service, point, mode };
  if (mode === 'delay') {
    const s = Number($('#ft-seconds').value);
    if (!Number.isFinite(s) || s < 0 || s > 30) {
      S.ftMsg = { text: 'Số giây phải trong khoảng 0–30.', cls: 'bad' };
      notify();
      return;
    }
    body.seconds = s;
  }
  if (
    S.armed.length &&
    !window.confirm(
      'Đã có lệnh lỗi đang chờ. Một kịch bản chính chỉ nên arm một lỗi. Vẫn arm thêm?',
    )
  )
    return;
  S.ftBusy = true;
  notify();
  try {
    const r = await post('/api/faults', body, 8000);
    if (r.ok) {
      S.armed.push({
        service,
        point,
        mode,
        seconds: body.seconds,
        at: new Date(),
        pid: lifeOf(service).pid || null,
      });
      S.ftMsg = {
        text: `Đã arm ${NODE_LABEL[service]} • ${point} • ${mode}. Lỗi chỉ xảy ra một lần ở lần gọi tiếp theo.`,
        cls: 'ok',
      };
    } else
      S.ftMsg = {
        text:
          'Không arm được: ' +
          errText(r) +
          (r.status === 502 || r.status === 504 ? ' (node chưa sẵn sàng hoặc không phản hồi)' : ''),
        cls: 'bad',
      };
  } catch (e) {
    S.ftMsg = {
      text: 'Không kết nối được dashboard — chưa biết lệnh arm đã tới node hay chưa.',
      cls: 'warn',
    };
  }
  S.ftBusy = false;
  notify();
}
// danh sách các lỗi đang chờ.
//  Nếu node khởi động lại, lỗi bị xóa khỏi danh sách. 
// Nếu dữ liệu không thay đổi, bỏ qua.
export function renderFaults() {
  setDisabled($('#ft-submit'), S.ftBusy);
  S.armed = S.armed.filter((a) => {
    const lc = lifeOf(a.service),
      n = node(a.service);
    if (lc.managed) return lc.state === 'running' && (lc.pid || null) === a.pid;
    return !(n && n.error);
  });
  const st = $('#ft-status');
  setText(st, S.ftMsg ? S.ftMsg.text : '');
  setClass(st, 'status ' + (S.ftMsg ? S.ftMsg.cls : ''));
  const list = $('#ft-armed');
  const sig = JSON.stringify(S.armed.map((a) => [a.service, a.point, a.mode, a.seconds, +a.at]));
  if (list.dataset.sig !== sig) {
    list.dataset.sig = sig;
    list.replaceChildren(
      ...S.armed.map((a) =>
        h(
          'li',
          {},
          tag('Đã arm', 'warn'),
          ` ${clock(a.at)} — ${NODE_LABEL[a.service]} • ${a.point} • ${a.mode}${a.mode === 'delay' ? ' ' + a.seconds + 's' : ''}. Dashboard không có API xem hook còn chờ hay đã chạy; hook bị xóa khi node khởi động lại.`,
        ),
      ),
    );
  }
}

/* ---------- sự kiện ---------- */
export async function onServiceClick(ev) {
  const btn = ev.target.closest('button[data-action]');
  if (!btn || btn.disabled) return;
  const name = btn.closest('.service').dataset.name,
    action = btn.dataset.action;
  if (S.busy[name]) return;
  S.busy[name] = true;
  S.svcMsg[name] = null;
  notify();
  try {
    const r = await post(`/api/services/${name}/${action}`, {}, 30000);
    if (r.ok) {
      S.svcMsg[name] = {
        text:
          { start: 'Đã chạy', stop: 'Đã dừng', restart: 'Đã khởi động lại' }[action] +
          ' (cùng DB cũ).',
        cls: 'ok',
      };
      S.armed = S.armed.filter((a) => a.service !== name);
    } else {
      const code = r.data && r.data.error ? r.data.error.code : '';
      S.svcMsg[name] = {
        text:
          (code === 'port_busy'
            ? 'Cổng đang bị tiến trình khác chiếm; dashboard không can thiệp tiến trình ngoài. '
            : '') + errText(r),
        cls: 'bad',
      };
    }
  } catch (e) {
    S.svcMsg[name] = {
      text: 'Mất phản hồi từ dashboard — kiểm tra trạng thái ở thẻ dịch vụ.',
      cls: 'warn',
    };
  }
  S.busy[name] = false;
  notify();
}
