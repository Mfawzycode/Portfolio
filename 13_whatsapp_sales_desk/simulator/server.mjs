// A local stand-in for the WhatsApp Cloud API and the Slack API. Nothing leaves your computer.
// n8n's own WhatsApp and Slack nodes talk to it because docker-compose points
// graph.facebook.com and slack.com at this container, inside the demo network only.
import http from 'node:http';
import https from 'node:https';
import { createHmac, randomBytes } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';

const APP_ID = '100000000000001', PHONE_ID = '200000000000002';
const APP_SECRET = 'demo-app-secret', SLACK_SECRET = 'demo-signing-secret';
const WA_TOKEN = 'demo-whatsapp-token', SLACK_TOKEN = 'xoxb-demo-slack-token';
const N8N = process.env.N8N_URL ?? 'http://n8n:5678';
const USERS = { U0DEMO01: { name: 'layla', real: 'Layla (sales)' }, U0DEMO02: { name: 'omar', real: 'Omar (warehouse)' } };

const state = { subscription: null, whatsapp: [], slack: [], calls: [], failNext: null };
// Meta remembers the webhook between restarts, so the simulator does too.
const SAVED = '/data/subscription.json';
if (existsSync(SAVED)) state.subscription = JSON.parse(readFileSync(SAVED, 'utf8'));
const remember = (sub) => { state.subscription = sub; writeFileSync(SAVED, JSON.stringify(sub)); };
const sign = (secret, body) => createHmac('sha256', secret).update(body).digest('hex');
let lastTs = 0;
const slackTs = () => { lastTs = Math.max(lastTs + 10, Date.now() * 1000); return `${Math.floor(lastTs / 1e6)}.${String(lastTs % 1e6).padStart(6, '0').slice(0, 5)}0`; };

function parse(req, raw) {
  const type = req.headers['content-type'] ?? '';
  if (!raw) return {};
  if (type.includes('json')) return JSON.parse(raw);
  if (type.includes('urlencoded')) return Object.fromEntries(new URLSearchParams(raw));
  try { return JSON.parse(raw); } catch { return Object.fromEntries(new URLSearchParams(raw)); }
}
const read = (req) => new Promise((ok) => { const c = []; req.on('data', (d) => c.push(d)); req.on('end', () => ok(Buffer.concat(c).toString())); });
const send = (res, status, body) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
const metaError = (res, status, code, message) => send(res, status, { error: { message, type: 'OAuthException', code } });

async function graph(req, res, path, body) {
  const auth = req.headers.authorization ?? '';
  if (path.endsWith('/oauth/access_token')) {
    if (body.client_id !== APP_ID || body.client_secret !== APP_SECRET) return metaError(res, 400, 1, 'Error validating client secret.');
    return send(res, 200, { access_token: `${APP_ID}|app`, token_type: 'bearer' });
  }
  if (path.endsWith(`/${APP_ID}/subscriptions`)) {
    if (auth !== `Bearer ${APP_ID}|app`) return metaError(res, 401, 190, 'Invalid OAuth access token.');
    if (req.method === 'GET') return send(res, 200, { data: state.subscription ? [state.subscription] : [] });
    if (req.method === 'DELETE') { remember(null); return send(res, 200, { success: true }); }
    const challenge = randomBytes(6).toString('hex');
    const q = new URLSearchParams({ 'hub.mode': 'subscribe', 'hub.challenge': challenge, 'hub.verify_token': body.verify_token });
    const answer = await fetch(`${body.callback_url}?${q}`).then((r) => r.text()).catch((e) => String(e));
    if (answer !== challenge) return metaError(res, 400, 2200, 'Callback verification failed.');
    const fields = typeof body.fields === 'string' ? JSON.parse(body.fields) : body.fields;
    remember({ object: body.object, callback_url: body.callback_url, active: true, fields: fields.map((name) => ({ name, version: 'v19.0' })) });
    return send(res, 200, { success: true });
  }
  if (req.method === 'POST' && path.endsWith(`/${PHONE_ID}/messages`)) {
    if (auth !== `Bearer ${WA_TOKEN}`) return metaError(res, 401, 190, 'Invalid OAuth access token.');
    if (state.failNext === 'token') { state.failNext = null; return metaError(res, 401, 190, 'Error validating access token: Session has expired.'); }
    if (state.failNext === 'busy') { state.failNext = null; return metaError(res, 429, 130429, 'Rate limit hit'); }
    const id = `wamid.OUT${randomBytes(8).toString('hex')}`;
    const undelivered = state.failNext === 'undelivered';
    state.failNext = null;
    state.whatsapp.push({ id, wa_id: String(body.to).replace(/\D/g, ''), from: 'business', text: body.text?.body ?? `[${body.type}]`, at: Date.now(), status: undelivered ? 'failed' : 'delivered' });
    send(res, 200, { messaging_product: 'whatsapp', contacts: [{ input: body.to, wa_id: body.to }], messages: [{ id }] });
    if (undelivered) setTimeout(() => webhook({ statuses: [{ id, status: 'failed', timestamp: String(Math.floor(Date.now() / 1000)), recipient_id: String(body.to), errors: [{ code: 131026, title: 'Message undeliverable' }] }] }), 1500);
    return;
  }
  return metaError(res, 404, 100, `The simulator does not know ${req.method} ${path}`);
}

