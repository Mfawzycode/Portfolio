// Decides what happens to one customer message. Needs score-lead.js above it.
// Slack treats <, > and & as markup, so customer text is escaped before it is shown.

const HOUR = 3600 * 1000;
const slackSafe = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const quoted = (s) => slackSafe(s).slice(0, 1500).split('\n').map((l) => `>${l}`).join('\n');

function routeLead(msg, lead, settings, now) {
  const recent = lead && lead.lead_id && now - Date.parse(lead.last_inbound_at) < settings.merge_days * 24 * HOUR ? lead : null;
  const open = recent && recent.status === 'waiting';
  const said = readMessage(msg.text);
  const details = mergeDetails(recent && recent.status !== 'opted_out' ? recent : null, said);
  const { score, tier, reasons, missing } = scoreLead(details);
  const inboundAt = Number(msg.timestamp) * 1000;
  const reuse = recent && recent.status !== 'opted_out';
  const row = {
    lead_id: reuse ? recent.lead_id : `L-${Number(msg.timestamp).toString(36).toUpperCase()}-${String(msg.wa_id).slice(-4)}`,
    wa_id: String(msg.wa_id), phone_number_id: String(msg.phone_number_id), name: String(msg.name || ''), language: said.language,
    product: details.product || '', quantity: details.quantity || 0, city: details.city || '', timing: details.timing || '', budget: details.budget || 0,
    score, tier, last_message: String(msg.text || '').slice(0, 1000), last_inbound_at: new Date(inboundAt).toISOString(),
    slack_ts: reuse ? recent.slack_ts : '',
    enquired_at: new Date(inboundAt).toISOString(),
  };
  const who = `*${slackSafe(msg.name || 'Unknown name')}* (+${row.wa_id})`;
  const chat = `<https://wa.me/${row.wa_id}|Open the chat>`;
  const base = { row, had_lead: Boolean(reuse), settings };

  if (said.intent === 'stop') {
    return { ...base, route: 'stop', slack_text: `:no_entry: ${who} asked us to stop. Nothing will be sent.` };
  }
  if (open) {
    return { ...base, route: 'follow_up', slack_text: `:speech_balloon: ${who} added:\n${quoted(msg.text || `[${msg.type}]`)}\nThe draft above was written before this message.` };
  }
  const windowEnds = inboundAt + settings.reply_window_hours * HOUR;
  const why = !msg.text ? `sent a ${slackSafe(msg.type)} message that this workflow cannot read`
    : said.intent === 'job' ? 'seems to be asking about a job'
    : said.intent === 'support' ? 'seems to need help with an existing order'
    : said.intent === 'thanks' ? 'wrote back without a new request'
    : windowEnds <= now ? 'wrote more than a day ago, so WhatsApp only allows an approved template'
    : null;
  if (why) {
    return { ...base, route: 'by_hand', slack_text: `:raised_hand: ${who} ${why}. Please reply by hand. ${chat}${msg.text ? `\n${quoted(msg.text)}` : ''}` };
  }
  const facts = [
    ['Product', details.product], ['Quantity', details.quantity], ['City', details.city], ['Needed', details.timing],
    ['Budget', details.budget && details.budget.toLocaleString('en-US')],
  ].map(([k, v]) => `${k}: ${v ? `*${v}*` : '_not given_'}`).join('  |  ');
  const icon = { hot: ':fire:', warm: ':large_yellow_circle:', cool: ':snowflake:' }[tier];
  return {
    ...base, route: 'approve',
    draft: draftReply(details, missing, msg.name, settings.company),
    window_ends: new Date(windowEnds).toISOString(),
    slack_text: `${icon} *${tier.toUpperCase()} lead, ${score}/100* from ${who}\n${quoted(msg.text)}\n${facts}\nWhy: ${reasons.join(', ') || 'no details given yet'}\nOpen the thread to approve the reply. ${chat}`,
  };
}

// Last check before anything is sent: things can change while the approval waits.
function maySend(lead, now) {
  if (!lead || !lead.lead_id) return { ok: false, reason: 'the lead could not be found' };
  if (lead.status === 'opted_out') return { ok: false, reason: 'the customer asked us to stop' };
  if (lead.status !== 'waiting') return { ok: false, reason: `the lead is already marked ${lead.status}` };
  if (now - Date.parse(lead.last_inbound_at) >= 24 * HOUR) return { ok: false, reason: 'the 24-hour reply window has closed' };
  return { ok: true, reason: '' };
}

if (typeof module !== 'undefined') module.exports = { routeLead, maySend, slackSafe };
