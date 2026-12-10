/*
  Sample knowledge base for the "Chat with your data" demo.
  Every document here is SYNTHETIC: invented for the demo, not client data.
  Each entry is one retrievable passage ("chunk"), as a vector store would hold it.
    uc     use case id (see USE_CASES)
    src    the document the passage came from
    text   the passage shown in answers
    ar     optional Arabic terms, so Arabic questions can retrieve the passage
*/
window.USE_CASES = [
  { id: "retail",  name: "Retail operations",  who: "Store, category and supply chain managers",
    samples: ["Which brand had the most stockouts last month?", "What is our inventory turnover?", "Why did Brand B sales drop in Ramadan week 2?"] },
  { id: "telecom", name: "Telecom KPI desk",    who: "Regulator and operator analysts",
    samples: ["How is call setup success rate calculated?", "Which operator missed the 4G availability SLA?", "What happens when an operator feed fails validation?"] },
  { id: "finance", name: "Finance & reporting", who: "Finance controllers and FP&A",
    samples: ["Why is marketing over budget this quarter?", "When is the month-end close deadline?", "What is the GMROI for footwear?"] },
  { id: "hr",      name: "HR & policy helpdesk", who: "Employees and HR officers",
    samples: ["How many days of annual leave do I get?", "Can I claim a taxi to the airport?", "كم عدد أيام الإجازة السنوية؟"] },
  { id: "gov",     name: "Data governance",     who: "Data owners and BI developers",
    samples: ["How is net sales defined?", "Who owns the customer master data?", "Who can see salary data in Power BI?"] }
];

