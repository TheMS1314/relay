let token = null;
const headers = { 'content-type': 'application/json' };
const $ = (selector) => document.querySelector(selector);
const loadDashboardConfig = async () => { if (token) return; const response = await fetch('/dashboard-config', { cache: 'no-store' }); if (!response.ok) throw Error('Dashboard configuration unavailable'); const data = await response.json(); token = data.api_token; };
const api = async (path, options = {}) => { await loadDashboardConfig(); const response = await fetch(path, { headers: { ...headers, Authorization: `Bearer ${token}` }, ...options }); const data = await response.json(); if (!response.ok) throw Error(data.detail || 'Request failed'); return data; };
const formatDate = (value) => new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
let events = [];
let destinations = [];
let details = [];
let destinationHealth = [];
let deadLetters = [];
let eventCursor = null;
let hasMoreEvents = false;
let systemSummary = null;

function showToast(message) { const toast = $('#toast'); toast.textContent = message; toast.classList.add('show'); setTimeout(() => toast.classList.remove('show'), 2200); }
function eventStatus(event) { const failed = event.deliveries?.some((delivery) => ['failed', 'retrying'].includes(delivery.status)); const done = event.deliveries?.length && event.deliveries.every((delivery) => delivery.status === 'delivered'); return failed ? ['bad', 'Needs attention'] : done ? ['ok', 'Delivered'] : ['wait', 'In progress']; }
function renderStats(summary) { const cards = [['Accepted events', summary.total_events, 'All time'], ['Delivered', summary.delivered, `${summary.total_deliveries} deliveries`], ['Needs attention', summary.failed, 'Failed deliveries'], ['Active destinations', summary.active_destinations, 'Receiving events']]; $('#stats').innerHTML = cards.map((card, index) => `<div class="stat ${index === 2 ? 'alert' : ''}"><small>${card[0]}</small><strong>${card[1]}</strong><div class="note">${card[2]}</div></div>`).join(''); }
function renderIncident(summary) { const banner = $('#incident-banner'); if (!summary.failed && !summary.active) { banner.classList.remove('visible'); banner.innerHTML = ''; return; } const failed = summary.failed || 0; const active = summary.active || 0; banner.innerHTML = `<span class="incident-icon">!</span><div><b>${failed ? `${failed} delivery${failed === 1 ? '' : 'ies'} need attention` : 'Delivery pipeline is active'}</b><small>${active ? `${active} delivery${active === 1 ? '' : 'ies'} currently processing or retrying.` : 'Open Events to inspect the affected deliveries.'}</small></div><button class="text-btn" data-view="${failed ? 'events' : 'system'}">Review now →</button>`; banner.classList.add('visible'); banner.querySelector('[data-view]').onclick = () => showView(banner.querySelector('[data-view]').dataset.view); }
const numberFormat = new Intl.NumberFormat();
const percentFormat = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 });
const clockFormat = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
let volumeEnd = null;
let volumeBuckets = [];

function renderVolume() {
  const chart = $('#volume-chart');
  const readout = $('#volume-value');
  const total = volumeBuckets.reduce((sum, bucket) => sum + bucket.count, 0);
  $('#volume-total').textContent = `${numberFormat.format(total)} accepted`;
  readout.textContent = '';
  if (!total) {
    chart.innerHTML = '<p class="chart-empty">No events were accepted in the last 24 hours.</p>';
    return;
  }

  const style = $('#volume-style').value;
  const peak = Math.max(...volumeBuckets.map(({ count }) => count));
  const tick = Math.max(1, Math.ceil(peak / 3));
  const pointHeight = (count) => count / (tick * 3) * 100;
  const points = volumeBuckets.map(({ count }, index) => `${index * 10 + 5},${100 - pointHeight(count)}`);
  const trace = `<polyline points="${points.join(' ')}" />`;
  const area = `<polygon points="5,100 ${points.join(' ')} 115,100" />`;
  chart.innerHTML = `
    <div class="chart-scale" aria-hidden="true">${[3, 2, 1, 0].map((step) => `<span>${numberFormat.format(step * tick)}</span>`).join('')}</div>
    <div class="chart-plot">
      <div class="chart-grid" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
      ${style === 'bar' ? '' : `<svg class="chart-trace" viewBox="0 0 120 100" preserveAspectRatio="none" aria-hidden="true">${style === 'area' ? area : ''}${trace}</svg>`}
      ${volumeBuckets.map(({ start, count }, index) => {
        const end = volumeBuckets[index + 1]?.start ?? volumeEnd;
        const label = `${formatDate(start)} – ${formatDate(end)} · ${numberFormat.format(count)} accepted`;
        return `<button type="button" class="chart-bucket ${style === 'bar' ? 'bar' : 'point'}" style="--value:${pointHeight(count)}%" aria-label="${label}" title="${label}"><i aria-hidden="true"></i></button>`;
      }).join('')}
    </div>
    <div class="chart-time" aria-hidden="true"><span>24h ago</span><span>12h ago</span><span>Now</span></div>`;
  for (const bucket of chart.querySelectorAll('.chart-bucket')) {
    const showValue = () => { readout.textContent = bucket.title; };
    bucket.addEventListener('pointerenter', showValue);
    bucket.addEventListener('focus', showValue);
    bucket.addEventListener('click', showValue);
  }
}

