// Reads one WhatsApp message and works out what the customer wants, how promising
// the lead is, and what a polite first reply would say. Rules only: no model, no network.
// scripts/build-workflows.mjs copies this file into the "Score and draft" node.

const PRODUCTS = [
  { key: 'chairs', en: /\bchairs?\b|\bseating\b/, ar: /كرسي|كراسي/, ar_name: 'كراسي' },
  { key: 'desks', en: /\bdesks?\b|\bworkstations?\b/, ar: /مكتب(?!ة)|مكاتب|محطات عمل/, ar_name: 'مكاتب' },
  { key: 'meeting tables', en: /\b(?:meeting|conference|boardroom)\s+tables?\b|\btables?\b/, ar: /طاول[ةه]|طاولات/, ar_name: 'طاولات' },
  { key: 'sofas', en: /\bsofas?\b|\bcouch(?:es)?\b/, ar: /كنب[ةه]?|كنبات|أريك[ةه]|ارائك|أرائك/, ar_name: 'كنب' },
  { key: 'cabinets', en: /\bcabinets?\b|\blockers?\b|\bstorage\b/, ar: /خزان[ةه]|خزائن|خزانات/, ar_name: 'خزائن' },
];

const CITIES = [
  ['Dubai', /\bdubai\b|دبي/, 'دبي'],
  ['Abu Dhabi', /\babu\s*dhabi\b|[أا]بو\s*ظبي/, 'أبوظبي'],
  ['Sharjah', /\bsharjah?\b|(?:ال|لل)شارق[ةه]/, 'الشارقة'],
  ['Ajman', /\bajman\b|عجمان/, 'عجمان'],
  ['Riyadh', /\briyadh\b|(?:ال|لل)رياض/, 'الرياض'],
  ['Jeddah', /\bjeddah\b|جد[ةه](?![\u0600-\u06FF])/, 'جدة'],
  ['Kuwait', /\bkuwait\b|(?:ال|لل)كويت/, 'الكويت'],
  ['Doha', /\bdoha\b|(?:ال|لل)دوح[ةه]/, 'الدوحة'],
];

const STOP = /^\s*(?:stop|unsubscribe|cancel messages|إلغاء الاشتراك|الغاء الاشتراك|توقف|إيقاف|ايقاف)\s*[.!]*\s*$|\b(?:stop|don'?t|do not|no more)\s+(?:sending|send|messaging|message|contacting|contact|texting|text)(?:\s+me)?\b|\bremove me\b|لا\s+ترسل|(?:أوقف|اوقف|وقف)وا?\s+(?:الرسائل|رسائل)/i;
const JOB = /\b(?:cv|resume|vacanc(?:y|ies)|hiring|jobs?|apply(?:ing)?\s+for)\b|وظيف[ةه]|وظائف|سيرتي الذاتي[ةه]|توظيف/i;
const SUPPORT = /\b(?:broken|damaged|scratched|faulty|refund|complain(?:t|ing)?|warranty|repair|wrong (?:item|colou?r|size)|missing|my (?:order|delivery)|not arrived|hasn'?t arrived|still waiting)\b|مكسور|تالف|شكوى|استرجاع|ضمان|لم يصل|ما وصل|طلبي/i;
const BUYING = /\b(?:buy|purchase|place (?:my|an) order|quote|quotation|need|want|looking for|planning)\b|نحتاج|محتاج|أريد|اريد|أبغى|ابغى|شراء/;
const TROUBLE = /\b(?:broken|damaged|scratched|faulty|refund|complain(?:t|ing)?|not arrived|hasn'?t arrived)\b|مكسور|تالف|شكوى|استرجاع|لم يصل|ما وصل/i;
const THANKS = /^\s*(?:ok(?:ay)?|thanks?|thank you|thx|noted|received|great|perfect|شكرا|شكراً|تمام|مشكور)(?![\p{L}\p{N}])/iu;

const URGENT = /\b(?:urgent(?:ly)?|immediately|asap|today|tomorrow|this week|(?:in|within)\s+(?:a|one|1)\s+week|(?:in|within)\s+[1-7]\s+days?)\b|عاجل|ضروري|اليوم|غد[اًا]?(?![\u0600-\u06FF])|بكر[ةه]|هذا الأسبوع|هذا الاسبوع|خلال أسبوع(?!ين)|خلال اسبوع(?!ين)/;
const SOON = /\b(?:next week|this month|(?:in|within)\s+(?:two|three|[2-4])\s+weeks|(?:in|within)\s+(?:a|one|1)\s+month)\b|الأسبوع القادم|الاسبوع القادم|الأسبوع المقبل|هذا الشهر|خلال شهر|خلال أسبوعين|خلال اسبوعين/;
const LATER = /\b(?:next month|next quarter|next year|(?:in|within)\s+(?:[2-9]|two|three|six)\s+months)\b|الشهر القادم|الشهر المقبل|السنة القادمة/;

const MONEY = /(?:(?:aed|dhs?|dirhams?|sar|kwd|qar|usd|\$)\s*(\d[\d,.]*)\s*(k)?|(\d[\d,.]*)\s*(k)?\s*(?:aed|dhs?|dirhams?|sar|kwd|qar|usd|درهم|ريال|دينار))/i;

const WORDS = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, dozen: 12, twenty: 20, thirty: 30, forty: 40, fifty: 50, hundred: 100 };
const WORDS_AR = [['عشرين', 20], ['عشرون', 20], ['ثلاثين', 30], ['ثلاثون', 30], ['أربعين', 40], ['اربعين', 40], ['خمسين', 50], ['خمسون', 50], ['مئة', 100], ['مائة', 100], ['مية', 100], ['عشرة', 10], ['عشر', 10], ['خمسة', 5], ['خمس', 5]];

function latinDigits(text) {
  return text
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0));
}

