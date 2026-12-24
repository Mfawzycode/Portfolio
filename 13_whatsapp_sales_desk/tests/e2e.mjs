// End-to-end test against the running demo (docker compose up). Every step goes through the
// real n8n with its own WhatsApp and Slack nodes; only the two outside services are simulated.
// Run: node tests/e2e.mjs
import assert from 'node:assert/strict';

const SIM = process.env.SIM ?? 'http://localhost:8088';
const post = (p, b) => fetch(SIM + p, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(b) }).then((r) => r.json());
const state = () => fetch(`${SIM}/state`).then((r) => r.json());
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(what, fn, ms = 25000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { const v = fn(await state()); if (v) return v; await sleep(250); }
  throw new Error(`Timed out waiting for: ${what}`);
}
let n = Math.floor(Math.random() * 9e6);
const customer = (name) => ({ wa_id: `97150${String(n++).padStart(7, '0')}`, name });
const buttons = (m) => m.blocks?.some((b) => b.type === 'actions');
const lead = (s, c) => s.slack.filter((m) => !m.thread_ts && m.text.includes(c.wa_id));
const thread = (s, root) => s.slack.filter((m) => m.thread_ts === root.ts);
const replies = (s, c) => s.whatsapp.filter((m) => m.from === 'business' && m.wa_id === c.wa_id);
const HOT = 'Hi, we need 25 office chairs delivered to Dubai this week. Budget AED 15,000.';
async function ask(c, text = HOT, extra = {}) {
  const before = lead(await state(), c).length;
  await post('/customer', { ...c, text, ...extra });
  const root = await until('the lead in Slack', (s) => lead(s, c)[before]);
  const card = await until('the approval buttons', (s) => thread(s, root).find(buttons));
  await sleep(1000); // a person needs at least this long; n8n saves the paused run just after posting
  return { root, card };
}
const inThread = (root, re, ms) => until(String(re), (s) => thread(s, root).find((m) => re.test(m.text)), ms);

