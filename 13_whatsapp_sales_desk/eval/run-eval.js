// Scores the rules on hand-written messages. Run: node eval/run-eval.js
const { readFileSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const here = (f) => path.join(__dirname, f);
const ctx = vm.createContext({});
for (const f of ['score-lead', 'route-lead']) vm.runInContext(readFileSync(here(`../logic/${f}.js`), 'utf8').replace(/\nif \(typeof module[^\n]*\n?$/, '\n'), ctx);
const routeLead = vm.runInContext('routeLead', ctx);
const now = Date.parse('2026-12-24T09:00:00Z');
const settings = { company: 'Sample', reply_window_hours: 23, merge_days: 7 };

// messages.json was used to improve the rules. messages-fresh.json was written afterwards and
// scored once, so it is the fairer number.
const report = {};
for (const [name, file] of [['used to improve the rules', 'messages.json'], ['fresh messages', 'messages-fresh.json']]) {
  const cases = JSON.parse(readFileSync(here(file), 'utf8')), misses = [], tally = {};
  const mark = (k, ok) => { tally[k] ??= [0, 0]; tally[k][1] += 1; if (ok) tally[k][0] += 1; };
  for (const { text, want } of cases) {
    const r = routeLead({ text, type: 'text', wa_id: '971500000001', phone_number_id: '1', name: 'Test', timestamp: String(now / 1000) }, {}, settings, now);
    const got = { route: r.route, product: r.row.product || null, quantity: r.row.quantity || null, city: r.row.city || null, tier: r.row.tier };
    const wrong = Object.keys(want).filter((k) => got[k] !== want[k]);
    for (const k of Object.keys(want)) mark(k, got[k] === want[k]);
    mark('fully right', wrong.length === 0);
    if (wrong.length) misses.push({ text, wrong: Object.fromEntries(wrong.map((k) => [k, { want: want[k], got: got[k] }])) });
  }
  report[name] = { messages: cases.length, right: tally, misses };
  console.log(`\n${name} (${cases.length})`);
  for (const [k, [a, b]] of Object.entries(tally)) console.log(`  ${k.padEnd(12)} ${a} of ${b}`);
  for (const m of misses) console.log(`  - ${m.text}\n      ${JSON.stringify(m.wrong)}`);
}
writeFileSync(here('../outputs/eval.json'), `${JSON.stringify(report, null, 2)}\n`);
