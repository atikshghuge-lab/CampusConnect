import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from './api.js';

const normalizeRole = (role) => ['student', 'attendee'].includes((role || '').toLowerCase()) ? 'student' : (role || '').toLowerCase();
const roleLabel = (role) => normalizeRole(role) === 'organizer' ? 'Organizer' : 'Student';
const dateLabel = (value) => value ? new Date(value).toLocaleDateString() : '—';
const isRegistrationOpen = (event) => !['closed', 'cancelled', 'canceled', 'archived'].includes((event.status || 'open').toLowerCase());

function Icon({ children }) {
  return <span className="icon" aria-hidden="true">{children}</span>;
}

function Modal({ title, children, onClose, wide = false }) {
  useEffect(() => {
    const close = (event) => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
      <header className="modal-heading"><div><p className="eyebrow">Campus Connect</p><h2>{title}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close">×</button></header>
      {children}
    </section>
  </div>;
}

function App() {
  const [role, setRole] = useState(() => localStorage.getItem('cc-role') || 'student');
  const [users, setUsers] = useState([]);
  const [userId, setUserId] = useState(() => localStorage.getItem('cc-user-id') || '');
  const [events, setEvents] = useState([]);
  const [counts, setCounts] = useState({});
  const [myRegistrations, setMyRegistrations] = useState([]);
  const [view, setView] = useState('events');
  const [selectedEvent, setSelectedEvent] = useState(null);
  const [participants, setParticipants] = useState([]);
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [modal, setModal] = useState(null);
  const [form, setForm] = useState({ title: '', capacity: '', status: 'open' });

  const activeUsers = useMemo(() => users.filter((user) => normalizeRole(user.role) === role), [users, role]);
  const activeUser = activeUsers.find((user) => user.id === userId) || null;
  const isOrganizer = role === 'organizer';

  const refresh = useCallback(async (quiet = false) => {
    if (quiet) setRefreshing(true);
    else {
      setLoading(true);
      setError('');
    }
    try {
      const [allUsers, allEvents] = await Promise.all([api.users(), api.events()]);
      setUsers(allUsers || []);
      const nextActiveUsers = (allUsers || []).filter((user) => normalizeRole(user.role) === role);
      const nextId = nextActiveUsers.some((user) => user.id === userId)
        ? userId : (nextActiveUsers[0]?.id || '');
      if (nextId !== userId) setUserId(nextId);
      const visibleEvents = role === 'organizer'
        ? (allEvents || []).filter((event) => event.organizer_id === nextId)
        : (allEvents || []);
      setEvents(visibleEvents);
      setCounts(Object.fromEntries(visibleEvents.map((event) => [
        event.id,
        Number.isFinite(Number(event.registration_count)) ? Number(event.registration_count) : 0,
      ])));
      if (role === 'student' && nextId) setMyRegistrations(await api.myRegistrations(nextId));
      else setMyRegistrations([]);
      if (role === 'organizer' && view === 'participants' && selectedEvent) {
        setParticipants(await api.eventRegistrations(selectedEvent.id));
      }
      setError('');
    } catch (problem) {
      if (!quiet) setError(problem.message || 'Could not load Campus Connect.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [role, userId, view, selectedEvent]);

  useEffect(() => {
    localStorage.setItem('cc-role', role);
    setView(role === 'organizer' ? 'dashboard' : 'events');
  }, [role]);

  useEffect(() => {
    localStorage.setItem('cc-user-id', userId);
  }, [userId]);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') refresh(true);
    }, 10000);
    const onVisible = () => document.visibilityState === 'visible' && refresh(true);
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [refresh]);

  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => setNotice(''), 3200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const chooseRole = (nextRole) => {
    setRole(nextRole);
    setUserId('');
  };

  const hasRegistration = (eventId) => myRegistrations.some((row) => row.event_id === eventId);
  const seatCount = (event) => Math.max(0, Number(event.capacity || 0) - Number(counts[event.id] || 0));

  const changeRegistration = async (event) => {
    if (!activeUser) return setError('Choose a student profile to continue.');
    const registered = hasRegistration(event.id);
    setBusy(event.id);
    setError('');
    try {
      if (registered) {
        await api.deregister(activeUser.id, event.id);
        setNotice(`Registration removed from ${event.title}.`);
      } else {
        await api.register(activeUser.id, event.id);
        setNotice(`You are registered for ${event.title}.`);
      }
      await refresh(true);
    } catch (problem) {
      setError(problem.message);
      await refresh(true);
    } finally {
      setBusy('');
    }
  };

  const openCreate = () => {
    setForm({ title: '', capacity: '', status: 'open' });
    setModal({ kind: 'event' });
  };

  const openEdit = (event) => {
    setForm({ title: event.title, capacity: String(event.capacity ?? ''), status: event.status || 'open' });
    setModal({ kind: 'event', event });
  };

  const saveEvent = async (event) => {
    event.preventDefault();
    if (!activeUser) return setError('Choose an organizer profile to continue.');
    setBusy('event-form');
    setError('');
    try {
      const data = { title: form.title.trim(), capacity: Number(form.capacity), status: form.status };
      if (modal.event) await api.updateEvent(modal.event.id, data);
      else await api.createEvent({ ...data, organizer_id: activeUser.id });
      setModal(null);
      setNotice(modal.event ? 'Event updated.' : 'Event created.');
      await refresh(true);
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy('');
    }
  };

  const removeEvent = async (event) => {
    if (!window.confirm(`Delete “${event.title}” and its registrations?`)) return;
    setBusy(event.id);
    try {
      await api.deleteEvent(event.id);
      setNotice('Event and registrations deleted.');
      if (selectedEvent?.id === event.id) setSelectedEvent(null);
      await refresh(true);
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy('');
    }
  };

  const showParticipants = async (event) => {
    setSelectedEvent(event);
    setBusy(`attendees-${event.id}`);
    try {
      setParticipants(await api.eventRegistrations(event.id));
    } catch (problem) {
      setError(problem.message);
      setParticipants([]);
    } finally {
      setBusy('');
    }
  };

  const addProfile = async (event) => {
    event.preventDefault();
    setBusy('profile');
    setError('');
    try {
      const created = await api.createUser(form.email, form.profileRole);
      setUsers((current) => [...current, created]);
      setRole(normalizeRole(created.role));
      setUserId(created.id);
      setModal(null);
      setNotice(`${roleLabel(created.role)} profile created.`);
      setForm({ title: '', capacity: '', status: 'open' });
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy('');
    }
  };

  const filteredEvents = events.filter((event) => event.title.toLowerCase().includes(query.toLowerCase()));
  const registeredEventIds = new Set(myRegistrations.map((row) => row.event_id));
  const myEventRows = myRegistrations.map((registration) => ({
    ...registration.events,
    event_id: registration.event_id,
    registered_at: registration.created_at,
  })).filter((event) => event.id);
  const activeOpenEvents = events.filter(isRegistrationOpen).length;
  const totalRegistrations = Object.values(counts).reduce((sum, count) => sum + count, 0);

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#home" onClick={(event) => { event.preventDefault(); setView(isOrganizer ? 'dashboard' : 'events'); }}>
        <span className="brand-mark"><Icon>◇</Icon></span><span>Campus<span className="brand-light">Connect</span></span>
      </a>
      <nav className="main-nav" aria-label="Main navigation">
        {isOrganizer ? <>
          <button className={view === 'dashboard' ? 'nav-link active' : 'nav-link'} onClick={() => setView('dashboard')}>Dashboard</button>
          <button className="nav-link" onClick={openCreate}>Create Event</button>
          <button className={view === 'participants' ? 'nav-link active' : 'nav-link'} onClick={() => setView('participants')}>Participation List</button>
        </> : <>
          <button className={view === 'events' ? 'nav-link active' : 'nav-link'} onClick={() => setView('events')}>Events Dashboard</button>
          <button className={view === 'my-events' ? 'nav-link active' : 'nav-link'} onClick={() => setView('my-events')}>My Registrations</button>
        </>}
      </nav>
      <div className="profile-controls">
        <div className="role-switch" aria-label="Switch role">
          {['student', 'organizer'].map((item) => <button key={item} className={role === item ? 'role-option selected' : 'role-option'} onClick={() => chooseRole(item)}>{roleLabel(item)}</button>)}
        </div>
        <select className="profile-select" value={activeUser?.id || ''} onChange={(event) => setUserId(event.target.value)} aria-label="Choose profile">
          <option value="">Choose {roleLabel(role).toLowerCase()}</option>
          {activeUsers.map((user) => <option key={user.id} value={user.id}>{user.email}</option>)}
        </select>
        <button className="profile-add" onClick={() => { setForm({ email: '', profileRole: role }); setModal({ kind: 'profile' }); }}>+ Profile</button>
      </div>
    </header>

    <main className="page-wrap">
      {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss error">×</button></div>}
      {isOrganizer ? <>
        <section className="page-heading organizer-heading">
          <div><p className="eyebrow">ORGANIZER WORKSPACE</p><h1>Organizer Dashboard</h1><p className="subheading">Manage events, track registrations, and see who is coming.</p></div>
          <button className="button primary" onClick={openCreate}>＋ Create Event</button>
        </section>
        {view === 'dashboard' && <>
          <section className="metrics-grid">
            <Metric icon="▦" label="Events Created" value={events.length} />
            <Metric icon="♙" label="Total Registrations" value={totalRegistrations} tone="green" />
            <Metric icon="◷" label="Open Events" value={activeOpenEvents} tone="amber" />
          </section>
          <section className="section-block">
            <div className="section-title-row"><div><p className="eyebrow">YOUR CAMPUS PROGRAM</p><h2>Managed Events</h2></div><span className="muted">{refreshing ? 'Refreshing…' : `${events.length} event${events.length === 1 ? '' : 's'}`}</span></div>
            {loading ? <Loading /> : events.length ? <EventTable events={events} counts={counts} onParticipants={showParticipants} onEdit={openEdit} onDelete={removeEvent} busy={busy} /> : <Empty title="No events yet" detail="Create your first event to start accepting registrations." action="Create Event" onAction={openCreate} />}
          </section>
        </>}
        {view === 'participants' && <section className="section-block">
          <div className="section-title-row"><div><p className="eyebrow">ATTENDEE ROSTER</p><h2>Participation List</h2></div></div>
          <div className="toolbar"><label className="field-inline">Event<select value={selectedEvent?.id || ''} onChange={(event) => { const picked = events.find((item) => item.id === event.target.value); if (picked) showParticipants(picked); else setSelectedEvent(null); }}><option value="">Choose an event</option>{events.map((event) => <option key={event.id} value={event.id}>{event.title}</option>)}</select></label>
            <span className="count-pill">{selectedEvent ? `${participants.length} registered` : 'Select an event'}</span></div>
          {selectedEvent && (busy === `attendees-${selectedEvent.id}` ? <Loading /> : participants.length ? <ParticipantTable participants={participants} /> : <Empty title="No registrations yet" detail="Student registrations will appear here as they arrive." />)}
        </section>}
      </> : <>
        <section className="student-intro">
          <div className="campus-emblem"><Icon>⌂</Icon></div>
          <div className="intro-copy"><p className="eyebrow">YOUR CAMPUS, IN MOTION</p><h1>{view === 'my-events' ? 'My Registrations' : 'Campus Events'}</h1><p className="subheading">{view === 'my-events' ? 'Keep track of the events you have joined.' : 'Find your next workshop, competition, or campus gathering.'}</p></div>
          <div className="available-card"><span className="metric-icon"><Icon>▣</Icon></span><div><span className="muted">Open events</span><strong>{activeOpenEvents}</strong></div></div>
        </section>
        {view === 'events' && <div className="toolbar event-toolbar"><label className="search-box"><Icon>⌕</Icon><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search events by title…" /></label><span className="muted">{refreshing ? 'Updating live…' : `${filteredEvents.length} events`}</span></div>}
        {loading ? <Loading /> : view === 'events' ? <section className="event-grid">
          {filteredEvents.length ? filteredEvents.map((event) => <EventCard key={event.id} event={event} count={counts[event.id] || 0} registered={registeredEventIds.has(event.id)} busy={busy === event.id} onRegister={() => changeRegistration(event)} onDetails={() => setSelectedEvent(event)} />) : <Empty title="No events found" detail={events.length ? 'Try another title search.' : 'There are no events to browse right now.'} onAction={events.length ? () => setQuery('') : undefined} action={events.length ? 'Clear search' : undefined} />}
        </section> : <section className="section-block">
          {myEventRows.length ? <div className="my-registration-list">{myEventRows.map((event) => <article className="registration-row" key={event.event_id}><div className="event-symbol"><Icon>✦</Icon></div><div className="registration-main"><h3>{event.title}</h3><p className="muted">Registered {dateLabel(event.registered_at)} · {Number(event.capacity) - Number(counts[event.id] || 0)} seats remaining</p></div><span className={`status-badge ${isRegistrationOpen(event) ? 'status-open' : 'status-closed'}`}>{event.status || 'open'}</span><button className="button quiet danger-text" disabled={busy === event.id} onClick={() => changeRegistration(event)}>{busy === event.id ? 'Working…' : 'Deregister'}</button></article>)}</div> : <Empty title="No registrations yet" detail="Browse campus events and reserve a seat when you find one." action="Browse Events" onAction={() => setView('events')} />}
        </section>}
      </>}
      <footer className="page-footer"><span>Campus Connect</span><span>Event information refreshes automatically</span><button onClick={() => refresh()} disabled={refreshing}>{refreshing ? 'Refreshing…' : 'Refresh now'}</button></footer>
    </main>

    {selectedEvent && view !== 'participants' && !isOrganizer && <Modal title={selectedEvent.title} onClose={() => setSelectedEvent(null)}>
      <div className="detail-body"><div className="detail-banner"><span className="detail-mark">✦</span><span className={`status-badge ${isRegistrationOpen(selectedEvent) ? 'status-open' : 'status-closed'}`}>{selectedEvent.status || 'open'}</span></div>
        <div className="detail-capacity"><div><span className="muted">Registrations</span><strong>{counts[selectedEvent.id] || 0} / {selectedEvent.capacity}</strong></div><div className="capacity-track"><span style={{ width: `${Math.min(100, ((counts[selectedEvent.id] || 0) / Math.max(1, selectedEvent.capacity)) * 100)}%` }} /></div><span className="muted">{seatCount(selectedEvent)} seats remaining</span></div>
        <button className="button primary full" disabled={busy === selectedEvent.id || (!isRegistrationOpen(selectedEvent) && !hasRegistration(selectedEvent.id)) || (!hasRegistration(selectedEvent.id) && seatCount(selectedEvent) < 1)} onClick={() => changeRegistration(selectedEvent)}>{busy === selectedEvent.id ? 'Working…' : hasRegistration(selectedEvent.id) ? 'Deregister' : 'Register'}</button>
      </div>
    </Modal>}

    {modal?.kind === 'event' && <Modal title={modal.event ? 'Edit Event' : 'Create Event'} onClose={() => setModal(null)}>
      <form className="form-stack" onSubmit={saveEvent}>
        <label>Event title<input autoFocus required maxLength="120" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="e.g. Robotics & Embedded Systems Expo" /></label>
        <label>Capacity<input required type="number" min="1" step="1" value={form.capacity} onChange={(event) => setForm({ ...form, capacity: event.target.value })} placeholder="Maximum number of students" /></label>
        <label>Registration status<select value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}><option value="open">Open</option><option value="closed">Closed</option></select></label>
        <div className="modal-actions"><button type="button" className="button quiet" onClick={() => setModal(null)}>Cancel</button><button className="button primary" disabled={busy === 'event-form'}>{busy === 'event-form' ? 'Saving…' : modal.event ? 'Save Changes' : 'Create Event'}</button></div>
      </form>
    </Modal>}

    {modal?.kind === 'profile' && <Modal title="Add a profile" onClose={() => setModal(null)}>
      <form className="form-stack" onSubmit={addProfile}>
        <p className="form-hint">Profiles are stored in the existing users table. There are no sign-in credentials.</p>
        <label>Email<input autoFocus type="email" required maxLength="255" value={form.email || ''} onChange={(event) => setForm({ ...form, email: event.target.value })} placeholder="student@campus.edu" /></label>
        <label>Role<select value={form.profileRole || role} onChange={(event) => setForm({ ...form, profileRole: event.target.value })}><option value="student">Student</option><option value="organizer">Organizer</option></select></label>
        <div className="modal-actions"><button type="button" className="button quiet" onClick={() => setModal(null)}>Cancel</button><button className="button primary" disabled={busy === 'profile'}>{busy === 'profile' ? 'Creating…' : 'Create Profile'}</button></div>
      </form>
    </Modal>}
    {notice && <div className="toast" role="status"><span className="toast-check">✓</span>{notice}</div>}
  </div>;
}

function Metric({ icon, label, value, tone = '' }) {
  return <article className="metric-card"><div className={`metric-icon ${tone}`}><Icon>{icon}</Icon></div><div><span className="muted">{label}</span><strong>{value}</strong></div></article>;
}

function EventCard({ event, count, registered, busy, onRegister, onDetails }) {
  const capacity = Number(event.capacity || 0);
  const remaining = Math.max(0, capacity - count);
  const open = isRegistrationOpen(event);
  return <article className="event-card">
    <div className="card-topline"><span className="category-tag">Campus event</span><span className={`seat-tag ${remaining <= Math.ceil(capacity * 0.15) ? 'seat-low' : ''}`}>{remaining} {remaining === 1 ? 'seat' : 'seats'} left</span></div>
    <div className="event-title-line"><div className="event-symbol"><Icon>✦</Icon></div><h2>{event.title}</h2></div>
    <div className="event-meta"><span><Icon>♙</Icon>{count} registered</span><span><Icon>▣</Icon>Capacity {capacity}</span></div>
    <div className="card-footer"><button className="text-button" onClick={onDetails}>View Details</button><button className={`button ${registered ? 'secondary' : 'primary'}`} disabled={busy || (!registered && (!open || remaining <= 0))} onClick={onRegister}>{busy ? 'Working…' : registered ? 'Deregister' : open ? 'Register' : 'Closed'}</button></div>
  </article>;
}

function EventTable({ events, counts, onParticipants, onEdit, onDelete, busy }) {
  return <div className="table-wrap"><table><thead><tr><th>Event</th><th>Registrations</th><th>Status</th><th>Actions</th></tr></thead><tbody>{events.map((event) => <tr key={event.id}>
    <td><div className="table-event"><span className="event-symbol small"><Icon>✦</Icon></span><strong>{event.title}</strong></div></td>
    <td><span className="mono">{counts[event.id] || 0} / {event.capacity}</span></td>
    <td><span className={`status-badge ${isRegistrationOpen(event) ? 'status-open' : 'status-closed'}`}>{event.status || 'open'}</span></td>
    <td><div className="table-actions"><button className="text-button" onClick={() => onParticipants(event)}>Participants</button><button className="text-button" onClick={() => onEdit(event)}>Edit</button><button className="text-button danger-text" disabled={busy === event.id} onClick={() => onDelete(event)}>{busy === event.id ? 'Working…' : 'Delete'}</button></div></td>
  </tr>)}</tbody></table></div>;
}

function ParticipantTable({ participants }) {
  return <div className="table-wrap"><table><thead><tr><th>Student</th><th>Role</th><th>Registered</th></tr></thead><tbody>{participants.map((item) => <tr key={item.id}><td><div className="student-cell"><span className="avatar">{(item.users?.email || '?').slice(0, 1).toUpperCase()}</span><strong>{item.users?.email || 'Unknown user'}</strong></div></td><td className="muted">{item.users?.role ? roleLabel(item.users.role) : '—'}</td><td className="mono">{dateLabel(item.created_at)}</td></tr>)}</tbody></table></div>;
}

function Empty({ title, detail, action, onAction }) {
  return <div className="empty-state"><div className="empty-icon"><Icon>◇</Icon></div><h3>{title}</h3><p>{detail}</p>{action && onAction && <button className="button primary" onClick={onAction}>{action}</button>}</div>;
}

function Loading() {
  return <div className="loading-state"><span className="spinner" />Loading live data…</div>;
}

export default App;