function readQuantity(text) {
  // Take out numbers that are not quantities before looking for one.
  const t = text
    .replace(new RegExp(MONEY.source, 'gi'), ' ')
    .replace(/\+?\d[\d\s-]{7,}\d/g, ' ')
    .replace(/\d+\s*(?:days?|weeks?|months?|years?|hours?|am|pm|cm|mm|m|يوم|أيام|ايام|أسابيع|اسابيع|سم)(?![a-z\u0600-\u06FF])/g, ' ')
    .replace(/\b(?:floor|office|villa|flat|unit|building|street|room)\s+(?:no\.?\s*)?\d+/g, ' ')
    .replace(/\d+(?:st|nd|rd|th)\b/g, ' ')
    .replace(/\b\d+\s+(?:schools|branches|offices|stores|shops|floors|rooms|january|february|march|april|may|june|july|august|september|october|november|december)\b/g, ' ');
  const digits = t.match(/(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{1,5})(?![\d.]\d)/);
  if (digits) return Number(digits[1].replace(/,/g, '')) || null;
  const dozens = t.match(/\b(two|three|four|five)\s+dozens?\b/);
  if (dozens) return WORDS[dozens[1]] * 12;
  const word = t.match(new RegExp(`\\b(${Object.keys(WORDS).join('|')})\\b`));
  if (word) return WORDS[word[1]];
  const arabic = WORDS_AR.find(([w]) => new RegExp(`(?<![\\u0600-\\u06FF])${w}(?![\\u0600-\\u06FF])`).test(t));
  return arabic ? arabic[1] : null;
}

function readBudget(text) {
  const m = text.match(MONEY);
  if (!m) return null;
  const n = Number((m[1] || m[3]).replace(/,/g, '').replace(/\.$/, ''));
  if (!Number.isFinite(n) || n <= 0) return null;
  return n * (m[2] || m[4] ? 1000 : 1);
}

function readMessage(raw) {
  const original = String(raw || '').trim();
  const text = latinDigits(original).toLowerCase();
  const product = PRODUCTS.find((p) => p.en.test(text) || p.ar.test(text));
  const city = CITIES.find(([, re]) => re.test(text));
  const quantity = readQuantity(text);
  // "What is the warranty? I want 30" is a sale; "it arrived broken" is not.
  const support = SUPPORT.test(text) && (TROUBLE.test(text) || !(product && BUYING.test(text)));
  const intent = STOP.test(original) ? 'stop' : JOB.test(text) ? 'job' : support ? 'support' : THANKS.test(original) && !product && !quantity ? 'thanks' : 'sales';
  return {
    language: /[\u0600-\u06FF]/.test(original) ? 'ar' : 'en',
    intent,
    product: product ? product.key : null,
    quantity,
    city: city ? city[0] : null,
    timing: URGENT.test(text) ? 'within a week' : SOON.test(text) ? 'within a month' : LATER.test(text) ? 'later' : null,
    budget: readBudget(text),
  };
}

