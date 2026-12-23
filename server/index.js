import express from 'express';
import crypto from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import db from './db.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const app = express();
const port = Number(process.env.PORT || 3000);
const now = () => new Date().toISOString();
const id = (prefix) => `${prefix}_${crypto.randomUUID().replaceAll('-', '').slice(0, 12)}`;

app.use(express.json({ limit: '1mb' }));
app.use(express.static(path.join(__dirname, '..', 'public')));

function seedDestinations() {
  const count = db.prepare('SELECT COUNT(*) AS count FROM destinations').get().count;
  if (count) return;
  const insert = db.prepare('INSERT INTO destinations (id, name, url, mode, created_at) VALUES (?, ?, ?, ?, ?)');
  insert.run('dest_orders', 'Order service', '/simulate/orders', 'success', now());
  insert.run('dest_ops', 'Ops mirror', '/simulate/ops', 'fail', now());
}
seedDestinations();

const listDestinations = db.prepare('SELECT * FROM destinations ORDER BY created_at');
const getDestination = db.prepare('SELECT * FROM destinations WHERE id = ?');

app.get('/api/summary', (_req, res) => {
  const summary = db.prepare(`
    SELECT
      (SELECT COUNT(*) FROM events) AS total_events,
      (SELECT COUNT(*) FROM deliveries WHERE status = 'delivered') AS delivered,
      (SELECT COUNT(*) FROM deliveries WHERE status IN ('failed', 'retrying')) AS attention,
      (SELECT COUNT(*) FROM deliveries WHERE status IN ('pending', 'processing')) AS queued
  `).get();
  res.json({ ...summary, destinations: listDestinations.all() });
});

app.get('/api/events', (req, res) => {
  const limit = Math.min(Number(req.query.limit || 60), 200);
  const rows = db.prepare(`
    SELECT e.id, e.source, e.event_type, e.payload, e.received_at,
      COUNT(d.id) AS destination_count,
      SUM(CASE WHEN d.status = 'delivered' THEN 1 ELSE 0 END) AS delivered_count,
      SUM(CASE WHEN d.status IN ('failed', 'retrying') THEN 1 ELSE 0 END) AS failed_count,
      SUM(CASE WHEN d.status IN ('pending', 'processing') THEN 1 ELSE 0 END) AS queued_count
    FROM events e LEFT JOIN deliveries d ON d.event_id = e.id
    GROUP BY e.id ORDER BY e.received_at DESC LIMIT ?
  `).all(limit);
  res.json(rows.map((row) => ({ ...row, payload: JSON.parse(row.payload) })));
});

app.get('/api/events/:eventId', (req, res) => {
  const event = db.prepare('SELECT * FROM events WHERE id = ?').get(req.params.eventId);
  if (!event) return res.status(404).json({ error: 'Event not found' });
  const deliveries = db.prepare(`
    SELECT d.*, dest.name AS destination_name, dest.url AS destination_url
    FROM deliveries d JOIN destinations dest ON dest.id = d.destination_id
    WHERE d.event_id = ? ORDER BY dest.name
  `).all(event.id);
  const attempts = db.prepare(`
    SELECT a.*, dest.name AS destination_name FROM attempts a
    JOIN deliveries d ON d.id = a.delivery_id JOIN destinations dest ON dest.id = d.destination_id
    WHERE d.event_id = ? ORDER BY a.started_at DESC
  `).all(event.id);
  res.json({ ...event, payload: JSON.parse(event.payload), deliveries, attempts });
});

app.get('/api/destinations', (_req, res) => res.json(listDestinations.all()));

app.post('/api/destinations/:destinationId/mode', (req, res) => {
  const { mode } = req.body;
  if (!['success', 'fail', 'slow'].includes(mode)) return res.status(400).json({ error: 'Mode must be success, fail, or slow' });
  const destination = getDestination.get(req.params.destinationId);
  if (!destination) return res.status(404).json({ error: 'Destination not found' });
  db.prepare('UPDATE destinations SET mode = ? WHERE id = ?').run(mode, destination.id);
  if (mode === 'success') {
    db.prepare(`UPDATE deliveries SET status = 'retrying', next_attempt_at = ?, updated_at = ? WHERE destination_id = ? AND status IN ('failed', 'retrying')`).run(now(), now(), destination.id);
  }
  res.json(getDestination.get(destination.id));
});