function renderHealth(summary) {
  const segments = [
    ['Delivered', summary.delivered, 'var(--green)'],
    ['Failed', summary.failed, 'var(--red)'],
    ['In progress', summary.active, 'var(--amber)'],
  ];
  const known = segments.reduce((sum, [, count]) => sum + count, 0);
  const total = Math.max(summary.total_deliveries, known);
  if (total > known) segments.push(['Other', total - known, 'var(--line)']);

  let offset = 0;
  const stops = segments.filter(([, count]) => count > 0).map(([, count, color]) => {
    const start = offset;
    offset += count / total * 100;
    return `${color} ${start}% ${Math.min(100, offset)}%`;
  });
  const background = total ? (stops.length === 1 ? segments.find(([, count]) => count > 0)[2] : `conic-gradient(${stops.join(', ')})`) : 'var(--line)';
  $('#health-chart').innerHTML = `
    <div class="donut-ring" style="background:${background}"><div class="donut-inner">
      <strong>${total ? percentFormat.format(summary.delivered / total) : '—'}</strong><small>${total ? 'Delivered' : 'No deliveries'}</small>
    </div></div>
    <p class="chart-caption">${total ? `${numberFormat.format(summary.delivered)} of ${numberFormat.format(total)} delivered` : 'Delivery outcomes will appear here.'}</p>`;
  $('#health-legend').innerHTML = segments.map(([label, count, color]) => `
    <div class="legend"><span><i class="dot" style="background:${color}"></i>${label}</span>
      <b>${numberFormat.format(count)} <small>${total ? percentFormat.format(count / total) : '—'}</small></b></div>`).join('');
}
function eventRows(items, empty = 'No events yet. Send a sample event to begin.') { if (!items.length) return `<div class="event-row">${empty}</div>`; return `<div class="table-head"><span>Event</span><span>Type</span><span>Destinations</span><span>Status</span><span></span></div>` + items.map((event) => { const [className, label] = eventStatus(event); const delivered = event.deliveries?.filter((delivery) => delivery.status === 'delivered').length || 0; return `<div class="event-row"><div><div class="event-id">${event.id}</div><div class="event-meta">${event.source_id} · ${formatDate(event.received_at)}</div></div><span>${event.event_type}</span><span>${delivered}/${event.deliveries?.length || 0}</span><span class="pill ${className}">${label}</span><button class="text-btn" onclick="openEvent('${event.id}')">Inspect →</button></div>`; }).join(''); }
function renderDestinations() { $('#destination-cards').innerHTML = destinations.map((destination) => { const health = destinationHealth.find((item) => item.destination_id === destination.id) || {}; const rate = health.success_rate == null ? 'No traffic' : `${health.success_rate}% success`; return `<div class="card destination-card"><div class="destination-card-head"><div><h3>${destination.name}</h3><span class="status-label ${destination.status === 'active' ? 'ok' : 'wait'}">${destination.status === 'active' ? 'Active' : 'Paused'}</span></div><button class="secondary compact" onclick="toggleDestination('${destination.id}','${destination.status}')">${destination.status === 'active' ? 'Pause' : 'Resume'}</button></div><code>${destination.endpoint_url}</code><div class="health-summary"><strong>${rate}</strong><span>${health.total_deliveries || 0} deliveries · ${health.active || 0} in progress</span></div><div class="health-bar"><i style="width:${health.success_rate || 0}%"></i></div><div class="destination-metrics"><span>Delivered <b>${health.delivered || 0}</b></span><span>Failed <b>${health.failed || 0}</b></span><span>Concurrency <b>${destination.concurrency_limit}</b></span></div><div class="destination-controls"><select class="mode-select" onchange="setMode('${destination.id}',this.value)"><option value="success" ${destination.simulator_mode === 'success' ? 'selected' : ''}>Healthy · 200 OK</option><option value="fail" ${destination.simulator_mode === 'fail' ? 'selected' : ''}>Fail · 503 error</option><option value="slow" ${destination.simulator_mode === 'slow' ? 'selected' : ''}>Slow · 2.5 sec</option></select><button class="text-btn" onclick="testDestination('${destination.id}')">Send test</button></div></div>`; }).join(''); }
async function refresh() {
  try {
    const [summary, rawEvents, rawDestinations, rawHealth, rawDeadLetters] = await Promise.all([api('/v1/summary'), api('/v1/events?limit=100'), api('/v1/destinations'), api('/v1/destinations/health'), api('/v1/dead-letters')]);
    events = rawEvents; eventCursor = rawEvents.length ? rawEvents[rawEvents.length - 1].received_at : null; hasMoreEvents = rawEvents.length === 100; destinations = rawDestinations; destinationHealth = rawHealth; details = await Promise.all(events.slice(0, 40).map((event) => api(`/v1/events/${event.id}`)));
    renderStats(summary); renderIncident(summary); renderSettings();
    const chart = $('#volume-chart');
    volumeBuckets = summary.event_volume;
    volumeEnd = summary.event_volume_end;
    const chartInUse = chart.querySelector('.chart-bucket') && chart.matches(':hover, :focus-within');
    if (!chartInUse) renderVolume();
    renderHealth(summary);
    systemSummary = summary;
    renderSystem(); $('#recent-events').innerHTML = eventRows(details.slice(0, 8)); $('#all-events').innerHTML = eventRows(details); $('#load-more-events').textContent = hasMoreEvents ? 'Load more events' : 'All events loaded'; renderDestinations();
    deadLetters = rawDeadLetters; $('#dead-count').textContent = deadLetters.length; renderDeadLetters();
    $('#last-updated').textContent = `Synced ${new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
    populateFilters();
  } catch (error) {
    showToast(`Dashboard refresh failed: ${error.message}`);
    $('#last-updated').textContent = 'Sync failed';
    $('#recent-events').innerHTML = '<div class="event-row">Relay could not refresh this view. Check the API health endpoint and try again.</div>'; return false;
  }
  return true;
}
let systemChecks = null;

async function checkHealth(path) {
  try {
    const response = await fetch(path, { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    return response.ok;
  } catch {
    return false;
  }
}

async function runSystemRefresh() {
  const button = $('#system-refresh');
  if (button.disabled) return;
  const status = $('#system-refresh-status');
  button.disabled = true;
  button.classList.add('loading');
  button.textContent = 'Checking…';
  status.textContent = 'Checking API and database…';
  try {
    const [live, ready] = await Promise.all([checkHealth('/health/live'), checkHealth('/health/ready')]);
    systemChecks = { live, ready };
    renderSystem();
    const healthy = live && ready;
    status.textContent = `${healthy ? 'Checks passed' : 'Check failed'} · ${clockFormat.format(new Date())}`;
    $('.sidebar-footer b').textContent = healthy ? 'API and database healthy' : 'Health check failed';
    $('.sidebar-footer small').textContent = `Checked at ${clockFormat.format(new Date())}`;
    $('.pulse').classList.toggle('unhealthy', !healthy);
  } finally {
    button.disabled = false;
    button.classList.remove('loading');
    button.textContent = 'Refresh checks';
  }
}

function renderSettings() { $('#settings-api-url').textContent = location.origin; }

function renderSystem() {
  const summary = systemSummary;
  const cards = [
    ['API service', systemChecks?.live, 'Responding', 'Unavailable', 'Liveness check'],
    ['Database', systemChecks?.ready, 'Connected', 'Check failed', 'Readiness check'],
  ].map(([label, check, good, bad, source]) => [label, check == null ? 'Checking…' : check ? good : bad, check == null ? '' : check ? 'ok' : 'bad', source]);
  cards.push(
    ['Delivery success rate', summary?.success_rate == null ? '—' : percentFormat.format(summary.success_rate / 100), '', 'Delivered share · all time'],
    ['Outbox backlog', summary ? numberFormat.format(summary.pending_outbox) : '—', summary?.pending_outbox ? 'wait' : '', 'Messages waiting to publish'],
  );
  $('#system-cards').innerHTML = cards.map(([label, value, state, source]) =>
    `<div class="system-card"><span>${label}</span><strong class="${state}">${value}</strong><small>${source}</small></div>`).join('');
  if (summary) {
    $('#system-signals').innerHTML = [
      ['Accepted events', summary.total_events], ['Active deliveries', summary.active],
      ['Failed deliveries', summary.failed], ['Active destinations', summary.active_destinations],
    ].map(([label, count]) => `<div class="signal-row"><span>${label}</span><b>${numberFormat.format(count)}</b></div>`).join('');
  }
}
function renderDeadLetters() {
  const query = $('#dead-search').value.trim().toLowerCase();
  const items = deadLetters.filter((letter) =>
    letter.reason.toLowerCase().includes(query) || letter.delivery_id.toLowerCase().includes(query));
  const grouped = items.reduce((acc, letter) => { acc[letter.reason] = (acc[letter.reason] || 0) + 1; return acc; }, {}); $('#dead-summary').innerHTML = Object.entries(grouped).map(([reason, count]) => `<div class="recovery-chip"><b>${count}</b><span>${reason}</span></div>`).join('') || '<div class="recovery-chip empty">No unresolved failures</div>'; $('#dead-letters-list').innerHTML = items.length ? items.map((letter) => `<div class="dead-row"><div><code>${letter.delivery_id}</code><small>${letter.destination_id || 'Unknown destination'} · ${formatDate(letter.created_at)}</small></div><span class="bad">${letter.reason}</span><button class="secondary compact" onclick="replayDead('${letter.id}')">Replay</button></div>`).join('') : '<div class="event-row">No matching dead letters.</div>'; }
async function replayDead(id) { await api(`/v1/dead-letters/${id}/replay`, { method: 'POST' }); showToast('Dead letter replay queued'); await refresh(); }
async function replayVisibleDead() { const visible = [...document.querySelectorAll('.dead-row button')]; if (!visible.length) return showToast('No dead letters to replay'); for (const button of visible) await replayDead(button.getAttribute('onclick').match(/'([^']+)'/)[1]); }
function populateFilters() { const sources = [...new Set(events.map((event) => event.source_id))]; const types = [...new Set(events.map((event) => event.event_type))]; $('#source-filter').innerHTML = '<option value="">All sources</option>' + sources.map((source) => `<option>${source}</option>`).join(''); $('#type-filter').innerHTML = '<option value="">All event types</option>' + types.map((type) => `<option>${type}</option>`).join(''); }
async function loadMoreEvents() { if (!eventCursor || !hasMoreEvents) return; const next = await api(`/v1/events?limit=100&before=${encodeURIComponent(eventCursor)}`); if (!next.length) { hasMoreEvents = false; $('#load-more-events').textContent = 'All events loaded'; return; } const nextDetails = await Promise.all(next.slice(0, 40).map((event) => api(`/v1/events/${event.id}`))); events = events.concat(next); details = details.concat(nextDetails); eventCursor = next[next.length - 1].received_at; hasMoreEvents = next.length === 100; $('#all-events').innerHTML = eventRows(details); $('#load-more-events').textContent = hasMoreEvents ? 'Load more events' : 'All events loaded'; populateFilters(); }
async function send() { await api('/v1/events', { method: 'POST', body: JSON.stringify({ source_id: 'checkout-web', provider_event_id: `demo-${Date.now()}`, event_type: 'order.paid', payload: { order_id: `ord_${Math.random().toString(36).slice(2, 8)}`, amount: 12900, currency: 'usd' } }) }); showToast('Event accepted'); refresh(); }
async function openEvent(id) { const event = await api(`/v1/events/${id}`); const attempts = [...event.attempts].sort((a, b) => new Date(a.started_at) - new Date(b.started_at)); const attemptRows = attempts.length ? attempts.map((attempt) => `<div class="timeline-row"><span class="timeline-dot ${attempt.outcome === 'delivered' ? 'ok' : attempt.outcome === 'failed' ? 'bad' : 'wait'}"></span><div><b>Attempt ${attempt.attempt_number}</b><small>${attempt.outcome || 'processed'}${attempt.response_code ? ` · HTTP ${attempt.response_code}` : ''}${attempt.error_code ? ` · ${attempt.error_code}` : ''}</small></div><time>${formatDate(attempt.started_at)}</time></div>`).join('') : '<div class="empty-detail">No delivery attempts recorded yet.</div>'; const deliveryRows = event.deliveries.map((delivery) => `<div class="attempt"><div class="attempt-head"><b>${delivery.destination_id}</b><span class="pill ${delivery.status === 'delivered' ? 'ok' : delivery.status === 'failed' ? 'bad' : 'wait'}">${delivery.status}</span></div><small>${delivery.attempt_count} attempts${delivery.last_response_code ? ` · HTTP ${delivery.last_response_code}` : ''}</small>${delivery.last_error ? `<p class="error-copy">${delivery.last_error}</p>` : ''}</div>`).join(''); $('#detail').innerHTML = `<p class="eyebrow">EVENT DETAIL</p><h2>${event.event_type}</h2><p class="event-meta">${event.id} · ${formatDate(event.received_at)} · ${event.source_id}</p><div class="detail-actions"><button class="secondary" onclick="copyValue('${event.id}')">Copy event ID</button><button class="primary compact" onclick="replay('${event.id}')">Replay unfinished</button></div><p class="eyebrow section-label">DELIVERIES</p>${deliveryRows}<p class="eyebrow section-label">ATTEMPT TIMELINE</p><div class="timeline">${attemptRows}</div><p class="eyebrow section-label">PAYLOAD</p><pre class="payload">${JSON.stringify(event.payload, null, 2)}</pre>`; $('#drawer').classList.add('open'); }
async function copyValue(value) { await navigator.clipboard.writeText(value); showToast('Copied to clipboard'); }
async function replay(id) { await api(`/v1/events/${id}/replay`, { method: 'POST' }); showToast('Replay queued'); await refresh(); openEvent(id); }
async function setMode(id, mode) { await api(`/v1/simulator/${id}/mode`, { method: 'POST', body: JSON.stringify({ mode }) }); showToast('Receiver behavior updated'); refresh(); }
async function toggleDestination(id, status) { await api(`/v1/destinations/${id}`, { method: 'PATCH', body: JSON.stringify({ status: status === 'active' ? 'paused' : 'active' }) }); showToast(status === 'active' ? 'Destination paused' : 'Destination resumed'); refresh(); }
async function testDestination(id) { try { await api(`/simulate/${id}`, { method: 'POST' }); showToast('Test delivery returned successfully'); } catch (error) { showToast(`Test delivery failed: ${error.message}`); } }
function showView(view) { document.querySelectorAll('.view').forEach((item) => item.classList.remove('active')); $(`#view-${view}`).classList.add('active'); document.querySelectorAll('.nav').forEach((item) => item.classList.toggle('active', item.dataset.view === view)); $('#page-title').textContent = view === 'dead-letters' ? 'Dead letters' : view === 'system' ? 'System health' : view === 'settings' ? 'Settings' : view[0].toUpperCase() + view.slice(1); }
document.querySelectorAll('.nav').forEach((item) => item.addEventListener('click', (event) => { event.preventDefault(); showView(item.dataset.view); })); document.querySelectorAll('[data-view="events"]').forEach((item) => item.addEventListener('click', () => showView('events'))); $('#send').onclick = send; $('#send-events').onclick = send; $('#manual-refresh').onclick = refresh; $('#load-more-events').onclick = loadMoreEvents; $('#system-refresh').onclick = runSystemRefresh; $('#volume-style').onchange = renderVolume; $('#replay-all-dead').onclick = replayVisibleDead; $('#clear-dead-filters').onclick = () => { $('#dead-search').value = ''; renderDeadLetters(); }; $('#dead-search').addEventListener('input', renderDeadLetters); $('#close-drawer').onclick = () => $('#drawer').classList.remove('open'); $('#clear-filters').onclick = () => { $('#event-search').value = ''; $('#source-filter').value = ''; $('#type-filter').value = ''; $('#all-events').innerHTML = eventRows(details); $('#load-more-events').textContent = hasMoreEvents ? 'Load more events' : 'All events loaded'; }; ['event-search', 'source-filter', 'type-filter'].forEach((id) => $(`#${id}`).addEventListener('input', () => { const query = $('#event-search').value.toLowerCase(); const source = $('#source-filter').value; const type = $('#type-filter').value; $('#all-events').innerHTML = eventRows(details.filter((event) => (!query || event.id.toLowerCase().includes(query) || event.provider_event_id.toLowerCase().includes(query)) && (!source || event.source_id === source) && (!type || event.event_type === type))); })); window.openEvent = openEvent; window.replay = replay; window.setMode = setMode; window.toggleDestination = toggleDestination; window.testDestination = testDestination; window.copyValue = copyValue; window.replayDead = replayDead; window.addEventListener('hashchange', () => { const target = location.hash.slice(1); if (['overview','events','destinations','dead-letters','system','settings'].includes(target)) showView(target); }); const initialView = location.hash.slice(1); if (['overview','events','destinations','dead-letters','system','settings'].includes(initialView)) showView(initialView); refresh(); runSystemRefresh(); setInterval(refresh, 5000);