// Keep what an earlier message already told us; newer answers win.
function mergeDetails(known, fresh) {
  const out = { ...fresh };
  for (const k of ['product', 'quantity', 'city', 'timing', 'budget']) {
    if (out[k] == null && known && known[k] != null && known[k] !== '') out[k] = known[k];
  }
  return out;
}

function scoreLead(d) {
  const reasons = [];
  let score = 0;
  const add = (points, why) => { score += points; reasons.push(`${why} +${points}`); };
  if (d.product) add(20, `asks for ${d.product}`);
  if (d.quantity >= 20) add(30, `${d.quantity} units`);
  else if (d.quantity >= 5) add(20, `${d.quantity} units`);
  else if (d.quantity >= 1) add(10, `${d.quantity} units`);
  if (d.city) add(15, d.city);
  if (d.timing === 'within a week') add(25, 'needed within a week');
  else if (d.timing === 'within a month') add(15, 'needed within a month');
  else if (d.timing === 'later') add(5, 'needed later');
  if (d.budget) add(10, 'gave a budget');
  const tier = score >= 70 ? 'hot' : score >= 40 ? 'warm' : 'cool';
  const missing = ['product', 'quantity', 'city', 'timing'].filter((k) => !d[k]);
  return { score, tier, reasons, missing };
}

function cleanName(name) {
  const first = String(name || '').replace(/[^\p{L}\p{M}\s'-]/gu, '').trim().split(/\s+/)[0] || '';
  return first.slice(0, 30);
}

const ASK = {
  en: { product: 'which products you need', quantity: 'how many you need', city: 'the delivery city', timing: 'when you need them' },
  ar: { product: 'المنتجات المطلوبة', quantity: 'الكمية', city: 'مدينة التوصيل', timing: 'موعد التسليم المطلوب' },
};
const TIMING_AR = { 'within a week': 'خلال أسبوع', 'within a month': 'خلال شهر', later: 'في وقت لاحق' };

// The draft never states a price, a stock level or a delivery promise.
function draftReply(d, missing, name, company) {
  const who = cleanName(name);
  const ask = missing.slice(0, 2).map((k) => ASK[d.language][k]);
  if (d.language === 'ar') {
    const product = PRODUCTS.find((p) => p.key === d.product);
    const city = CITIES.find(([c]) => c === d.city);
    const parts = [`مرحباً${who ? ` ${who}` : ''}، شكراً لتواصلك مع ${company}.`];
    if (product) {
      parts.push(`فهمنا أن طلبك هو: ${product.ar_name}${d.quantity ? `، العدد ${d.quantity}` : ''}${city ? `، التوصيل إلى ${city[2]}` : ''}${d.timing ? `، ${TIMING_AR[d.timing]}` : ''}.`);
    }
    parts.push(ask.length ? `لإعداد عرض السعر، نرجو تزويدنا بما يلي: ${ask.join('، و')}.` : 'سيقوم أحد زملائنا بإعداد عرض السعر وإرساله إليك هنا.');
    return parts.join(' ');
  }
  const parts = [`Hello${who ? ` ${who}` : ''}, thank you for contacting ${company}.`];
  if (d.product) {
    const when = { 'within a week': ', needed within a week', 'within a month': ', needed within a month', later: ', needed later on' }[d.timing] || '';
    parts.push(`We understand you are looking for ${d.quantity ? `${d.quantity} ` : ''}${d.quantity === 1 ? d.product.replace(/s$/, '') : d.product}${d.city ? `, delivered to ${d.city}` : ''}${when}.`);
  }
  parts.push(ask.length ? `To prepare a quote, could you tell us ${ask.join(' and ')}?` : 'A colleague will prepare your quote and send it to you here.');
  return parts.join(' ');
}

if (typeof module !== 'undefined') module.exports = { readMessage, mergeDetails, scoreLead, draftReply, cleanName };
