const $ = (selector) => document.querySelector(selector);
const api = async (path, options = {}) => {
  const response = await fetch(path, {
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (response.status === 401) location.replace('/sign-in');
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || 'Request failed');
  return data;
};
const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, (character) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
async function signOut() {
  try {
    const response = await fetch('/dashboard/session', { method: 'DELETE' });
    if (!response.ok) throw Error();
    location.replace('/sign-in');
  } catch {
    showToast('Could not sign out. Try again.');
  }
}
const formatDate = (value) => new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
let destinations = [];
let details = [];
let destinationHealth = [];
let deadLetters = [];
const EVENT_PAGE_SIZE = 50;
const eventPage = '/v1/events?include_deliveries=true&limit=' + EVENT_PAGE_SIZE;
let eventCursor = null;
let retainedHistory = false;
let loadingEvents = false;
let hasMoreEvents = false;
let systemSummary = null;

function showToast(message) { const toast = $('#toast'); toast.textContent = message; toast.classList.add('show'); setTimeout(() => toast.classList.remove('show'), 2200); }
function eventStatus(event) { if (event.deliveries?.length === 0) return ['wait', 'No receivers']; const failed = event.deliveries?.some((delivery) => ['failed', 'retrying'].includes(delivery.status)); const done = event.deliveries?.length && event.deliveries.every((delivery) => delivery.status === 'delivered'); return failed ? ['bad', 'Needs attention'] : done ? ['ok', 'Delivered'] : ['wait', 'In progress']; }
function renderStats(summary) { const cards = [['Accepted events', summary.total_events, 'All time'], ['Delivered', summary.delivered, `${summary.total_deliveries} deliveries`], ['Needs attention', summary.failed, 'Failed deliveries'], ['Active destinations', summary.active_destinations, 'Receiving events']]; $('#stats').innerHTML = cards.map((card, index) => `<div class="stat ${index === 2 ? 'alert' : ''}"><small>${card[0]}</small><strong>${card[1]}</strong><div class="note">${card[2]}</div></div>`).join(''); }
function renderIncident(summary) { const banner = $('#incident-banner'); if (!summary.failed && !summary.active) { banner.classList.remove('visible'); banner.innerHTML = ''; return; } const failed = summary.failed || 0; const active = summary.active || 0; banner.innerHTML = `<span class="incident-icon">!</span><div><b>${failed ? `${failed} delivery${failed === 1 ? '' : 'ies'} need attention` : 'Delivery pipeline is active'}</b><small>${active ? `${active} delivery${active === 1 ? '' : 'ies'} currently processing or retrying.` : 'Open Events to inspect the affected deliveries.'}</small></div><button class="text-btn" data-view="${failed ? 'events' : 'system'}">Review now →</button>`; banner.classList.add('visible'); banner.querySelector('[data-view]').onclick = () => showView(banner.querySelector('[data-view]').dataset.view); }
const numberFormat = new Intl.NumberFormat();
const percentFormat = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 });
const clockFormat = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
const metricLabels = {
  accepted: 'Accepted events',
  deliveries: 'Total deliveries',
  delivered: 'Delivered',
  failed: 'Failed deliveries',
  rate: 'Delivery success rate',
};
const groupLabels = { time: '2-hour intervals', event_type: 'event type', destination: 'destination' };
let insightData = null;
let insightRequest = null;
let timeChartStyle = 'bar';

function formatMetric(metric, value) {
  if (value == null) return 'No deliveries';
  return metric === 'rate' ? percentFormat.format(value) : numberFormat.format(value);
}

function metricValue(metric, point) {
  if (metric !== 'rate') return point[metric];
  return point.deliveries ? point.delivered / point.deliveries : null;
}

