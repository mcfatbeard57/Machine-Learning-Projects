// Tiny fetch wrapper. If the server has HABITAT_TOKEN set, the token is asked for once and kept in
// localStorage on this device only.

const TOKEN_KEY = 'habitat.token';

function readToken() {
  try { return localStorage.getItem(TOKEN_KEY) || ''; } catch { return ''; }
}

export function saveToken(token) {
  try { localStorage.setItem(TOKEN_KEY, token); } catch { /* private mode: token lives for this tab only */ }
  memoryToken = token;
}

let memoryToken = readToken();

export function token() {
  return memoryToken;
}

async function request(method, path, body, isForm = false) {
  const headers = {};
  if (memoryToken) headers['X-Habitat-Token'] = memoryToken;
  let payload;
  if (body !== undefined) {
    if (isForm) payload = body;
    else {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }
  }
  const res = await fetch(path, { method, headers, body: payload });
  if (res.status === 401) {
    const t = window.prompt('This Habitat is protected. Enter your HABITAT_TOKEN:');
    if (t) {
      saveToken(t.trim());
      return request(method, path, body, isForm);
    }
    throw new Error('token required');
  }
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const detail = (data && data.detail) || res.statusText;
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
  return data;
}

export const api = {
  state: () => request('GET', '/api/state'),
  activity: (activity, minutes = 60) => request('POST', '/api/activity', { activity, minutes, source: 'ui' }),
  sync: () => request('POST', '/api/sync'),
  saveGoal: (goal) => request('POST', '/api/goals', goal),
  deleteGoal: (id) => request('DELETE', `/api/goals/${encodeURIComponent(id)}`),
  importKindle: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return request('POST', '/api/import/kindle', fd, true);
  },
  logDuolingo: (streak) => request('POST', '/api/ingest/duolingo', { streak }),
  logReading: (entry) => request('POST', '/api/ingest/reading', entry),
  clearDemo: () => request('POST', '/api/demo/clear'),
  restoreDemo: () => request('POST', '/api/demo/restore'),
  disconnectGoogle: () => request('POST', '/api/google/disconnect'),
};