app.post('/api/events/:eventId/replay', (req, res) => {
  const event = db.prepare('SELECT id FROM events WHERE id = ?').get(req.params.eventId);
  if (!event) return res.status(404).json({ error: 'Event not found' });
  db.prepare(`UPDATE deliveries SET status = 'retrying', next_attempt_at = ?, last_error = NULL, updated_at = ? WHERE event_id = ? AND status != 'delivered'`).run(now(), now(), event.id);
  res.json({ ok: true });
});

app.post('/api/ingest', (req, res) => {
  const eventId = req.header('x-event-id') || id('evt');
  const source = String(req.body?.source || 'sample app');
  const eventType = String(req.body?.type || 'order.updated');
  const payload = req.body?.payload && typeof req.body.payload === 'object' ? req.body.payload : req.body;
  const receivedAt = now();
  const destinations = listDestinations.all();
  const create = db.transaction(() => {
    db.prepare('INSERT INTO events (id, source, event_type, payload, received_at) VALUES (?, ?, ?, ?, ?)').run(eventId, source, eventType, JSON.stringify(payload), receivedAt);
    const insertDelivery = db.prepare('INSERT INTO deliveries (id, event_id, destination_id, status, next_attempt_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)');
    for (const destination of destinations) insertDelivery.run(id('dlv'), eventId, destination.id, 'pending', receivedAt, receivedAt);
  });
  try {
    create();
  } catch (error) {
    if (String(error.message).includes('UNIQUE')) return res.status(200).json({ accepted: true, event_id: eventId, duplicate: true });
    throw error;
  }
  res.status(202).json({ accepted: true, event_id: eventId });
});

app.post('/simulate/:name', async (req, res) => {
  const destination = listDestinations.all().find((item) => item.url.endsWith(req.path));
  if (!destination) return res.status(404).json({ error: 'Simulator not found' });
  if (destination.mode === 'slow') await new Promise((resolve) => setTimeout(resolve, 2500));
  if (destination.mode === 'fail') return res.status(503).json({ ok: false, message: 'Simulator is failing on purpose' });
  res.json({ ok: true, received_at: now() });
});

async function deliver(delivery) {
  const destination = getDestination.get(delivery.destination_id);
  const started = now();
  const attemptNumber = delivery.attempt_count + 1;
  const event = db.prepare('SELECT * FROM events WHERE id = ?').get(delivery.event_id);
  let outcome = 'success';
  let code = 200;
  let body = '';
  let error = null;
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3000);
    const response = await fetch(`http://127.0.0.1:${port}${destination.url}`, { method: 'POST', headers: { 'content-type': 'application/json', 'x-event-id': event.id }, body: event.payload, signal: controller.signal });
    clearTimeout(timeout);
    code = response.status;
    body = await response.text();
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
  } catch (caught) {
    outcome = 'failure';
    error = caught.name === 'AbortError' ? 'Timed out after 3 seconds' : caught.message;
  }
  const finished = now();
  const exhausted = outcome === 'failure' && attemptNumber >= 5;
  const nextDelay = Math.min(60000, 1000 * (2 ** Math.min(attemptNumber - 1, 6)));
  db.transaction(() => {
    db.prepare('INSERT INTO attempts (id, delivery_id, attempt_number, started_at, finished_at, outcome, response_code, response_body, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)').run(id('att'), delivery.id, attemptNumber, started, finished, outcome, code, body.slice(0, 500), error);
    db.prepare(`UPDATE deliveries SET status = ?, attempt_count = ?, next_attempt_at = ?, last_response_code = ?, last_error = ?, updated_at = ? WHERE id = ?`).run(outcome === 'success' ? 'delivered' : exhausted ? 'failed' : 'retrying', attemptNumber, outcome === 'success' || exhausted ? finished : new Date(Date.now() + nextDelay).toISOString(), code, error, finished, delivery.id);
  })();
}

let workerBusy = false;
async function processDue() {
  if (workerBusy) return;
  workerBusy = true;
  try {
    const due = db.prepare(`SELECT * FROM deliveries WHERE status IN ('pending', 'retrying') AND next_attempt_at <= ? ORDER BY next_attempt_at LIMIT 8`).all(now());
    await Promise.all(due.map((delivery) => deliver(delivery)));
  } finally {
    workerBusy = false;
  }
}
setInterval(processDue, 500);

app.get('*', (_req, res) => res.sendFile(path.join(__dirname, '..', 'public', 'index.html')));
app.listen(port, () => console.log(`Relay listening on http://localhost:${port}`));

export { app, processDue };