function renderTimeChart(chart, points, end, metric) {
  const style = $('#volume-style').value;
  const values = points.map((point) => metricValue(metric, point));
  const rate = metric === 'rate';
  const tick = rate ? 0.25 : Math.max(1, Math.ceil(Math.max(...values) / 3));
  const ticks = rate ? [4, 3, 2, 1, 0] : [3, 2, 1, 0];
  const height = (value) => value / (tick * ticks[0]) * 100;

  // A gap represents an interval with no denominator for the success rate.
  const segments = [];
  let segment = [];
  for (const [index, value] of values.entries()) {
    if (value == null) {
      if (segment.length) segments.push(segment);
      segment = [];
    } else {
      segment.push([index * 10 + 5, 100 - height(value)]);
    }
  }
  if (segment.length) segments.push(segment);
  const traces = segments.map((coords) => {
    const line = coords.map((point) => point.join(',')).join(' ');
    const area = style === 'area' ? '<polygon points="' + coords[0][0] + ',100 ' + line + ' ' + coords.at(-1)[0] + ',100" />' : '';
    return area + '<polyline points="' + line + '" />';
  }).join('');

  chart.innerHTML =
    '<div class="chart-scale" aria-hidden="true">' + ticks.map((step) => '<span>' + formatMetric(metric, step * tick) + '</span>').join('') + '</div>' +
    '<div class="chart-plot"><div class="chart-grid" aria-hidden="true">' + ticks.map(() => '<i></i>').join('') + '</div>' +
    (style === 'bar' ? '' : '<svg class="chart-trace" viewBox="0 0 120 100" preserveAspectRatio="none" aria-hidden="true">' + traces + '</svg>') +
    '</div><div class="chart-time" aria-hidden="true"><span>24h ago</span><span>12h ago</span><span>Now</span></div>';
  const plot = chart.querySelector('.chart-plot');
  for (const [index, point] of points.entries()) {
    const value = values[index];
    const button = document.createElement('button');
    const bucketEnd = points[index + 1]?.start ?? end;
    const denominator = rate && value != null ? ' (' + numberFormat.format(point.delivered) + ' of ' + numberFormat.format(point.deliveries) + ')' : '';
    button.type = 'button';
    button.className = 'chart-bucket ' + (style === 'bar' ? 'bar' : 'point');
    button.title = formatDate(point.start) + ' – ' + formatDate(bucketEnd) + ' · ' + formatMetric(metric, value) + denominator;
    button.setAttribute('aria-label', button.title);
    if (value != null) {
      button.style.setProperty('--value', height(value) + '%');
      const marker = document.createElement('i');
      marker.setAttribute('aria-hidden', 'true');
      button.append(marker);
    }
    const showValue = () => { $('#volume-value').textContent = button.title; };
    button.addEventListener('pointerenter', showValue);
    button.addEventListener('focus', showValue);
    button.addEventListener('click', showValue);
    plot.append(button);
  }
}

function renderGroupChart(chart, points, metric) {
  const groups = points.map((point) => ({ ...point, value: metricValue(metric, point) }));
  const labelCounts = new Map();
  for (const { label } of groups) labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1);
  groups.sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
  const max = metric === 'rate' ? 1 : Math.max(1, ...groups.map(({ value }) => value));
  const list = document.createElement('ul');
  list.className = 'insight-bars';
  for (const group of groups) {
    const row = document.createElement('li');
    const label = document.createElement('span');
    label.textContent = group.destination_id && labelCounts.get(group.label) > 1
      ? group.label + ' · ' + group.destination_id.slice(-8)
      : group.label;
    const track = document.createElement('span');
    track.className = 'insight-track';
    track.setAttribute('aria-hidden', 'true');
    const bar = document.createElement('i');
    bar.style.width = ((group.value ?? 0) / max * 100) + '%';
    track.append(bar);
    const value = document.createElement('strong');
    value.textContent = formatMetric(metric, group.value);
    if (metric === 'rate' && group.value != null) {
      value.textContent += ' (' + numberFormat.format(group.delivered) + '/' + numberFormat.format(group.deliveries) + ')';
    }
    row.append(label, track, value);
    list.append(row);
  }
  chart.replaceChildren(list);
}

