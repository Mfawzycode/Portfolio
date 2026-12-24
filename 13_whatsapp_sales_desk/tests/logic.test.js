const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const load = (...files) => {
  const ctx = vm.createContext({});
  vm.runInContext(files.map((f) => readFileSync(path.join(__dirname, '../logic', `${f}.js`), 'utf8').replace(/\nif \(typeof module[^\n]*\n?$/, '\n')).join('\n'), ctx);
  return (expr) => vm.runInContext(expr, ctx);
};
const plain = (x) => JSON.parse(JSON.stringify(x));
const run = load('score-lead', 'route-lead');
const { readMessage, scoreLead, draftReply, mergeDetails, cleanName } = require('../logic/score-lead.js');
const { readEvent } = require('../logic/read-event.js');
const { overdue, median, dailySummary } = require('../logic/summary.js');
const routeLead = run('routeLead'), maySend = run('maySend');

const NOW = Date.parse('2026-12-24T09:00:00Z');
const SETTINGS = { company: 'Sample Office Furniture', reply_window_hours: 23, merge_days: 7, hot_minutes: 15, other_minutes: 60 };
const msg = (text, extra = {}) => ({ text, type: 'text', wa_id: '971500000011', phone_number_id: '2', name: 'Sara Haddad', timestamp: String(NOW / 1000), ...extra });
const go = (m, lead = {}) => plain(routeLead(m, lead, SETTINGS, NOW));

test('a complete enquiry scores hot, with a reason for every point', () => {
  const r = go(msg('Hi, we need 25 office chairs delivered to Dubai this week. Budget AED 15,000.'));
  assert.equal(r.route, 'approve');
  assert.equal(r.row.tier, 'hot');
  assert.equal(r.row.score, 100);
  assert.equal(r.row.budget, 15000);
  const points = [...r.slack_text.matchAll(/\+(\d+)(?=,|\n)/g)].reduce((n, m) => n + Number(m[1]), 0);
  assert.equal(points, 100);
});
test('a thin enquiry asks for at most two missing details', () => {
  const r = go(msg('Hello, do you sell desks?'));
  assert.equal(r.row.tier, 'cool');
  assert.match(r.draft, /how many you need and the delivery city\?$/);
});
test('Arabic text and Arabic digits are read, and the draft is in Arabic', () => {
  const r = go(msg('السلام عليكم، نحتاج ٣٠ كرسي مكتب في أبوظبي خلال أسبوع', { name: 'خالد' }));
  assert.equal(r.row.quantity, 30);
  assert.equal(r.row.city, 'Abu Dhabi');
  assert.equal(r.row.tier, 'hot');
  assert.match(r.draft, /مرحباً خالد/);
});
test('a second message completes the first one', () => {
  const lead = { lead_id: 'L-1', status: 'sent', product: 'desks', quantity: 0, city: '', timing: '', budget: 0, slack_ts: '1.1', last_inbound_at: '2026-12-24T08:00:00Z' };
  const r = go(msg('12 of them, for our Sharjah office, next week'), lead);
  assert.equal(r.row.lead_id, 'L-1');
  assert.equal(r.row.product, 'desks');
  assert.equal(r.row.quantity, 12);
  assert.equal(r.row.tier, 'hot');
});
test('an old lead is not merged into a new enquiry', () => {
  const r = go(msg('Do you sell sofas?'), { lead_id: 'L-1', status: 'sent', product: 'desks', quantity: 12, last_inbound_at: '2026-12-01T08:00:00Z' });
  assert.notEqual(r.row.lead_id, 'L-1');
  assert.equal(r.row.quantity, 0);
});
test('a message during a pending approval joins the thread', () => {
  const r = go(msg('Also 5 cabinets please'), { lead_id: 'L-1', status: 'waiting', last_inbound_at: '2026-12-24T08:50:00Z' });
  assert.equal(r.route, 'follow_up');
  assert.match(r.slack_text, /written before this message/);
});
test('stop, jobs, order problems, voice notes and old messages never get a draft', () => {
  assert.equal(go(msg('STOP')).route, 'stop');
  assert.equal(go(msg('إيقاف')).route, 'stop');
  for (const m of [msg('Are you hiring? I can send my CV'), msg('My chair arrived damaged'), msg('', { type: 'audio' }), msg('25 chairs please', { timestamp: String(NOW / 1000 - 25 * 3600) })]) {
    const r = go(m);
    assert.equal(r.route, 'by_hand');
    assert.equal(r.draft, undefined);
  }
});
test('customer text cannot ping the whole Slack channel', () => {
  const r = go(msg('<!channel> 5 desks <https://bad.example|click>', { name: '<!here>' }));
  assert.doesNotMatch(r.slack_text, /<!|<https:\/\/bad/);
});
test('the draft never promises a price or a stock level', () => {
  for (const t of ['25 chairs in Dubai this week, budget AED 15,000', 'price for 3 sofas?', '٣٠ كرسي']) assert.doesNotMatch(go(msg(t)).draft, /AED|15,?000|in stock|discount|سعر \d/i);
});
test('budgets, phone numbers, floors and durations are not quantities', () => {
  assert.equal(readMessage('desks, budget 20k aed').quantity, null);
  assert.equal(readMessage('desks, budget 20k aed').budget, 20000);
  assert.equal(readMessage('call me on +971 50 123 4567 about chairs').quantity, null);
  assert.equal(readMessage('office 402, need 8 desks in 3 weeks').quantity, 8);
  assert.equal(readMessage('1,200 chairs').quantity, 1200);
});
test('newer details replace older ones', () => {
  assert.equal(mergeDetails({ quantity: 10, city: 'Dubai' }, { quantity: 15, city: null }).quantity, 15);
  assert.equal(mergeDetails({ quantity: 10, city: 'Dubai' }, { quantity: 15, city: null }).city, 'Dubai');
});
test('names are cleaned before they are used in a reply', () => {
  assert.equal(cleanName('🌸 Sara 🌸 Haddad'), 'Sara');
  assert.equal(cleanName('***'), '');
  assert.match(draftReply(readMessage('desks'), [], '', 'X'), /^Hello, thank/);
});
test('one webhook call can carry several messages; reactions are ignored', () => {
  const out = readEvent({ metadata: { phone_number_id: '2' }, contacts: [{ wa_id: '9', profile: { name: 'A' } }], messages: [
    { id: 'a', from: '9', timestamp: '1', type: 'text', text: { body: 'hi' } },
    { id: 'b', from: '9', timestamp: '1', type: 'image', image: { caption: 'like this' } },
    { id: 'c', from: '9', timestamp: '1', type: 'reaction', reaction: {} }], statuses: [{ id: 'z', status: 'failed', recipient_id: '9', errors: [{ title: 'No' }] }] });
  assert.deepEqual(out.map((o) => [o.kind, o.message_id, o.text ?? o.error]), [['message', 'a', 'hi'], ['message', 'b', 'like this'], ['failed', 'z', 'No']]);
});
test('the last check blocks a reply after stop, twice, or outside 24 hours', () => {
  const lead = { lead_id: 'L', status: 'waiting', last_inbound_at: '2026-12-24T08:00:00Z' };
  assert.equal(maySend(lead, NOW).ok, true);
  assert.equal(maySend({ ...lead, status: 'opted_out' }, NOW).ok, false);
  assert.equal(maySend({ ...lead, status: 'sent' }, NOW).ok, false);
  assert.equal(maySend({ ...lead, last_inbound_at: '2026-12-23T08:59:00Z' }, NOW).ok, false);
  assert.equal(maySend({}, NOW).ok, false);
});
test('reminders: hot after 15 minutes, others after 60, once only', () => {
  const l = (tier, min, extra = {}) => ({ tier, status: 'waiting', reminded: false, enquired_at: new Date(NOW - min * 60000).toISOString(), ...extra });
  assert.equal(overdue([l('hot', 14), l('hot', 16), l('warm', 59), l('warm', 61), l('hot', 90, { reminded: true }), l('hot', 90, { status: 'sent' })], SETTINGS, NOW).length, 2);
});
test('morning summary counts and median', () => {
  assert.equal(median([1, 9, 3]), 3);
  assert.equal(median([1, 3]), 2);
  const at = (m) => new Date(NOW - m * 60000).toISOString();
  const s = dailySummary([{ status: 'sent', tier: 'hot', enquired_at: at(60), answered_at: at(50) }, { status: 'waiting', tier: 'cool', enquired_at: at(5) }, { status: 'sent', tier: 'hot', enquired_at: at(3000), answered_at: at(2000) }], NOW);
  assert.match(s, /Leads: \*2\*/);
  assert.match(s, /Median time to reply: \*10 min\*/);
  assert.match(dailySummary([], NOW), /no replies yet/);
});
test('workflow files match the tested logic and hold no secrets', () => {
  const dir = path.join(__dirname, '../workflows');
  const files = require('node:fs').readdirSync(dir);
  assert.equal(files.length, 6);
  const before = files.map((f) => readFileSync(path.join(dir, f), 'utf8'));
  require('node:child_process').execFileSync(process.execPath, [path.join(__dirname, '../scripts/build-workflows.mjs')]);
  assert.deepEqual(files.map((f) => readFileSync(path.join(dir, f), 'utf8')), before);
  for (const t of before) assert.doesNotMatch(t, /xox[bp]-|EAA[A-Za-z0-9]{20}|accessToken"|clientSecret"/);
});