function slack(req, res, path, body, query) {
  if (path.startsWith('/actions/')) { // Slack's response_url
    const m = state.slack.find((x) => x.ts === path.split('/').pop());
    if (m) Object.assign(m, { text: body.text, blocks: body.blocks });
    res.writeHead(200); return res.end('ok');
  }
  if (req.headers.authorization !== `Bearer ${SLACK_TOKEN}`) return send(res, 200, { ok: false, error: 'invalid_auth' });
  const method = path.replace('/api/', '');
  if (method === 'chat.postMessage') {
    if (state.failNext === 'slack') { state.failNext = null; return send(res, 200, { ok: false, error: 'internal_error' }); }
    if (body.thread_ts && !state.slack.some((m) => m.ts === body.thread_ts)) return send(res, 200, { ok: false, error: 'thread_not_found' });
    const m = { ts: slackTs(), channel: body.channel, text: body.text ?? '', blocks: body.blocks ?? null, thread_ts: body.thread_ts ?? null, broadcast: Boolean(body.reply_broadcast), at: Date.now() };
    state.slack.push(m);
    return send(res, 200, { ok: true, channel: 'C0DEMO01', ts: m.ts, message: { text: m.text, ts: m.ts } });
  }
  if (method === 'chat.postEphemeral') { state.slack.push({ ts: slackTs(), channel: body.channel, text: body.text, only: body.user, thread_ts: null, at: Date.now() }); return send(res, 200, { ok: true }); }
  if (method === 'chat.update') { const m = state.slack.find((x) => x.ts === body.ts); Object.assign(m, { text: body.text, blocks: body.blocks }); return send(res, 200, { ok: true, ts: body.ts }); }
  if (method === 'users.info') { const u = USERS[query.get('user')]; return send(res, 200, u ? { ok: true, user: { id: query.get('user'), name: u.name, profile: { email: `${u.name}@example.com` } } } : { ok: false, error: 'user_not_found' }); }
  if (method === 'users.list') return send(res, 200, { ok: true, members: Object.entries(USERS).map(([id, u]) => ({ id, name: u.name, real_name: u.real })) });
  if (method === 'conversations.list') return send(res, 200, { ok: true, channels: [{ id: 'C0DEMO01', name: 'sales-leads' }] });
  return send(res, 200, { ok: false, error: 'unknown_method' });
}

