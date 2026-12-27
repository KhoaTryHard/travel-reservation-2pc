import { S, selectData } from './state.js';

/* ---------- gọi API cùng nguồn ---------- */
class NetErr extends Error {
  constructor(m, aborted) {
    super(m);
    this.network = true;
    this.aborted = !!aborted;
  }
}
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
export async function post(path, body, timeout) {
  let r = await api('POST', path, body, timeout);
  // 403 invalid_session bị từ chối TRƯỚC khi chạy thao tác: lấy token phiên mới rồi gửi lại cùng nội dung.
  if (r.status === 403 && r.data && r.data.error && r.data.error.code === 'invalid_session') {
    S.session = null;
    r = await api('POST', path, body, timeout);
  }
  return r;
}
export const errText = (r) =>
  r && r.data && r.data.error
    ? `${r.data.error.code}: ${r.data.error.message}`
    : `HTTP ${r ? r.status : '?'}`;