function renderVolume() {
  const group = $('#volume-group').value;
  const metric = $('#volume-metric').value;
  if (insightData?.group !== group) return;
  const { points, end, truncated } = insightData;
  const chart = $('#volume-chart');
  chart.classList.toggle('chart-categories', group !== 'time');
  $('#volume-value').textContent = truncated
    ? 'Showing 12 groups with the most ' + (group === 'destination' ? 'deliveries.' : 'accepted events.')
    : '';
  const total = points.reduce((sum, point) => sum + point[metric === 'rate' ? 'delivered' : metric], 0);
  const deliveries = points.reduce((sum, point) => sum + point.deliveries, 0);
  const value = metric === 'rate' ? (deliveries ? total / deliveries : null) : total;
  $('#volume-total').textContent = formatMetric(metric, value) + ' · ' + metricLabels[metric] + (truncated ? ' in shown groups' : '');

  const hasTraffic = points.some((point) => metric === 'accepted' ? point.accepted : point.deliveries);
  if (!hasTraffic) {
    chart.innerHTML = '<p class="chart-empty">' + (metric === 'accepted' ? 'No events were accepted' : 'No deliveries were created for events accepted') + ' in this window.</p>';
  } else if (group === 'time') {
    renderTimeChart(chart, points, end, metric);
  } else {
    renderGroupChart(chart, points, metric);
  }
}

function describeChart() {
  const group = $('#volume-group').value;
  const metric = $('#volume-metric').value;
  const context = metric === 'accepted' ? 'Events received in the last 24 hours' : 'Current delivery outcomes for events received in the last 24 hours';
  const rate = metric === 'rate' ? ' · Delivered ÷ total deliveries' : '';
  $('#volume-description').textContent = context + ' · Grouped by ' + groupLabels[group] + rate;
}

async function refreshInsights() {
  const group = $('#volume-group').value;
  if (insightRequest?.group === group) return;
  insightRequest?.controller.abort();
  const request = { group, controller: new AbortController() };
  insightRequest = request;
  const chart = $('#volume-chart');
  try {
    const result = await api('/v1/insights?group_by=' + group, { signal: request.controller.signal });
    if (insightRequest !== request || $('#volume-group').value !== group) return;
    insightData = { ...result, group };
    if (!chart.matches(':hover, :focus-within') || !chart.querySelector('.chart-bucket, .insight-bars')) renderVolume();
  } catch {
    if (insightRequest !== request || $('#volume-group').value !== group) return;
    if (insightData?.group !== group) {
      $('#volume-total').textContent = 'Chart unavailable';
      chart.innerHTML = '<p class="chart-empty">Use Refresh to try again.</p>';
    } else {
      $('#volume-value').textContent = 'Could not refresh chart data.';
    }
  } finally {
    if (insightRequest === request) insightRequest = null;
  }
}

