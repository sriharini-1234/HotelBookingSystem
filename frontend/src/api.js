export const API_BASE = (import.meta.env.VITE_API_URL || `http://${window.location.hostname}:8001/api`).replace(/\/$/, '');
export function websocketUrl() {
  const url = new URL(`${API_BASE}/ws`, window.location.origin);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  return url.toString();
}

export async function api(path, options={}) {
  let response;
  try {
    response = await fetch(API_BASE + path, {
      ...options,
      credentials: 'include',
      headers: {'Content-Type': 'application/json', ...options.headers}
    });
  } catch {
    throw new Error('Unable to reach the booking service. Check that the backend is running.');
  }
  const data = await response.json();
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : (Array.isArray(data.detail) ? data.detail.map(x => x.msg).join('; ') : 'Request failed.');
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  return data;
}
