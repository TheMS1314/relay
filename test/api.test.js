import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';

const port = 3101;
const base = `http://127.0.0.1:${port}`;
let server;

test.before(async () => {
  server = spawn(process.execPath, ['server/index.js'], { env: { ...process.env, PORT: String(port) } });
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('server did not start')), 5000);
    server.stdout.on('data', (chunk) => { if (chunk.toString().includes('Relay listening')) { clearTimeout(timer); resolve(); } });
    server.on('error', reject);
  });
});

test.after(() => server?.kill());

test('accepts an event idempotently and records destination outcomes', async () => {
  const eventId = `evt_test_${Date.now()}`;
  const body = { source: 'test', type: 'order.paid', payload: { order_id: 'order_test' } };
  const first = await fetch(`${base}/api/ingest`, { method: 'POST', headers: { 'content-type': 'application/json', 'x-event-id': eventId }, body: JSON.stringify(body) });
  const duplicate = await fetch(`${base}/api/ingest`, { method: 'POST', headers: { 'content-type': 'application/json', 'x-event-id': eventId }, body: JSON.stringify(body) });
  assert.equal(first.status, 202);
  assert.equal((await duplicate.json()).duplicate, true);
  await new Promise((resolve) => setTimeout(resolve, 900));
  const detail = await (await fetch(`${base}/api/events/${eventId}`)).json();
  assert.equal(detail.deliveries.length, 2);
  assert.ok(detail.attempts.some((attempt) => attempt.outcome === 'success'));
  assert.ok(detail.attempts.some((attempt) => attempt.outcome === 'failure'));
});
