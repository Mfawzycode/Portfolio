// Which leads need a nudge, and what the morning summary says.
const MIN = 60 * 1000;

function overdue(leads, settings, now) {
  return leads.filter((l) => l.status === 'waiting' && !l.reminded
    && now - Date.parse(l.enquired_at) >= (l.tier === 'hot' ? settings.hot_minutes : settings.other_minutes) * MIN);
}

function median(values) {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

function dailySummary(leads, now) {
  const day = leads.filter((l) => now - Date.parse(l.enquired_at) < 24 * 60 * MIN);
  const count = (f) => day.filter(f).length;
  const times = day.filter((l) => l.status === 'sent' && l.answered_at).map((l) => (Date.parse(l.answered_at) - Date.parse(l.enquired_at)) / MIN);
  const med = median(times);
  const time = med == null ? 'no replies yet' : med < 1 ? 'under 1 minute' : `${Math.round(med)} min`;
  return [
    ':bar_chart: *WhatsApp leads, last 24 hours*',
    `Leads: *${day.length}*  |  hot ${count((l) => l.tier === 'hot')}, warm ${count((l) => l.tier === 'warm')}, cool ${count((l) => l.tier === 'cool')}`,
    `Replied: *${count((l) => l.status === 'sent')}*  |  still waiting ${count((l) => l.status === 'waiting')}, declined ${count((l) => l.status === 'declined')}, not sent ${count((l) => ['expired', 'send_failed'].includes(l.status))}`,
    `Median time to reply: *${time}*`,
  ].join('\n');
}

if (typeof module !== 'undefined') module.exports = { overdue, median, dailySummary };
