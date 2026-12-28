import { S, selectData } from './state.js';

/* ---------- gọi API cùng nguồn ---------- */
class NetErr extends Error {
  constructor(m, aborted) {
    super(m);
    this.network = true;
    this.aborted = !!aborted;
  }
}
//lấy mã token phiên từ máy chủ. Nếu không có, ném lỗi mạng. Nếu có, lưu vào S.session và trả về.
export async function ensureSession() {
  if (S.session) return S.session;
  const res = await fetch('/api/session', { cache: 'no-store' });
  const data = await res.json();
  if (!data || typeof data.session_token !== 'string')
    throw new NetErr('Không lấy được token phiên');
  selectData(data.data_id);
  S.session = data.session_token;
  return S.session;
}
 //gửi 1 yêu cầu API với phương thức, đường dẫn, nội dung và thời gian chờ. Nếu là POST, thêm token phiên vào header. Nếu bị từ chối vì phiên không hợp lệ, ném lỗi mạng. Trả về {status, ok, data}.
export async function api(method, path, body, timeout = 10000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  try {
    const headers = {};
    let payload;
    if (method === 'POST') {
      headers['Content-Type'] = 'application/json';
      headers['X-Session-Token'] = await ensureSession();
      payload = JSON.stringify(body || {});
    }
    const res = await fetch(path, {
      method,
      headers,
      body: payload,
      signal: ctrl.signal,
      cache: 'no-store',
    });
    let data = null;
    try {
      data = await res.json();
    } catch (e) {
      /* thân không phải JSON */
    }
    return { status: res.status, ok: res.ok, data };
  } catch (e) {
    throw new NetErr(e && e.message ? e.message : 'Lỗi mạng', e && e.name === 'AbortError');
  } finally {
    clearTimeout(timer);
  }
}
// gửi 1 yêu cầu POST với đường dẫn, nội dung và thời gian chờ. Nếu bị từ chối vì phiên không hợp lệ, lấy token phiên mới và gửi lại cùng nội dung. Trả về {status, ok, data}.
export async function post(path, body, timeout) {
  let r = await api('POST', path, body, timeout);
  // 403 invalid_session bị từ chối TRƯỚC khi chạy thao tác: lấy token phiên mới rồi gửi lại cùng nội dung.
  if (r.status === 403 && r.data && r.data.error && r.data.error.code === 'invalid_session') {
    S.session = null;
    r = await api('POST', path, body, timeout);
  }
  return r;
}
// đổi lỗi mạng thành chuỗi mô tả. Nếu có lỗi từ máy chủ, trả về "code: message". Nếu không có phản hồi, trả về "HTTP ?". Nếu có phản hồi nhưng không có lỗi, trả về "HTTP status".
export const errText = (r) =>
  r && r.data && r.data.error
    ? `${r.data.error.code}: ${r.data.error.message}`
    : `HTTP ${r ? r.status : '?'}`;