// Signed the way Meta signs its webhooks.
async function webhook(value, { badSignature = false } = {}) {
  if (!state.subscription) return { status: 0, error: 'n8n has not subscribed to WhatsApp yet' };
  const body = JSON.stringify({ object: 'whatsapp_business_account', entry: [{ id: '300000000000003', changes: [{ field: 'messages', value: { messaging_product: 'whatsapp', metadata: { display_phone_number: '97140000000', phone_number_id: PHONE_ID }, ...value } }] }] });
  const r = await fetch(state.subscription.callback_url, { method: 'POST', headers: { 'content-type': 'application/json', 'x-hub-signature-256': `sha256=${sign(badSignature ? 'wrong' : APP_SECRET, body)}` }, body });
  return { status: r.status };
}

async function control(req, res, path, body) {
  if (path === '/') { res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }); return res.end(readFileSync(new URL('./index.html', import.meta.url))); }
  if (path === '/state') return send(res, 200, { ...state, users: USERS });
  if (path === '/customer') {
    const list = body.messages ?? [body];
    const out = list.map((m) => {
      const at = Date.now() - (m.secondsAgo ?? 0) * 1000, id = m.id ?? `wamid.IN${randomBytes(8).toString('hex')}`, type = m.type ?? 'text';
      if (!state.whatsapp.some((x) => x.id === id)) state.whatsapp.push({ id, wa_id: m.wa_id, from: 'customer', name: m.name, text: m.text ?? `[${type}]`, at });
      return { contact: { profile: { name: m.name }, wa_id: m.wa_id }, message: { from: m.wa_id, id, timestamp: String(Math.floor(at / 1000)), type, ...(type === 'text' ? { text: { body: m.text } } : { [type]: { id: 'media1' } }) } };
    });
    return send(res, 200, { ...(await webhook({ contacts: out.map((o) => o.contact), messages: out.map((o) => o.message) }, body)), ids: out.map((o) => o.message.id) });
  }
  if (path === '/click') {
    const m = state.slack.find((x) => x.ts === body.ts);
    const action = m?.blocks?.flatMap((b) => b.elements ?? []).find((b) => (body.approve ? /approve/ : /decline/).test(b.action_id ?? ''));
    if (!action) return send(res, 404, { error: 'no such button' });
    const payload = { type: 'block_actions', user: { id: body.user, name: USERS[body.user]?.name, username: USERS[body.user]?.name }, channel: { id: 'C0DEMO01', name: 'sales-leads' }, message: { ts: m.ts, thread_ts: m.thread_ts, text: m.text, blocks: m.blocks }, container: { message_ts: m.ts }, actions: [{ type: 'button', action_id: action.action_id, value: action.value, action_ts: String(Date.now() / 1000) }], response_url: `https://hooks.slack.com/actions/${m.ts}` };
    const raw = `payload=${encodeURIComponent(JSON.stringify(payload))}`, t = Math.floor(Date.now() / 1000);
    const r = await fetch(`${N8N}/webhook-waiting-slack`, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded', 'x-slack-request-timestamp': String(t), 'x-slack-signature': `v0=${sign(body.badSignature ? 'wrong' : SLACK_SECRET, `v0:${t}:${raw}`)}` }, body: raw });
    return send(res, 200, { status: r.status });
  }
  if (path === '/fail-next') { state.failNext = body.how; return send(res, 200, { ok: true }); }
  return send(res, 404, { error: 'not found' });
}

const handle = (secure) => async (req, res) => {
  try {
    const url = new URL(req.url, 'http://x'), raw = await read(req), body = parse(req, raw), host = (req.headers.host ?? '').split(':')[0];
    if (!secure) return await control(req, res, url.pathname, body);
    state.calls.push(`${req.method} ${host}${url.pathname}`);
    return host === 'graph.facebook.com' ? await graph(req, res, url.pathname, body) : slack(req, res, url.pathname, body, url.searchParams);
  } catch (e) { console.error(e); if (!res.headersSent) send(res, 500, { error: String(e) }); }
};

https.createServer({ key: readFileSync('/certs/server.key'), cert: readFileSync('/certs/server.crt') }, handle(true)).listen(443);
http.createServer(handle(false)).listen(8088, () => console.log('Simulator: http://localhost:8088'));