function changeInsightGroup() {
  const group = $('#volume-group').value;
  const metric = $('#volume-metric');
  const style = $('#volume-style');
  metric.options[0].disabled = group === 'destination';
  if (metric.options[0].disabled && metric.value === 'accepted') metric.value = 'deliveries';
  style.disabled = group !== 'time';
  style.value = style.disabled ? 'bar' : timeChartStyle;
  describeChart();
  insightData = null;
  const chart = $('#volume-chart');
  chart.classList.remove('chart-categories');
  chart.replaceChildren();
  $('#volume-value').textContent = '';
  $('#volume-total').textContent = 'Loading chart…';
  refreshInsights();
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
function eventRows(items, empty = 'No events yet. Send a sample event to begin.') { if (!items.length) return `<div class="event-row">${empty}</div>`; return `<div class="table-head"><span>Event</span><span>Type</span><span>Destinations</span><span>Status</span><span></span></div>` + items.map((event) => { const [className, label] = eventStatus(event); const delivered = event.deliveries?.filter((delivery) => delivery.status === 'delivered').length || 0; return `<div class="event-row"><div><div class="event-id">${escapeHtml(event.id)}</div><div class="event-meta">${escapeHtml(event.source_id)} · ${formatDate(event.received_at)}</div></div><span>${escapeHtml(event.event_type)}</span><span>${delivered}/${event.deliveries?.length || 0}</span><span class="pill ${className}">${label}</span><button class="text-btn" data-action="inspect" data-id="${escapeHtml(event.id)}">Inspect →</button></div>`; }).join(''); }
function renderDestinations() { $('#destination-cards').innerHTML = destinations.map((destination) => { const health = destinationHealth.find((item) => item.destination_id === destination.id) || {}; const rate = health.success_rate == null ? 'No traffic' : `${health.success_rate}% success`; return `<div class="card destination-card"><div class="destination-card-head"><div><h3>${escapeHtml(destination.name)}</h3><span class="status-label ${destination.status === 'active' ? 'ok' : 'wait'}">${destination.status === 'active' ? 'Active' : 'Paused'}</span></div><button class="secondary compact" data-action="toggle-destination" data-id="${escapeHtml(destination.id)}" data-status="${escapeHtml(destination.status)}">${destination.status === 'active' ? 'Pause' : 'Resume'}</button></div><code>${escapeHtml(destination.endpoint_url)}</code><div class="health-summary"><strong>${rate}</strong><span>${health.total_deliveries || 0} deliveries · ${health.active || 0} ${destination.status === 'active' ? 'in progress' : 'unfinished'}</span></div><div class="health-bar"><i style="width:${health.success_rate || 0}%"></i></div><div class="destination-metrics"><span>Delivered <b>${health.delivered || 0}</b></span><span>Failed <b>${health.failed || 0}</b></span><span>Concurrency <b>${destination.concurrency_limit}</b></span></div><div class="destination-controls"><select class="mode-select" data-id="${escapeHtml(destination.id)}"><option value="success" ${destination.simulator_mode === 'success' ? 'selected' : ''}>Healthy · 200 OK</option><option value="fail" ${destination.simulator_mode === 'fail' ? 'selected' : ''}>Fail · 503 error</option><option value="slow" ${destination.simulator_mode === 'slow' ? 'selected' : ''}>Slow · 2.5 sec</option></select><button class="text-btn" data-action="test-destination" data-id="${escapeHtml(destination.id)}">Test simulator</button></div></div>`; }).join(''); }
async function refresh() {
  if ($('#view-overview').classList.contains('active')) refreshInsights();
  try {
    const [summary, rawEvents, rawDestinations, rawHealth, rawDeadLetters] = await Promise.all([api('/v1/summary'), api(eventPage), api('/v1/destinations'), api('/v1/destinations/health'), api('/v1/dead-letters')]);
    if (retainedHistory) {
      const latestIds = new Set(rawEvents.map(({ id }) => id));
      details = [...rawEvents, ...details.filter(({ id }) => !latestIds.has(id))];
    } else {
      updateEventPage(rawEvents);
      details = rawEvents;
    }
    destinations = rawDestinations;
    destinationHealth = rawHealth;
    renderStats(summary); renderIncident(summary); renderSettings();
    renderHealth(summary);
    systemSummary = summary;
    renderSystem(); $('#recent-events').innerHTML = eventRows(rawEvents.slice(0, 8)); renderDestinations();
    deadLetters = rawDeadLetters; $('#dead-count').textContent = deadLetters.length; renderDeadLetters();
    $('#last-updated').textContent = `Synced ${new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
    populateFilters();
    renderFilteredEvents();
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
    `<div class="system-card"><span>${label}</span><strong class="${state}">${value}</strong><small>${escapeHtml(source)}</small></div>`).join('');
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
  const grouped = items.reduce((acc, letter) => { acc[letter.reason] = (acc[letter.reason] || 0) + 1; return acc; }, Object.create(null)); $('#dead-summary').innerHTML = Object.entries(grouped).map(([reason, count]) => `<div class="recovery-chip"><b>${count}</b><span>${escapeHtml(reason)}</span></div>`).join('') || '<div class="recovery-chip empty">No unresolved failures</div>'; $('#dead-letters-list').innerHTML = items.length ? items.map((letter) => `<div class="dead-row"><div><code>${escapeHtml(letter.delivery_id)}</code><small>${escapeHtml(letter.destination_id || 'Unknown destination')} · ${formatDate(letter.created_at)}</small></div><span class="bad">${escapeHtml(letter.reason)}</span><button class="secondary compact" data-action="replay-dead" data-id="${escapeHtml(letter.id)}">Replay</button></div>`).join('') : '<div class="event-row">No matching dead letters.</div>'; }
async function replayDead(id) { await api(`/v1/dead-letters/${id}/replay`, { method: 'POST' }); showToast('Dead letter replay queued'); await refresh(); }
async function replayVisibleDead() {
  const ids = [...document.querySelectorAll('.dead-row button')].map(button => button.dataset.id);
  if (!ids.length) return showToast('No dead letters to replay');
  const button = $('#replay-all-dead');
  button.disabled = true;
  let queued = 0;
  try {
    for (const id of ids) {
      try {
        await api(`/v1/dead-letters/${id}/replay`, { method: 'POST' });
        queued++;
      } catch {
        // A stale or unavailable entry should not prevent the rest from running.
      }
    }
    showToast(`${queued} of ${ids.length} queued for replay${queued < ids.length ? '. Check remaining failures.' : ''}`);
    await refresh();
  } finally {
    button.disabled = false;
  }
}
function populateFilters() {
  for (const [selector, key, label] of [
    ['#source-filter', 'source_id', 'All sources'],
    ['#type-filter', 'event_type', 'All event types'],
  ]) {
    const select = $(selector);
    const current = select.value;
    const values = [...new Set(details.map((event) => event[key]))];
    select.replaceChildren(new Option(label, ''), ...values.map((value) => new Option(value, value)));
    select.value = values.includes(current) ? current : '';
  }
}

function updateEventPage(items) {
  hasMoreEvents = items.length === EVENT_PAGE_SIZE;
  if (items.length) eventCursor = items.at(-1);
}

function renderFilteredEvents() {
  const query = $('#event-search').value.trim().toLowerCase();
  const source = $('#source-filter').value;
  const type = $('#type-filter').value;
  const items = details.filter((event) =>
    (!query || event.id.toLowerCase().includes(query) || event.provider_event_id.toLowerCase().includes(query)) &&
    (!source || event.source_id === source) && (!type || event.event_type === type));
  const empty = query || source || type ? 'No loaded events match these filters.' : undefined;
  $('#all-events').innerHTML = eventRows(items, empty);
  const button = $('#load-more-events');
  button.disabled = loadingEvents || !hasMoreEvents;
  button.textContent = loadingEvents ? 'Loading…' : hasMoreEvents ? 'Load more events' : 'All events loaded';
}

async function loadMoreEvents() {
  if (!eventCursor || !hasMoreEvents || loadingEvents) return;
  retainedHistory = true;
  loadingEvents = true;
  renderFilteredEvents();
  try {
    const cursor = new URLSearchParams({ before: eventCursor.received_at, before_id: eventCursor.id });
    const next = await api(eventPage + '&' + cursor);
    updateEventPage(next);
    const loaded = new Set(details.map(({ id }) => id));
    details = [...details, ...next.filter(({ id }) => !loaded.has(id))];
    populateFilters();
  } catch (error) {
    showToast('Could not load more events: ' + error.message);
  } finally {
    loadingEvents = false;
    renderFilteredEvents();
  }
}
async function send() { await api('/v1/events', { method: 'POST', body: JSON.stringify({ source_id: 'checkout-web', provider_event_id: `demo-${Date.now()}`, event_type: 'order.paid', payload: { order_id: `ord_${Math.random().toString(36).slice(2, 8)}`, amount: 12900, currency: 'usd' } }) }); showToast('Event accepted'); refresh(); }
async function openEvent(id) { const event = await api(`/v1/events/${id}`); const destinationName = (id) => destinations.find((item) => item.id === id)?.name ?? id; const deliveriesById = new Map(event.deliveries.map((delivery) => [delivery.id, delivery])); const attempts = [...event.attempts].sort((a, b) => new Date(a.started_at) - new Date(b.started_at)); const attemptRows = attempts.length ? attempts.map((attempt) => `<div class="timeline-row"><span class="timeline-dot ${attempt.outcome === 'delivered' ? 'ok' : attempt.outcome === 'failed' ? 'bad' : 'wait'}"></span><div><b>${escapeHtml(destinationName(deliveriesById.get(attempt.delivery_id)?.destination_id))} · Attempt ${attempt.attempt_number}</b><small>${escapeHtml(attempt.outcome || 'processed')}${attempt.response_code ? ` · HTTP ${attempt.response_code}` : ''}${attempt.error_code ? ` · ${escapeHtml(attempt.error_code)}` : ''}</small>${attempt.response_body_excerpt ? `<details class="attempt-response"><summary>Response excerpt</summary><pre class="payload">${escapeHtml(attempt.response_body_excerpt)}</pre></details>` : ""}</div><time>${formatDate(attempt.started_at)}</time></div>`).join('') : '<div class="empty-detail">No delivery attempts recorded yet.</div>'; const deliveryRows = event.deliveries.map((delivery) => `<div class="attempt"><div class="attempt-head"><b>${escapeHtml(destinationName(delivery.destination_id))}</b><span class="pill ${delivery.status === 'delivered' ? 'ok' : delivery.status === 'failed' ? 'bad' : 'wait'}">${escapeHtml(delivery.status)}</span></div><small>${delivery.attempt_count} attempts${delivery.last_response_code ? ` · HTTP ${delivery.last_response_code}` : ''}</small>${delivery.last_error ? `<p class="error-copy">${escapeHtml(delivery.last_error)}</p>` : ''}</div>`).join(''); $('#detail').innerHTML = `<p class="eyebrow">EVENT DETAIL</p><h2>${escapeHtml(event.event_type)}</h2><p class="event-meta">${escapeHtml(event.id)} · ${formatDate(event.received_at)} · ${escapeHtml(event.source_id)}</p><div class="detail-actions"><button class="secondary" data-action="copy-id" data-id="${escapeHtml(event.id)}">Copy event ID</button><button class="primary compact" data-action="replay" data-id="${escapeHtml(event.id)}" ${event.deliveries.some(d => ['failed', 'retrying'].includes(d.status)) ? '' : 'disabled'}>Replay failed or retrying</button></div><p class="eyebrow section-label">DELIVERIES</p>${deliveryRows}<p class="eyebrow section-label">ATTEMPT TIMELINE</p><div class="timeline">${attemptRows}</div><p class="eyebrow section-label">PAYLOAD</p><pre class="payload">${escapeHtml(JSON.stringify(event.payload, null, 2))}</pre>`; $('#drawer').classList.add('open'); }
async function copyValue(value) { await navigator.clipboard.writeText(value); showToast('Copied to clipboard'); }
async function replay(id) {
  const result = await api(`/v1/events/${id}/replay`, { method: 'POST' });
  const count = Number(result.replayed_deliveries);
  showToast(count ? `${count} ${count === 1 ? 'delivery' : 'deliveries'} queued for replay` : 'No failed or retrying deliveries');
  await refresh();
  await openEvent(id);
}
async function setMode(id, mode) { await api(`/v1/simulator/${id}/mode`, { method: 'POST', body: JSON.stringify({ mode }) }); showToast('Receiver behavior updated'); refresh(); }
async function toggleDestination(id, status) { await api(`/v1/destinations/${id}`, { method: 'PATCH', body: JSON.stringify({ status: status === 'active' ? 'paused' : 'active' }) }); showToast(status === 'active' ? 'Destination paused' : 'Destination resumed'); refresh(); }
async function testDestination(id) { try { await api(`/simulate/${id}`, { method: 'POST' }); showToast('Simulator responded successfully'); } catch (error) { showToast(`Simulator test failed: ${error.message}`); } }
function showView(view) { document.querySelectorAll('.view').forEach((item) => item.classList.remove('active')); $(`#view-${view}`).classList.add('active'); document.querySelectorAll('.nav').forEach((item) => item.classList.toggle('active', item.dataset.view === view)); $('#page-title').textContent = view === 'dead-letters' ? 'Dead letters' : view === 'system' ? 'System health' : view === 'settings' ? 'Settings' : view[0].toUpperCase() + view.slice(1);
  if (view === 'overview') refreshInsights();
}
const dashboardActions = {
  inspect: ({ id }) => openEvent(id),
  'toggle-destination': ({ id, status }) => toggleDestination(id, status),
  'test-destination': ({ id }) => testDestination(id),
  'replay-dead': ({ id }) => replayDead(id),
  'copy-id': ({ id }) => copyValue(id),
  replay: ({ id }) => replay(id),
};

document.addEventListener('click', async (event) => {
  const button = event.target.closest('button[data-action]');
  if (!button) return;
  try {
    await dashboardActions[button.dataset.action](button.dataset);
  } catch (error) {
    showToast(error.message);
  }
});
$('#destination-cards').addEventListener('change', async (event) => {
  if (!event.target.matches('.mode-select')) return;
  try {
    await setMode(event.target.dataset.id, event.target.value);
  } catch (error) {
    showToast(error.message);
    refresh();
  }
});
$('#sign-out').onclick = signOut;

document.querySelectorAll('.nav').forEach((item) => item.addEventListener('click', (event) => { event.preventDefault(); showView(item.dataset.view); })); document.querySelectorAll('[data-view="events"]').forEach((item) => item.addEventListener('click', () => showView('events'))); $('#send').onclick = send; $('#send-events').onclick = send; $('#manual-refresh').onclick = refresh; $('#load-more-events').onclick = loadMoreEvents; $('#system-refresh').onclick = runSystemRefresh; $('#volume-group').onchange = changeInsightGroup; $('#volume-metric').onchange = () => { describeChart(); renderVolume(); }; $('#volume-style').onchange = () => { timeChartStyle = $('#volume-style').value; renderVolume(); }; describeChart(); $('#replay-all-dead').onclick = replayVisibleDead; $('#clear-dead-filters').onclick = () => { $('#dead-search').value = ''; renderDeadLetters(); }; $('#dead-search').addEventListener('input', renderDeadLetters); $('#close-drawer').onclick = () => $('#drawer').classList.remove('open'); $('#clear-filters').onclick = () => {
  for (const id of ['event-search', 'source-filter', 'type-filter']) $('#' + id).value = '';
  renderFilteredEvents();
};
for (const id of ['event-search', 'source-filter', 'type-filter']) {
  $('#' + id).addEventListener('input', renderFilteredEvents);
}
window.addEventListener('hashchange', () => { const target = location.hash.slice(1); if (['overview','events','destinations','dead-letters','system','settings'].includes(target)) showView(target); }); const initialView = location.hash.slice(1); if (['overview','events','destinations','dead-letters','system','settings'].includes(initialView)) showView(initialView); refresh(); runSystemRefresh(); setInterval(refresh, 5000);
