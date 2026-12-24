// Writes workflows/*.json for n8n. The rules live in logic/, where they are tested,
// and are copied into the Code nodes here. Run: node scripts/build-workflows.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';

const root = new URL('../', import.meta.url);
const logic = (f) => readFileSync(new URL(`logic/${f}.js`, root), 'utf8').replace(/\nif \(typeof module[^\n]*\n?$/, '\n').trimEnd();
const uuid = (s) => createHash('sha256').update(s).digest('hex').replace(/^(.{8})(.{4})(.{4})(.{4})(.{12}).*/, '$1-$2-$3-$4-$5');

export const ID = { setup: 'salesDesk00Setup', intake: 'salesDesk01Intak', desk: 'salesDesk02Leads', watch: 'salesDesk03Watch', daily: 'salesDesk04Daily', errors: 'salesDesk05Error' };
const CRED = {
  trigger: { whatsAppTriggerApi: { id: 'salesDeskWaTrig1', name: 'WhatsApp trigger' } },
  whatsapp: { whatsAppApi: { id: 'salesDeskWaSend1', name: 'WhatsApp send' } },
  slack: { slackApi: { id: 'salesDeskSlack01', name: 'Slack bot' } },
};

const LEADS = { lead_id: 'string', wa_id: 'string', phone_number_id: 'string', name: 'string', language: 'string', status: 'string', product: 'string', quantity: 'number', city: 'string', timing: 'string', budget: 'number', score: 'number', tier: 'string', last_message: 'string', draft: 'string', slack_ts: 'string', enquired_at: 'string', last_inbound_at: 'string', answered_at: 'string', decided_by: 'string', wa_reply_id: 'string', reminded: 'boolean' };
const SEEN = { message_id: 'string', wa_id: 'string' };

function workflow(id, name, settings = {}) {
  const wf = { id, name, nodes: [], connections: {}, active: false, settings: { executionOrder: 'v1', timezone: 'Asia/Dubai', ...(id === ID.errors ? {} : { errorWorkflow: ID.errors }), ...settings }, pinData: {} };
  const api = {
    wf,
    node(name, type, typeVersion, position, parameters = {}, extra = {}) {
      wf.nodes.push({ id: uuid(id + name), name, type: `n8n-nodes-base.${type}`, typeVersion, position: position.map((p) => p * 1), parameters, ...extra });
      return name;
    },
    link(from, to, output = 0) {
      const main = ((wf.connections[from] ??= { main: [] }).main);
      while (main.length <= output) main.push([]);
      main[output].push({ node: to, type: 'main', index: 0 });
    },
    chain(...names) { names.slice(1).forEach((n, i) => api.link(names[i], n)); },
    note(text, position, width = 300, height = 160, color = 7) {
      wf.nodes.push({ id: uuid(id + text), name: `Note ${wf.nodes.length}`, type: 'n8n-nodes-base.stickyNote', typeVersion: 1, position, parameters: { content: text, width, height, color } });
    },
    code: (name, pos, jsCode, extra) => api.node(name, 'code', 2, pos, { jsCode }, extra),
    slack: (name, pos, text, { thread, broadcast = false } = {}) => api.node(name, 'slack', 2.7, pos, {
      resource: 'message', operation: 'post', select: 'channel', channelId: { __rl: true, mode: 'name', value: "={{ $('Settings').first().json.slack_channel }}" },
      messageType: 'text', text, otherOptions: { includeLinkToWorkflow: false, unfurl_links: false, ...(thread ? { thread_ts: { replyValues: { thread_ts: thread, reply_broadcast: broadcast } } } : {}) },
    }, { credentials: CRED.slack }),
    table: (name, pos, operation, table, { where = [], values, ...rest } = {}, extra) => api.node(name, 'dataTable', 1.1, pos, {
      resource: 'row', operation, dataTableId: { __rl: true, mode: 'name', value: table },
      ...(where.length ? { matchType: 'allConditions', filters: { conditions: where.map(([keyName, keyValue]) => ({ keyName, condition: 'eq', keyValue })) } } : {}),
      ...(values ? { columns: { mappingMode: 'defineBelow', value: values, matchingColumns: [], schema: Object.keys(values).map((c) => ({ id: c, displayName: c, required: false, defaultMatch: false, display: true, type: (table === 'sales_leads' ? LEADS : SEEN)[c], canBeUsedToMatch: true })) } } : {}),
      ...rest, options: {},
    }, extra),
    iff: (name, pos, expr) => api.node(name, 'if', 2.2, pos, { conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict', version: 2 }, combinator: 'and', conditions: [{ id: uuid(name), leftValue: expr, rightValue: '', operator: { type: 'boolean', operation: 'true', singleValue: true } }] }, options: {} }),
    route: (name, pos, expr, keys) => api.node(name, 'switch', 3.2, pos, { rules: { values: keys.map((k) => ({ conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict', version: 2 }, combinator: 'and', conditions: [{ id: uuid(name + k), leftValue: expr, rightValue: k, operator: { type: 'string', operation: 'equals' } }] }, renameOutput: true, outputKey: k })) }, options: {} }),
    settings: (pos, fields) => api.node('Settings', 'set', 3.4, pos, { assignments: { assignments: Object.entries(fields).map(([name, value]) => ({ id: uuid(name), name, value, type: typeof value })) }, options: {} }),
  };
  return api;
}

const CHANNEL = { slack_channel: '#sales-leads' };
const DESK_SETTINGS = { company: 'Sample Office Furniture', ...CHANNEL, approver_ids: '', reply_window_hours: 23, merge_days: 7 };

// ---------------------------------------------------------------- 0 setup
const s = workflow(ID.setup, 'Sales desk 0: create tables');
s.node('Run once', 'manualTrigger', 1, [0, 0]);
for (const [i, [name, cols]] of Object.entries({ sales_leads: LEADS, sales_seen_messages: SEEN }).entries()) {
  s.node(`Create ${name}`, 'dataTable', 1.1, [240 + i * 240, 0], { resource: 'table', operation: 'create', tableName: name, columns: { column: Object.entries(cols).map(([n, type]) => ({ name: n, type })) }, options: { createIfNotExists: true } });
}
s.node('When published', 'n8nTrigger', 1, [0, 180], { events: ['activate', 'init'] });
s.chain('Run once', 'Create sales_leads', 'Create sales_seen_messages');
s.link('When published', 'Create sales_leads');
s.note('## Run this first\nCreates the two data tables the other workflows use. It runs when you publish it or press Execute. Running it again changes nothing.', [-20, -240], 340, 180);

// ---------------------------------------------------------------- 1 intake
const a = workflow(ID.intake, 'Sales desk 1: WhatsApp intake');
a.node('WhatsApp Trigger', 'whatsAppTrigger', 1, [0, 0], { updates: ['messages'], options: { messageStatusUpdates: ['failed'] } }, { webhookId: uuid('wa-trigger'), credentials: CRED.trigger });
a.settings([220, 0], CHANNEL);
a.code('Split messages', [440, 0], `${logic('read-event')}\n\nreturn $('WhatsApp Trigger').all().flatMap((i) => readEvent(i.json)).map((json) => ({ json }));`);
a.route('Message or failure', [660, 0], '={{ $json.kind }}', ['message', 'failed']);
a.table('Skip if already seen', [900, -100], 'rowNotExists', 'sales_seen_messages', { where: [['message_id', '={{ $json.message_id }}']] });
a.table('Remember message', [1120, -100], 'insert', 'sales_seen_messages', { values: { message_id: '={{ $json.message_id }}', wa_id: '={{ $json.wa_id }}' } });
a.node('Hand to lead desk', 'executeWorkflow', 1.2, [1340, -100], { source: 'database', workflowId: { __rl: true, mode: 'id', value: ID.desk }, mode: 'each', workflowInputs: { mappingMode: 'defineBelow', value: { message: "={{ JSON.stringify($('Message or failure').item.json) }}" }, matchingColumns: [], schema: [{ id: 'message', displayName: 'message', required: false, defaultMatch: false, display: true, canBeUsedToMatch: true, type: 'string' }], attemptToConvertTypes: false, convertFieldsToString: true }, options: { waitForSubWorkflow: false } });
a.table('Find failed reply', [900, 140], 'get', 'sales_leads', { where: [['wa_reply_id', '={{ $json.message_id }}']], limit: 1 });
a.table('Mark not delivered', [1120, 140], 'update', 'sales_leads', { where: [['lead_id', '={{ $json.lead_id }}']], values: { status: 'send_failed' } });
a.slack('Tell Slack it failed', [1340, 140], "=:warning: WhatsApp could not deliver the reply to +{{ $json.wa_id }}: {{ $('Message or failure').item.json.error }}. Please contact the customer another way.", { thread: "={{ $json.slack_ts }}", broadcast: true });
a.chain('WhatsApp Trigger', 'Settings', 'Split messages', 'Message or failure', 'Skip if already seen', 'Remember message', 'Hand to lead desk');
a.link('Message or failure', 'Find failed reply', 1);
a.chain('Find failed reply', 'Mark not delivered', 'Tell Slack it failed');
a.note('## WhatsApp in\nn8n checks Meta\'s signature on every call. Meta can send the same message twice, so each message ID is handled once.\n\nOne WhatsApp trigger is allowed per Meta app.', [-20, -260], 420, 200);
a.note('## One run per message\nEach message gets its own run of workflow 2, so one waiting approval never holds up another customer.', [1240, -300], 300, 160);

// ---------------------------------------------------------------- 2 lead desk
const d = workflow(ID.desk, 'Sales desk 2: score, approve, reply', { callerPolicy: 'workflowsFromSameOwner' });
const L = (f) => `={{ $('Score and draft').first().json.${f} }}`;
const thread = "={{ $('Post lead to Slack').first().json.message_timestamp }}";
const byLead = [['lead_id', L('row.lead_id')]];
d.node('One WhatsApp message', 'executeWorkflowTrigger', 1.1, [0, 0], { workflowInputs: { values: [{ name: 'message', type: 'string' }] } });
d.settings([200, 0], DESK_SETTINGS);
d.table('Find latest lead', [400, 0], 'get', 'sales_leads', { where: [['wa_id', "={{ JSON.parse($('One WhatsApp message').first().json.message).wa_id }}"]], limit: 1, orderBy: true, orderByColumn: 'updatedAt', orderByDirection: 'DESC' }, { alwaysOutputData: true });
d.code('Score and draft', [600, 0], `${logic('score-lead')}\n\n${logic('route-lead')}\n\nconst msg = JSON.parse($('One WhatsApp message').first().json.message);\nreturn [{ json: routeLead(msg, $input.first().json, $('Settings').first().json, Date.now()) }];`);
d.route('What next?', [800, 0], '={{ $json.route }}', ['approve', 'follow_up', 'by_hand', 'stop']);

const rowValues = (extra) => ({ ...Object.fromEntries(['lead_id', 'wa_id', 'phone_number_id', 'name', 'language', 'product', 'quantity', 'city', 'timing', 'budget', 'score', 'tier', 'last_message', 'last_inbound_at', 'enquired_at'].map((k) => [k, `={{ $json.row.${k} }}`])), answered_at: '', decided_by: '', wa_reply_id: '', reminded: false, ...extra });
d.table('Save lead', [1060, -240], 'upsert', 'sales_leads', { where: [['lead_id', '={{ $json.row.lead_id }}']], values: rowValues({ status: 'waiting', draft: '={{ $json.draft }}' }) });
d.slack('Post lead to Slack', [1260, -240], L('slack_text'));
d.table('Keep Slack thread', [1460, -240], 'update', 'sales_leads', { where: byLead, values: { slack_ts: "={{ $json.message_timestamp }}" } });
d.node('Ask for approval', 'slack', 2.7, [1660, -240], {
  resource: 'message', operation: 'sendAndWait', select: 'channel', channelId: { __rl: true, mode: 'name', value: "={{ $('Settings').first().json.slack_channel }}" },
  subject: 'Approve WhatsApp reply', message: "=*Reply to send on WhatsApp:*\n{{ $('Score and draft').first().json.draft }}",
  responseType: 'approval', approvalOptions: { values: { approvalType: 'double', approveLabel: 'Send on WhatsApp', disapproveLabel: 'I will reply myself' } },
  captureResponder: true, approvers: "={{ $('Settings').first().json.approver_ids.split(',').map((s) => s.trim()).filter(Boolean) }}",
  unauthorizedReplyText: 'Only the sales approvers can answer this one.', postDecisionBehavior: 'showOutcome',
  options: { appendAttribution: false, limitWaitTime: { values: { limitType: 'atSpecifiedTime', maxDateAndTime: L('window_ends') } }, thread_ts: { replyValues: { thread_ts: thread, reply_broadcast: false } } },
}, { credentials: CRED.slack, webhookId: uuid('approval') });
d.route('Decision', [1860, -240], "={{ $json.data?.approved === true ? 'send' : $json.data?.approved === false ? 'declined' : 'expired' }}", ['send', 'declined', 'expired']);

d.table('Read lead again', [2100, -420], 'get', 'sales_leads', { where: byLead, limit: 1 }, { alwaysOutputData: true });
d.code('Still fine to send?', [2300, -420], `${logic('route-lead')}\n\nreturn [{ json: maySend($input.first().json, Date.now()) }];`);
d.iff('Send it?', [2500, -420], '={{ $json.ok }}');
d.node('Send WhatsApp reply', 'whatsApp', 1.1, [2720, -520], { resource: 'message', operation: 'send', phoneNumberId: L('row.phone_number_id'), recipientPhoneNumber: L('row.wa_id'), messageType: 'text', textBody: L('draft'), additionalFields: {} }, { credentials: CRED.whatsapp, onError: 'continueRegularOutput' });
d.iff('WhatsApp accepted it?', [2920, -520], '={{ Boolean($json.messages?.[0]?.id) }}');
d.table('Mark sent', [3140, -620], 'update', 'sales_leads', { where: byLead, values: { status: 'sent', answered_at: '={{ $now.toUTC().toISO() }}', decided_by: "={{ $('Decision').first().json.data.responder.name || $('Decision').first().json.data.responder.id }}", wa_reply_id: '={{ $json.messages[0].id }}' } });
d.slack('Confirm in thread', [3340, -620], '=:white_check_mark: Sent on WhatsApp.', { thread });
d.table('Mark not sent', [3140, -420], 'update', 'sales_leads', { where: byLead, values: { status: 'send_failed' } });
d.slack('Warn: not sent', [3340, -420], "=:warning: The reply was *not sent*. WhatsApp said: {{ String($('Send WhatsApp reply').first().json.error?.message ?? $('Send WhatsApp reply').first().json.error ?? 'no reason given').slice(0, 300) }}", { thread, broadcast: true });
d.slack('Explain why not', [2720, -320], '=:no_entry: Approved, but *not sent*: {{ $json.reason }}.', { thread });
d.table('Mark declined', [2100, -200], 'update', 'sales_leads', { where: byLead, values: { status: 'declined', decided_by: '={{ $json.data.responder.name || $json.data.responder.id }}' } });
d.slack('Hand to a person', [2300, -200], `=:pencil2: No automatic reply. <https://wa.me/{{ $('Score and draft').first().json.row.wa_id }}|Open the chat> to answer.`, { thread });
d.table('Is it still waiting?', [2100, -40], 'get', 'sales_leads', { where: [...byLead, ['status', 'waiting']], limit: 1 });
d.table('Mark expired', [2300, -40], 'update', 'sales_leads', { where: byLead, values: { status: 'expired' } });
d.slack('Warn: window closing', [2500, -40], '=:hourglass: Nobody approved this in time, so nothing was sent. After 24 hours WhatsApp only allows an approved template.', { thread, broadcast: true });

d.table('Note new message', [1060, 60], 'update', 'sales_leads', { where: byLead, values: { last_inbound_at: L('row.last_inbound_at'), last_message: L('row.last_message') } });
d.slack('Add to thread', [1260, 60], L('slack_text'), { thread: '={{ $json.slack_ts }}' });
d.table('Save for a person', [1060, 240], 'upsert', 'sales_leads', { where: [['lead_id', '={{ $json.row.lead_id }}']], values: rowValues({ status: 'by_hand', draft: '' }) });
d.slack('Ask a person to reply', [1260, 240], L('slack_text'));
d.table('Mark opted out', [1060, 420], 'upsert', 'sales_leads', { where: [['lead_id', '={{ $json.row.lead_id }}']], values: rowValues({ status: 'opted_out', draft: '' }) });
d.slack('Tell the team', [1260, 420], L('slack_text'));

d.chain('One WhatsApp message', 'Settings', 'Find latest lead', 'Score and draft', 'What next?');
d.chain('What next?', 'Save lead', 'Post lead to Slack', 'Keep Slack thread', 'Ask for approval', 'Decision', 'Read lead again', 'Still fine to send?', 'Send it?', 'Send WhatsApp reply', 'WhatsApp accepted it?', 'Mark sent', 'Confirm in thread');
d.link('What next?', 'Note new message', 1); d.link('Note new message', 'Add to thread');
d.link('What next?', 'Save for a person', 2); d.link('Save for a person', 'Ask a person to reply');
d.link('What next?', 'Mark opted out', 3); d.link('Mark opted out', 'Tell the team');
d.link('Decision', 'Mark declined', 1); d.link('Mark declined', 'Hand to a person');
d.link('Decision', 'Is it still waiting?', 2); d.chain('Is it still waiting?', 'Mark expired', 'Warn: window closing');
d.link('Send it?', 'Explain why not', 1);
d.link('WhatsApp accepted it?', 'Mark not sent', 1); d.link('Mark not sent', 'Warn: not sent');
d.note('## Change these\n**Settings** holds the company name, the Slack channel and who may approve (Slack member IDs, separated by commas; empty means anyone in the channel).', [130, -260], 300, 200, 4);
d.note('## A person decides\nThe run pauses here until someone presses a button in Slack. Without an answer it stops an hour before WhatsApp\'s 24-hour window closes.', [1580, -500], 320, 180);
d.note('## Check, then trust\nA reply counts as sent only when WhatsApp returns a message ID. Anything else is reported in Slack.', [2860, -820], 320, 170);

// ---------------------------------------------------------------- 3 reminders
const w = workflow(ID.watch, 'Sales desk 3: remind about waiting leads');
w.node('Every 5 minutes', 'scheduleTrigger', 1.2, [0, 0], { rule: { interval: [{ field: 'minutes', minutesInterval: 5 }] } });
w.settings([220, 0], { ...CHANNEL, hot_minutes: 15, other_minutes: 60 });
w.table('Waiting leads', [440, 0], 'get', 'sales_leads', { where: [['status', 'waiting']], returnAll: true });
w.code('Waiting too long?', [660, 0], `${logic('summary')}\n\nreturn overdue($input.all().map((i) => i.json), $('Settings').first().json, Date.now()).map((l) => ({ json: { ...l, waited: Math.round((Date.now() - Date.parse(l.enquired_at)) / 60000) } }));`);
w.table('Remind only once', [880, 0], 'update', 'sales_leads', { where: [['lead_id', '={{ $json.lead_id }}']], values: { reminded: true } });
w.slack('Remind the team', [1100, 0], "=:alarm_clock: This {{ $json.tier }} lead has waited {{ $('Waiting too long?').item.json.waited }} minutes for a reply.", { thread: '={{ $json.slack_ts }}', broadcast: true });
w.chain('Every 5 minutes', 'Settings', 'Waiting leads', 'Waiting too long?', 'Remind only once', 'Remind the team');

// ---------------------------------------------------------------- 4 daily summary
const y = workflow(ID.daily, 'Sales desk 4: morning summary');
y.node('Every day at 08:00', 'scheduleTrigger', 1.2, [0, 0], { rule: { interval: [{ field: 'days', daysInterval: 1, triggerAtHour: 8, triggerAtMinute: 0 }] } });
y.settings([220, 0], CHANNEL);
y.table('All leads', [440, 0], 'get', 'sales_leads', { returnAll: true }, { alwaysOutputData: true });
y.code('Count and time', [660, 0], `${logic('summary')}\n\nreturn [{ json: { text: dailySummary($input.all().map((i) => i.json).filter((l) => l.lead_id), Date.now()) } }];`);
y.slack('Post summary', [880, 0], '={{ $json.text }}');
y.chain('Every day at 08:00', 'Settings', 'All leads', 'Count and time', 'Post summary');

// ---------------------------------------------------------------- 5 errors
const e = workflow(ID.errors, 'Sales desk 5: tell Slack when a run fails');
e.node('When a run fails', 'errorTrigger', 1, [0, 0]);
e.settings([220, 0], CHANNEL);
e.slack('Post the error', [440, 0], "=:rotating_light: *{{ $('When a run fails').first().json.workflow.name }}* stopped at \"{{ $('When a run fails').first().json.execution?.lastNodeExecuted ?? 'the trigger' }}\". A customer may be waiting: check the run in n8n (execution {{ $('When a run fails').first().json.execution?.id ?? 'unknown' }}).");
e.chain('When a run fails', 'Settings', 'Post the error');

const files = { '0-create-tables': s, '1-whatsapp-intake': a, '2-score-approve-reply': d, '3-remind-waiting-leads': w, '4-morning-summary': y, '5-error-alert': e };
for (const [f, { wf }] of Object.entries(files)) writeFileSync(new URL(`workflows/${f}.json`, root), `${JSON.stringify(wf, null, 2)}\n`);
console.log(`Wrote ${Object.keys(files).length} workflows, ${Object.values(files).reduce((n, f) => n + f.wf.nodes.filter((x) => !x.type.endsWith('stickyNote')).length, 0)} nodes.`);
