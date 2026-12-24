// One WhatsApp webhook call can carry several messages. Returns one entry per message.
function readEvent(value) {
  const phone_number_id = value.metadata?.phone_number_id ?? '';
  const names = Object.fromEntries((value.contacts ?? []).map((c) => [c.wa_id, c.profile?.name ?? '']));
  const messages = (value.messages ?? [])
    .filter((m) => !['reaction', 'system', 'unsupported'].includes(m.type))
    .map((m) => ({
      kind: 'message', message_id: m.id, wa_id: m.from, name: names[m.from] ?? '', phone_number_id,
      timestamp: m.timestamp, type: m.type,
      text: m.text?.body ?? m.button?.text ?? m.interactive?.button_reply?.title ?? m.interactive?.list_reply?.title ?? m[m.type]?.caption ?? '',
    }));
  const failures = (value.statuses ?? [])
    .filter((s) => s.status === 'failed')
    .map((s) => ({ kind: 'failed', message_id: s.id, wa_id: s.recipient_id, error: s.errors?.[0]?.title ?? 'no reason given' }));
  return [...messages, ...failures];
}

if (typeof module !== 'undefined') module.exports = { readEvent };