const tests = {
  async 'hot lead is approved and answered on WhatsApp'() {
    const c = customer('Sara Haddad'), { root, card } = await ask(c);
    assert.match(root.text, /HOT lead, 100\/100/);
    assert.equal(replies(await state(), c).length, 0, 'nothing may be sent before approval');
    assert.equal((await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true })).status, 200);
    await inThread(root, /Sent on WhatsApp/);
    const s = await state();
    assert.equal(replies(s, c).length, 1);
    assert.match(replies(s, c)[0].text, /^Hello Sara, thank you for contacting Sample Office Furniture/);
    const locked = s.slack.find((m) => m.ts === card.ts);
    assert.ok(!buttons(locked) && JSON.stringify(locked.blocks).includes('U0DEMO01'));
  },
  async 'someone not on the approver list cannot send'() {
    const c = customer('James Lee'), { root, card } = await ask(c);
    await post('/click', { ts: card.ts, user: 'U0DEMO02', approve: true });
    await until('private notice', (s) => s.slack.find((m) => m.only === 'U0DEMO02' && Number(m.ts) > Number(card.ts)));
    await sleep(1500);
    assert.equal(replies(await state(), c).length, 0);
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: false });
    await inThread(root, /No automatic reply/);
    assert.equal(replies(await state(), c).length, 0);
  },
  async 'a forged Slack click is refused'() {
    const c = customer('Mona Aziz'), { card } = await ask(c);
    assert.equal((await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true, badSignature: true })).status, 401);
    await sleep(1500);
    assert.equal(replies(await state(), c).length, 0);
  },
  async 'a forged WhatsApp call is ignored'() {
    const c = customer('Nobody');
    await post('/customer', { ...c, text: HOT, badSignature: true });
    await sleep(4000);
    assert.equal(lead(await state(), c).length, 0);
  },
  async 'the same message delivered twice makes one lead'() {
    const c = customer('Twice'), id = `wamid.DUP${c.wa_id}`;
    await ask(c, HOT, { id });
    await post('/customer', { ...c, text: HOT, id });
    await sleep(4000);
    const s = await state(), roots = lead(s, c);
    assert.equal(roots.length, 1);
    assert.equal(thread(s, roots[0]).length, 1);
  },
  async 'two customers in one webhook call get separate approvals'() {
    const a = customer('Aisha'), b = customer('Bilal');
    await post('/customer', { messages: [{ ...a, text: HOT }, { ...b, text: 'Do you sell desks?' }] });
    for (const c of [a, b]) { const root = await until('lead', (s) => lead(s, c)[0]); await until('buttons', (s) => thread(s, root).find(buttons)); }
  },
  async 'a second message while waiting joins the same thread'() {
    const c = customer('Rania'), { root } = await ask(c);
    await post('/customer', { ...c, text: 'Also 5 cabinets <!channel>' });
    const m = await inThread(root, /written before this message/);
    assert.ok(!m.text.includes('<!channel>'));
    assert.equal(lead(await state(), c).length, 1);
  },
  async 'a short answer completes the earlier lead'() {
    const c = customer('Yousef'), { root, card } = await ask(c, 'Hello, do you sell desks?');
    assert.match(root.text, /COOL lead/);
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true });
    await inThread(root, /Sent on WhatsApp/);
    const second = await ask(c, '12 of them, for our Sharjah office, next week');
    assert.match(second.root.text, /HOT lead/);
    assert.match(second.root.text, /desks/);
  },
  async 'stop during an approval blocks the reply'() {
    const c = customer('Stopper'), { root, card } = await ask(c);
    await post('/customer', { ...c, text: 'STOP' });
    await until('stop notice', (s) => lead(s, c).find((m) => /asked us to stop/.test(m.text)));
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true });
    await inThread(root, /asked us to stop/);
    assert.equal(replies(await state(), c).length, 0);
  },
  async 'Arabic enquiry gets an Arabic reply'() {
    const c = customer('خالد'), { root, card } = await ask(c, 'السلام عليكم، نحتاج ٣٠ كرسي مكتب في أبوظبي خلال أسبوع');
    assert.match(root.text, /HOT lead/);
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true });
    await inThread(root, /Sent on WhatsApp/);
    assert.match(replies(await state(), c)[0].text, /مرحباً خالد/);
  },
  async 'voice notes and order problems go to a person'() {
    for (const extra of [{ type: 'audio', text: '' }, { text: 'One chair arrived broken, I want a refund' }]) {
      const c = customer('Person');
      await post('/customer', { ...c, ...extra });
      const root = await until('hand-over', (s) => lead(s, c)[0]);
      assert.match(root.text, /reply by hand/);
    }
  },
  async 'no answer before the window closes sends nothing'() {
    const c = customer('Late'), { root } = await ask(c, HOT, { secondsAgo: 23 * 3600 - 12 });
    await inThread(root, /Nobody approved this in time/, 100000); // n8n looks for finished waits once a minute
    assert.equal(replies(await state(), c).length, 0);
  },
};
// These two switch the simulator to a failure mode, so they run alone.
const alone = {
  async 'an expired WhatsApp token is reported, not hidden'() {
    const c = customer('Token'), { root, card } = await ask(c);
    await post('/fail-next', { how: 'token' });
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true });
    const m = await inThread(root, /was \*not sent\*/);
    assert.match(m.text, /Authorization failed/);
  },
  async 'a WhatsApp rate limit is reported, not hidden'() {
    const c = customer('Busy'), { root, card } = await ask(c);
    await post('/fail-next', { how: 'busy' });
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true });
    await inThread(root, /was \*not sent\*/);
  },
  async 'a failed run is announced in Slack'() {
    const c = customer('Broken run'), from = (await state()).slack.length;
    await post('/fail-next', { how: 'slack' });
    await post('/customer', { ...c, text: HOT });
    const m = await until('error alert', (s) => s.slack.slice(from).find((x) => /stopped at "Post lead to Slack"/.test(x.text)));
    assert.match(m.text, /Sales desk 2/);
  },
  async 'a reply WhatsApp accepts but cannot deliver is reported'() {
    const c = customer('Undelivered'), { root, card } = await ask(c);
    await post('/fail-next', { how: 'undelivered' });
    await post('/click', { ts: card.ts, user: 'U0DEMO01', approve: true });
    await inThread(root, /could not deliver/);
  },
};

const results = [];
const run = async ([name, fn]) => { try { await fn(); results.push([name, true]); console.log(`ok    ${name}`); } catch (e) { results.push([name, false]); console.log(`FAIL  ${name}\n      ${e.message}`); } };
const only = process.argv[2], pick = (o) => Object.entries(o).filter(([k]) => !only || k.includes(only));
await Promise.all(pick(tests).map(run));
for (const t of pick(alone)) await run(t);
const bad = results.filter(([, ok]) => !ok).length;
console.log(`\n${results.length - bad} of ${results.length} passed`);
process.exit(bad ? 1 : 0);
