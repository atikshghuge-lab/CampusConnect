function getApiUrl() {
  const configured = import.meta.env.VITE_API_URL?.trim();
  const rawUrl = configured || (import.meta.env.DEV ? 'http://127.0.0.1:5000' : '');
  if (!rawUrl) {
    throw new Error('VITE_API_URL is not configured. Set it to your deployed Flask API URL.');
  }
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    throw new Error('VITE_API_URL must be a valid absolute URL.');
  }
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error('VITE_API_URL must use HTTP or HTTPS.');
  }
  if (import.meta.env.PROD && parsed.protocol !== 'https:') {
    throw new Error('VITE_API_URL must use HTTPS in production.');
  }
  return parsed.toString().replace(/\/$/, '');
}

async function request(path, options = {}) {
  const apiUrl = getApiUrl();
  let response;
  try {
    response = await fetch(`${apiUrl}${path}`, {
      ...options,
      headers: {
        Accept: 'application/json',
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...options.headers,
      },
    });
  } catch {
    throw new Error(`Could not reach the API at ${apiUrl}. Check that the Flask service is running and allows this frontend origin.`);
  }
  const body = response.status === 204 ? '' : await response.text();
  let data = null;
  if (body) {
    try {
      data = JSON.parse(body);
    } catch {
      data = { error: body };
    }
  }
  if (!response.ok) throw new Error(data?.error || `Request failed (${response.status})`);
  return data;
}

const json = (body) => ({ body: JSON.stringify(body) });

export const api = {
  users: (role) => request(`/api/users${role ? `?role=${encodeURIComponent(role)}` : ''}`),
  createUser: (email, role) => request('/api/users', { method: 'POST', ...json({ email, role }) }),
  events: () => request('/api/events'),
  eventRegistrations: (id) => request(`/api/events/${id}/registrations`),
  myRegistrations: (userId) => request(`/api/me/registrations?user_id=${encodeURIComponent(userId)}`),
  register: (userId, eventId) => request('/api/registrations', { method: 'POST', ...json({ user_id: userId, event_id: eventId }) }),
  deregister: (userId, eventId) => request('/api/registrations', { method: 'DELETE', ...json({ user_id: userId, event_id: eventId }) }),
  createEvent: (event) => request('/api/events', { method: 'POST', ...json(event) }),
  updateEvent: (id, event) => request(`/api/events/${id}`, { method: 'PATCH', ...json(event) }),
  deleteEvent: (id) => request(`/api/events/${id}`, { method: 'DELETE' }),
};