window.KB = [
  /* ---------- Retail operations ---------- */
  { id: "R1", uc: "retail", src: "Weekly stock report, Nov 2026",
    text: "In November, Brand C (electronics) recorded 41 stockout days across 12 stores, the highest of all brands. Brand A had 9 and Brand B had 14. Most Brand C stockouts were on fast-moving accessories after the 11.11 promotion.",
    ar: "نفاد المخزون العلامة نوفمبر" },
  { id: "R2", uc: "retail", src: "Inventory KPI pack, 2026",
    text: "Inventory turnover for the group is 8.2x a year (cost of goods sold divided by average inventory at cost). Apparel turns 5.1x, footwear 4.3x and beauty 9.6x. Target for 2027 is 9x.",
    ar: "دوران المخزون" },
  { id: "R3", uc: "retail", src: "Ramadan trading review",
    text: "Brand B sales fell 18% in Ramadan week 2 against plan. Footfall was flat, but conversion dropped because two hero SKUs were out of stock and the evening shift was understaffed in 4 Dubai stores.",
    ar: "رمضان المبيعات انخفاض" },
  { id: "R4", uc: "retail", src: "Replenishment policy v3",
    text: "Stores reorder automatically when stock falls below 10 days of forecast demand. Fast movers (A items in the ABC classification) are reviewed daily; C items weekly. Safety stock is 5 days for A items.",
    ar: "إعادة الطلب التوريد" },
  { id: "R5", uc: "retail", src: "Store performance dashboard notes",
    text: "Sales per square metre is highest at Mall of the Emirates (AED 4,900 a month) and lowest at the Sharjah outlet (AED 1,350). The Sharjah lease is up for renewal in Q2 2027.",
    ar: "مبيعات المتر المربع المتجر" },
  { id: "R6", uc: "retail", src: "Returns analysis Q3",
    text: "The online return rate is 21% against 6% in stores. Size issues cause 58% of apparel returns. A size guide pilot on Brand A cut returns by 4 points.",
    ar: "المرتجعات الإرجاع" },

  /* ---------- Telecom KPI desk ---------- */
  { id: "T1", uc: "telecom", src: "KPI definitions handbook, section 2",
    text: "Call setup success rate (CSSR) = successful call setups divided by call setup attempts, multiplied by 100. It combines RRC setup success, RAB/E-RAB setup success and the signalling part. The regulatory target is 98.5% or higher per month.",
    ar: "نسبة نجاح إعداد المكالمات" },
  { id: "T2", uc: "telecom", src: "KPI definitions handbook, section 3",
    text: "Call drop rate = abnormally released calls divided by successfully established calls, multiplied by 100. Calls released by the user are excluded. The target is 1.5% or lower.",
    ar: "معدل انقطاع المكالمات" },
  { id: "T3", uc: "telecom", src: "SLA compliance report, Oct 2026",
    text: "In October, Operator B reported 4G network availability of 99.71%, below the 99.9% SLA, because of a core outage on 14 October lasting 3 hours 20 minutes. Operator A (99.95%) and Operator C (99.92%) met the SLA.",
    ar: "توفر الشبكة اتفاقية مستوى الخدمة المشغل" },
  { id: "T4", uc: "telecom", src: "Data submission rules v2",
    text: "Each operator feed is checked on arrival for completeness, schema, value ranges and duplicates. If any check fails, the batch is quarantined, the operator is notified within one working day and must resubmit within 3 working days. Published KPIs only use batches that passed.",
    ar: "التحقق من البيانات المشغل إعادة الإرسال" },
  { id: "T5", uc: "telecom", src: "Lineage register",
    text: "Every published KPI links back to its source counters, the operator batch ID and the validation run that approved it. Lineage is stored with each Iceberg table snapshot, so any figure can be traced to the exact file that produced it.",
    ar: "تتبع مصدر البيانات" },
  { id: "T6", uc: "telecom", src: "Mobile broadband QoS summary, Q3",
    text: "Median 5G download speed in Q3 was 412 Mbps (Operator A), 365 Mbps (Operator B) and 298 Mbps (Operator C). Latency medians were 18, 21 and 26 ms respectively.",
    ar: "سرعة التحميل الجيل الخامس" },

  /* ---------- Finance & reporting ---------- */
  { id: "F1", uc: "finance", src: "Q4 budget variance memo",
    text: "Marketing is 12% over budget this quarter (AED 1.9M actual against AED 1.7M budget) because the White Friday campaign was brought forward from Q1 2027. Full-year spend is still forecast to land on budget.",
    ar: "التسويق الميزانية تجاوز" },
  { id: "F2", uc: "finance", src: "Month-end close calendar",
    text: "Month-end close: subledgers lock on working day 2, accruals are due by working day 3, and the management pack is published on working day 5. Late journals need controller approval.",
    ar: "إقفال نهاية الشهر" },
  { id: "F3", uc: "finance", src: "Retail health ratios, YTD",
    text: "GMROI (gross margin return on inventory) year to date is 3.4 for beauty, 2.6 for apparel and 1.9 for footwear. Footwear is below the 2.2 floor because of aged stock from the summer range.",
    ar: "العائد على المخزون الهامش" },
  { id: "F4", uc: "finance", src: "Cash flow forecast notes",
    text: "Operating cash flow for the next 13 weeks is positive except week 51, when VAT and annual bonuses fall due together. A short revolving facility drawdown is planned for that week.",
    ar: "التدفق النقدي ضريبة القيمة المضافة" },
  { id: "F5", uc: "finance", src: "Cost reduction tracker",
    text: "Operating costs fell 5% year on year, mainly from moving reporting servers to cloud and renegotiating two logistics contracts.",
    ar: "خفض التكاليف" },

  /* ---------- HR & policy helpdesk ---------- */
  { id: "H1", uc: "hr", src: "Employee handbook, leave policy",
    text: "Full-time employees get 30 calendar days of annual leave a year after completing 12 months of service. Up to 10 unused days can be carried over to the next year with manager approval.",
    ar: "الإجازة السنوية أيام" },
  { id: "H2", uc: "hr", src: "Travel and expense policy",
    text: "Taxi fares to and from the airport for business travel can be claimed with a receipt. Ride-hailing apps are accepted. Meals are capped at AED 250 a day in the GCC and AED 350 a day elsewhere.",
    ar: "المصاريف سيارة أجرة المطار" },
  { id: "H3", uc: "hr", src: "Employee handbook, working hours",
    text: "Standard working hours are 8 hours a day, 5 days a week. During Ramadan, working hours are reduced by 2 hours a day for all employees.",
    ar: "ساعات العمل رمضان" },
  { id: "H4", uc: "hr", src: "Remote work guideline",
    text: "Office-based staff may work remotely up to 2 days a week with manager agreement. Remote work from outside the UAE needs HR approval in advance and is limited to 20 working days a year.",
    ar: "العمل عن بعد" },
  { id: "H5", uc: "hr", src: "Employee handbook, sick leave",
    text: "Sick leave requires a medical certificate for absences longer than one day. The first 15 days are paid in full, the next 30 days at half pay.",
    ar: "الإجازة المرضية" },

  /* ---------- Data governance ---------- */
  { id: "G1", uc: "gov", src: "KPI glossary",
    text: "Net sales = gross sales minus returns, discounts and VAT. It excludes gift card sales until the card is redeemed. Net sales is the official revenue measure in all management reports.",
    ar: "صافي المبيعات تعريف" },
  { id: "G2", uc: "gov", src: "Data ownership register",
    text: "The CRM team owns customer master data; Finance owns the chart of accounts; Merchandising owns the product and price master. Owners approve every change to definitions and access.",
    ar: "مالك البيانات العملاء" },
  { id: "G3", uc: "gov", src: "Power BI access standard",
    text: "Salary and payroll data is restricted by row-level security to HR business partners and the CFO. Workspace admins cannot override it. Access requests go through the service desk and expire after 12 months.",
    ar: "صلاحيات الوصول الرواتب" },
  { id: "G4", uc: "gov", src: "Data quality rules",
    text: "Daily data-quality checks cover nulls in key fields, duplicate transactions, negative quantities and late files. Scores below 95% block the dataset refresh and alert the data owner.",
    ar: "جودة البيانات" },
  { id: "G5", uc: "gov", src: "KPI glossary",
    text: "Like-for-like (LFL) sales compare stores open for at least 13 full months in both periods. New, closed and refurbished stores are excluded.",
    ar: "المبيعات المقارنة" }
];
