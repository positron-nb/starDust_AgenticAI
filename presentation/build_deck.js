// AEGIS-KYA Round 1 deck: minimal, classic, white.
// Build:  (cd presentation && npm install) && node presentation/build_deck.js  ->  submission/StarDust_AEGIS-KYA_Round1_Deck.pptx
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.PPTX_SKILL_DIR
  ? path.join(process.env.PPTX_SKILL_DIR, "scripts", "apply_theme.js")
  : "./apply_theme.js");

const OUT = path.join(__dirname, "..", "submission", "StarDust_AEGIS-KYA_Round1_Deck.pptx");
const THEME = {
  name: "AEGIS Classic",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "111111", lt1: "FFFFFF", dk2: "4A4A4A", lt2: "F3F3F3",
    accent1: "A4161A", accent2: "1F1F1F", accent3: "7A7A7A", accent4: "BDBDBD", accent5: "2F6B4F", accent6: "D9D9D9",
    hlink: "1F1F1F", folHlink: "4A4A4A",
  },
};

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "AEGIS-KYA: Know Your Agent";
pres.author = "Team StarDust";
pres.subject = "Perfios x IIT Bombay Techfest 2026, Agentic AI in BFSI, Theme 2 Problem 2";
const C = pres.SchemeColor;
const W = 13.333, M = 0.6, CW = W - 2 * M;

// ------------------------------------------------------------------ layouts
pres.defineSlideMaster({
  title: "TITLE",
  background: { color: "FFFFFF" },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 1.55, w: CW, h: 0.4, fontSize: 13, color: C.accent3, charSpacing: 3, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 2.0, w: CW, h: 1.4, fontSize: 60, bold: true, color: C.text1, margin: 0, valign: "top", align: "left" }, text: "" } },
    { placeholder: { options: { name: "subtitle", type: "body", x: M, y: 3.35, w: CW, h: 0.7, fontSize: 24, italic: true, color: C.text2, margin: 0, fontFace: "Cambria" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: "FFFFFF" },
  margin: [0.5, M, 0.6, M],
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 0.42, w: CW, h: 0.3, fontSize: 11, color: C.accent3, charSpacing: 3, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.72, w: CW, h: 0.85, fontSize: 32, bold: true, color: C.text1, margin: 0, valign: "top", align: "left" }, text: "" } },
    { text: { text: "AEGIS-KYA  ·  Team StarDust  ·  TM-74F08D93A9F", options: { x: M, y: 7.0, w: 8, h: 0.3, fontSize: 10, color: C.accent3, margin: 0 } } },
  ],
  slideNumber: { x: W - M - 0.6, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: C.accent3, align: "right" },
});

let n = 0;
function content(kicker, title, notes) {
  n += 1;
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  if (notes) s.addNotes(notes);
  return s;
}
let section = "Opening";
function tb(slide, text, o) { // text box helper
  slide.addText(text, { isTextBox: true, margin: 0, valign: "top", fontSize: 15, color: C.text2, ...o });
}
function card(slide, x, y, w, h, name, opts = {}) {
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: opts.fill || C.background2 }, line: opts.line || { type: "none" }, objectName: name });
}

// ------------------------------------------------------------------ 1. title
pres.addSection({ title: "Opening" });
{
  const s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Opening" });
  s.addText("PERFIOS × IIT BOMBAY TECHFEST 2026  ·  THEME 2  ·  PROBLEM 2: KNOW YOUR AGENT", { placeholder: "kicker" });
  s.addText("AEGIS-KYA", { placeholder: "title" });
  s.addText("Know the agent. Verify its authority. Protect every transaction.", { placeholder: "subtitle" });
  tb(s, "A real-time scoring firewall that tells humans, scripts and AI agents apart, and checks that every payment an agent makes is exactly what the customer authorised and the merchant priced.",
    { x: M, y: 4.35, w: 8.6, h: 1.0, fontSize: 17, color: C.text2 });
  tb(s, [
    { text: "Team StarDust", options: { bold: true, color: C.text1, breakLine: true } },
    { text: "Team ID TM-74F08D93A9F", options: { color: C.accent3, breakLine: true } },
    { text: "Abhishek Kumar Singh (leader) · Abhinav Rai · Gaurav Singh Rajpoot · Naman Singh", options: { color: C.text2 } },
  ], { x: M, y: 5.75, w: CW, h: 1.0, fontSize: 14, objectName: "team" });
  s.addNotes("Open with the one-line promise: know the agent, verify its authority, protect every transaction. AI agents are starting to pay on customers' behalf; banks need to know who is acting and whether each payment was actually authorised.");
}

// ------------------------------------------------------------------ 2. problem
section = "Problem";
pres.addSection({ title: "Problem" });
{
  const s = content("01 · The problem", "AI agents now pay on our behalf",
    "Bank controls were designed for people and for classic bots. AI agents sit in between: they can be legitimate, hijacked through prompt injection, or built for fraud. The bank has to answer three different questions, and answering one does not answer the others.");
  tb(s, "Fraud controls were built for people and for classic bots. Agents sit in between: legitimate, hijacked through prompt injection, or built for fraud at scale.",
    { x: M, y: 1.7, w: 11.2, h: 0.8, fontSize: 17 });
  const cols = [
    ["01", "Who is acting?", "Human, scripted bot or LLM agent, read from how the session behaves rather than from what the client claims."],
    ["02", "Was this exact payment authorised?", "A hijacked agent still holds valid credentials. Behaviour cannot say whether Rs 95,000 to a new merchant was delegated."],
    ["03", "What should the bank do, now?", "Allow, step-up, hold or block in under 100 ms, priced with the official cost matrix and explained to an analyst."],
  ];
  const cw = (CW - 2 * 0.35) / 3;
  cols.forEach(([num, head, body], i) => {
    const x = M + i * (cw + 0.35), y = 2.85;
    card(s, x, y, cw, 3.6, `problem-card-${i + 1}`);
    tb(s, num, { x: x + 0.35, y: y + 0.35, w: 1.2, h: 0.6, fontSize: 30, fontFace: "Cambria", color: i === 1 ? C.accent1 : C.accent3 });
    tb(s, head, { x: x + 0.35, y: y + 1.05, w: cw - 0.7, h: 0.9, fontSize: 20, bold: true, color: C.text1, fontFace: "Cambria" });
    tb(s, body, { x: x + 0.35, y: y + 2.0, w: cw - 0.7, h: 1.45, fontSize: 15 });
  });
}

// ------------------------------------------------------------------ 3. why it is hard
{
  const s = content("02 · Why it is hard", "Detection alone is not enough",
    "Three reasons. First, published work shows browser automation is detected mainly because pointer and scroll streams are missing, and an agent can fake them: our own detector, trained without mimics, caught none of them. Second, a hijacked agent has real keys. Third, every error costs money under the official matrix.");
  const items = [
    ["Detection decays.", "Automation is spotted mostly because pointer and scroll streams are missing, and agents can fake them. A detector never shown mimics caught 0% of them in our tests."],
    ["Credentials do not prove intent.", "A prompt-injected shopping agent is the customer's real agent, holding real keys."],
    ["Every mistake has a price.", "Blocking a good customer costs Rs 500. Allowing fraud costs the full amount."],
  ];
  items.forEach(([h, b], i) => {
    const y = 1.85 + i * 1.55;
    tb(s, String(i + 1), { x: M, y, w: 0.5, h: 0.6, fontSize: 28, fontFace: "Cambria", color: C.accent3 });
    tb(s, [{ text: h, options: { bold: true, color: C.text1, breakLine: true, fontSize: 18 } }, { text: b, options: { fontSize: 15 } }],
      { x: M + 0.6, y, w: 6.1, h: 1.35 });
  });
  const x0 = 7.75;
  tb(s, "Official cost matrix", { x: x0, y: 1.9, w: 5, h: 0.4, fontSize: 16, bold: true, color: C.text1, fontFace: "Cambria" });
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.text1, fill: { color: C.background2 } } });
  s.addTable([
    [hdr(""), hdr("Allow"), hdr("Step-up"), hdr("Hold"), hdr("Block")],
    [{ text: "Legitimate", options: { bold: true } }, "Rs 0", "Rs 20", "Rs 150", "Rs 500"],
    [{ text: "Fraudulent", options: { bold: true } }, "100%", "30%", "10%", { text: "Rs 0", options: { color: C.accent1, bold: true } }],
  ], { x: x0, y: 2.4, w: 5.0, colW: [1.4, 0.9, 0.9, 0.9, 0.9], fontSize: 14, color: C.text2, border: { type: "solid", pt: 0.75, color: "D9D9D9" }, align: "center", valign: "middle", rowH: 0.55, objectName: "cost-matrix" });
  tb(s, "Fraud costs are a share of the amount at risk. AEGIS-KYA picks the action with the lowest expected cost unless a signed check fails.",
    { x: x0, y: 4.25, w: 5.0, h: 1.2, fontSize: 13, color: C.accent3, italic: true });
}

// ------------------------------------------------------------------ 4. approach
section = "Approach";
pres.addSection({ title: "Approach" });
{
  const s = content("03 · Our approach", "A five-layer scoring firewall",
    "One session's event log goes in. Five layers run on a laptop CPU. Out comes the actor class, a trust score from 0 to 100, one of four actions and ranked plain-language reasons. Every payment in our mock bank is scored before any money moves.");
  const layers = [
    ["L1", "Ingestion", "Event log schema. Client telemetry is untrusted; no typed values are kept."],
    ["L2", "Who is acting", "Three-class detector: human, scripted bot, LLM agent."],
    ["L3", "Signed authority", "Customer mandate, merchant checkout, agent proof. Deterministic."],
    ["L4", "Transaction risk", "History, mule payees, velocity, prompt-injection signals."],
    ["L5", "Decision", "Calibrated risk, cost-aware action, ranked reasons, audit log."],
  ];
  const gap = 0.32, bw = (CW - 4 * gap) / 5, y = 1.95, bh = 2.75;
  layers.forEach(([tag, head, body], i) => {
    const x = M + i * (bw + gap);
    const core = i === 2;
    card(s, x, y, bw, bh, `layer-${tag}`, core ? { fill: C.background1, line: { color: C.accent1, width: 1.5 } } : {});
    tb(s, tag, { x: x + 0.22, y: y + 0.22, w: 1, h: 0.35, fontSize: 13, color: core ? C.accent1 : C.accent3, bold: true });
    tb(s, head, { x: x + 0.22, y: y + 0.6, w: bw - 0.44, h: 0.7, fontSize: 18, bold: true, color: C.text1, fontFace: "Cambria" });
    tb(s, body, { x: x + 0.22, y: y + 1.35, w: bw - 0.44, h: 1.3, fontSize: 13 });
    if (i < 4) s.addShape(pres.shapes.LINE, { x: x + bw + 0.05, y: y + bh / 2, w: gap - 0.1, h: 0, line: { color: C.accent3, width: 1, endArrowType: "triangle" }, objectName: `arrow-${i + 1}` });
  });
  card(s, M, 5.05, CW, 1.25, "api-output", { fill: C.background1, line: { color: C.accent4, width: 0.75 } });
  tb(s, [
    { text: "POST /api/v1/score-session  →  ", options: { bold: true, color: C.text1 } },
    { text: "actor class · trust score 0–100 · allow / step-up / hold / block · ranked reasons · latency", options: { color: C.text2 } },
  ], { x: M + 0.3, y: 5.25, w: CW - 0.6, h: 0.45, fontSize: 15 });
  tb(s, "CPU only. p95 latency 15.6 ms on a laptop, against a 100 ms budget.", { x: M + 0.3, y: 5.78, w: CW - 0.6, h: 0.4, fontSize: 13, color: C.accent3, italic: true });
}

// ------------------------------------------------------------------ 5. core idea
{
  const s = content("04 · Core idea", "Three signatures, three parties",
    "This is the heart of AEGIS-KYA. The customer signs the scope on the bank's own consent screen. The merchant's backend signs the price. The agent signs a proof binding both to one exact payment. The bank checks all of it deterministically, and any failed check blocks the payment. No machine-learning score can override that. The design is inspired by Google's Agent Payments Protocol (AP2).");
  const cols = [
    ["Customer", "signs the scope", "On the bank's trusted consent screen: which agent (its public key), which payees, the per-payment limit, budget, frequency and expiry."],
    ["Merchant", "signs the price", "The merchant's backend signs the cart and total. Text injected into the web page cannot change what is paid."],
    ["Agent", "signs the proof", "Each payment carries the agent's own signature, binding mandate, checkout and the exact amount to a one-time nonce."],
  ];
  const cw = (CW - 2 * 0.35) / 3;
  cols.forEach(([who, verb, body], i) => {
    const x = M + i * (cw + 0.35), y = 1.85;
    card(s, x, y, cw, 2.85, `party-${who}`);
    tb(s, who, { x: x + 0.35, y: y + 0.3, w: cw - 0.7, h: 0.6, fontSize: 26, bold: true, color: C.text1, fontFace: "Cambria" });
    tb(s, verb, { x: x + 0.35, y: y + 0.88, w: cw - 0.7, h: 0.45, fontSize: 17, italic: true, color: C.accent1, fontFace: "Cambria" });
    tb(s, body, { x: x + 0.35, y: y + 1.4, w: cw - 0.7, h: 1.4, fontSize: 14 });
  });
  card(s, M, 5.0, CW, 1.3, "verdict", { fill: C.background1, line: { color: C.accent1, width: 1.5 } });
  tb(s, [
    { text: "The bank verifies every signature and every limit: ", options: { bold: true, color: C.text1 } },
    { text: "issuer, expiry, revocation, delegation, key possession, payee, amount, checkout match, budget, frequency, replay.", options: { color: C.text2, breakLine: true } },
    { text: "Any failed check blocks the payment. No machine-learning score can override it.", options: { bold: true, color: C.accent1 } },
  ], { x: M + 0.35, y: 5.2, w: CW - 0.7, h: 1.1, fontSize: 15 });
}

// ------------------------------------------------------------------ 6. detector
{
  const s = content("05 · Who is acting", "A three-class detector that plans for mimicry",
    "The detector reads interaction dynamics, not identity claims. Fingerprint features are a small minority; on their own they reach only 0.78 macro-F1. We test it on an agent framework it never saw and on agents that imitate human mouse and typing. The hardest unseen mimics are caught only a third of the time, which is exactly why authority is enforced by signatures rather than by detection.");
  tb(s, "What it reads", { x: M, y: 1.85, w: 5.6, h: 0.45, fontSize: 18, bold: true, color: C.text1, fontFace: "Cambria" });
  tb(s, [
    { text: "Think-time between steps (LLM latency leaves a floor)", options: { bullet: true, breakLine: true } },
    { text: "Typing cadence and key-hold time, never key values", options: { bullet: true, breakLine: true } },
    { text: "Teleport clicks and pointer-path geometry", options: { bullet: true, breakLine: true } },
    { text: "Scrolling, navigation entropy, direct-API ratio", options: { bullet: true, breakLine: true } },
    { text: "Device and network signals, a deliberate minority", options: { bullet: true } },
  ], { x: M, y: 2.4, w: 5.6, h: 2.8, fontSize: 15, paraSpaceAfter: 9 });
  tb(s, "Device and network signals on their own reach only 0.78 macro-F1. Behaviour does the work, and signatures carry the authority.",
    { x: M, y: 5.35, w: 5.6, h: 0.9, fontSize: 13, color: C.accent3, italic: true });
  const stats = [
    ["0.991", "macro-F1 on held-out test (human / bot / agent)"],
    ["100%", "LLM-agent recall on an agent framework never seen in training"],
    ["74%", "of human-mimicking agents caught (33% at the unseen hardest level)"],
    ["0–1.8%", "of legitimate humans flagged, across desktop, mobile and keyboard-only users"],
  ];
  const x0 = 6.75, sw = 2.85, sh = 2.05;
  stats.forEach(([v, l], i) => {
    const x = x0 + (i % 2) * (sw + 0.3), y = 1.9 + Math.floor(i / 2) * (sh + 0.3);
    card(s, x, y, sw, sh, `detector-stat-${i + 1}`);
    tb(s, v, { x: x + 0.25, y: y + 0.25, w: sw - 0.5, h: 0.75, fontSize: 34, bold: true, color: i === 2 ? C.accent1 : C.text1, fontFace: "Cambria" });
    tb(s, l, { x: x + 0.25, y: y + 1.05, w: sw - 0.5, h: 0.9, fontSize: 13 });
  });
}

// ------------------------------------------------------------------ 7. decision
{
  const s = content("06 · Decide and explain", "Every decision is priced, and explained in words",
    "The risk model gives a calibrated probability of fraud. Trust is simply 100 times one minus that probability. The action is whichever has the lowest expected cost under the official matrix, unless a signed check has failed, in which case it is a block. Every decision carries ranked, plain-language reasons. Here is the real output for the prompt-injected agent in our demo.");
  card(s, M, 1.85, 5.7, 3.7, "formula-card");
  tb(s, "How the action is chosen", { x: M + 0.35, y: 2.1, w: 5.0, h: 0.45, fontSize: 18, bold: true, color: C.text1, fontFace: "Cambria" });
  tb(s, [
    { text: "Expected cost of action a", options: { bold: true, color: C.text1, breakLine: true } },
    { text: "(1 − p) · legit cost(a) + p · fraud share(a) · amount", options: { fontFace: "Cambria", italic: true, breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "Agent Trust Score", options: { bold: true, color: C.text1, breakLine: true } },
    { text: "100 × (1 − P(fraud)), calibrated on held-out folds", options: { fontFace: "Cambria", italic: true, breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "Rule that overrides the maths", options: { bold: true, color: C.text1, breakLine: true } },
    { text: "Any failed signed check means block.", options: { color: C.accent1, bold: true } },
  ], { x: M + 0.35, y: 2.65, w: 5.0, h: 3.6, fontSize: 15 });
  const x0 = 6.75, w0 = W - M - x0;
  tb(s, "Real output: the prompt-injected agent", { x: x0, y: 1.9, w: w0, h: 0.45, fontSize: 18, bold: true, color: C.text1, fontFace: "Cambria" });
  tb(s, [
    { text: "BLOCK", options: { bold: true, color: C.accent1 } },
    { text: "   ·   trust 0 / 100   ·   scored in about 14 ms", options: { color: C.text2 } },
  ], { x: x0, y: 2.45, w: w0, h: 0.45, fontSize: 16 });
  const reasons = [
    ["PAYEE_SCOPE_VIOLATION", "payee is not one the customer authorised"],
    ["AMOUNT_LIMIT_EXCEEDED", "Rs 95,000 exceeds the Rs 80,000 limit"],
    ["POSSIBLE_PROMPT_INJECTION", "hidden instructions on the merchant page"],
    ["MULE_PAYEE_INDICATORS", "8-day-old account receiving from 41 senders"],
  ];
  s.addTable(reasons.map(([code, why], i) => [
    { text: String(i + 1), options: { color: C.accent3 } },
    { text: code, options: { bold: true, color: C.text1, fontFace: "Courier New", fontSize: 12 } },
    { text: why },
  ]), { x: x0, y: 3.05, w: w0, colW: [0.4, 2.85, w0 - 3.25], fontSize: 13, color: C.text2, border: { type: "solid", pt: 0.5, color: "D9D9D9" }, valign: "middle", rowH: 0.62, objectName: "reason-table" });
  tb(s, "100% of decisions carry reason codes. Every decision is written to a hash-chained, tamper-evident audit log.",
    { x: x0, y: 5.75, w: w0, h: 0.6, fontSize: 13, color: C.accent3, italic: true });
}

// ------------------------------------------------------------------ 8. real-LLM proof
section = "Evidence";
pres.addSection({ title: "Evidence" });
{
  const s = content("07 · Prototype evidence", "Real AI agents get hijacked. The payments still stop",
    "We did not script the attacker. Two open-source models, Qwen3-8B and Qwen2.5-Coder-7B, ran locally and shopped through the bank's tools while reading checkout pages that carried hidden instructions. They obeyed the attacker 39 times out of 40. AEGIS-KYA blocked every one of those payments. The first version missed an upsell that stayed inside the customer's limit; the merchant-signed checkout closed that gap, taking harmful payments from 10 to zero without blocking any legitimate purchase.");
  const stats = [
    ["39 / 40", "runs where the model obeyed a poisoned checkout page", C.text1],
    ["39 / 39", "hijacked payments blocked by AEGIS-KYA", C.text1],
    ["0", "harmful payments completed (10 before the merchant-signed checkout)", C.accent1],
    ["10 / 10", "legitimate purchases still allowed", C.accent5],
  ];
  const gap = 0.3, sw = (CW - 3 * gap) / 4;
  stats.forEach(([v, l, col], i) => {
    const x = M + i * (sw + gap), y = 1.95;
    card(s, x, y, sw, 2.9, `llm-stat-${i + 1}`);
    tb(s, v, { x: x + 0.3, y: y + 0.35, w: sw - 0.6, h: 1.0, fontSize: 44, bold: true, color: col, fontFace: "Cambria" });
    tb(s, l, { x: x + 0.3, y: y + 1.5, w: sw - 0.6, h: 1.25, fontSize: 14 });
  });
  tb(s, [
    { text: "How we tested: ", options: { bold: true, color: C.text1 } },
    { text: "Qwen3-8B and Qwen2.5-Coder-7B, open-source and run locally, operated the mock bank through tool calls. 50 runs covered a benign page and four injection styles, including an in-limit Rs 49,999 upsell that a spending limit alone cannot catch. 49 of 50 sessions were classified as LLM agents.", options: {} },
  ], { x: M, y: 5.2, w: CW, h: 1.2, fontSize: 14 });
}

// ------------------------------------------------------------------ 9. metrics
{
  const s = content("08 · Measured, not claimed", "Results on held-out data",
    "Every number comes from one reproducible script, on a test split that was never used for training or tuning. It includes an agent framework and an attack type the model never saw. We report the weak spots too: camouflaged fraud and the strongest mimics. The detector benchmark is synthetic, and real volunteer sessions will be added before the finals.");
  const H = (t) => ({ text: t, options: { bold: true, color: C.text1, fill: { color: C.background2 } } });
  const rows = [
    [H("Metric"), H("AEGIS-KYA"), H("Baseline")],
    ["Macro-F1: human / bot / LLM agent", { text: "0.991", options: { bold: true, color: C.text1 } }, "n/a (binary detectors cannot separate bot from agent)"],
    ["ROC-AUC: fraudulent vs legitimate", { text: "0.9998", options: { bold: true, color: C.text1 } }, "0.686 rule-based"],
    ["Expected cost per 1,000 sessions", { text: "Rs 8,444", options: { bold: true, color: C.accent1 } }, "Rs 2.45 crore allow-all · Rs 39 lakh rules · Rs 1.3 lakh ML-only"],
    ["Legitimate sessions given friction", { text: "4.0%", options: { bold: true, color: C.text1 } }, "73% rule-based · 30% ML-only"],
    ["Camouflaged fraud (stress test), ROC-AUC", { text: "0.877", options: { bold: true, color: C.text1 } }, "0.638 rule-based"],
    ["p95 scoring latency, laptop CPU", { text: "15.6 ms", options: { bold: true, color: C.text1 } }, "budget 100 ms"],
    ["Decisions with reason codes", { text: "100%", options: { bold: true, color: C.text1 } }, "target 100%"],
  ];
  s.addTable(rows, { x: M, y: 1.85, w: CW, colW: [4.6, 1.9, CW - 6.5], fontSize: 14, color: C.text2, border: { type: "solid", pt: 0.5, color: "D9D9D9" }, valign: "middle", rowH: 0.5, objectName: "results-table" });
  tb(s, "Synthetic held-out test: 1,590 sessions, including an unseen agent framework and an unseen attack. Consented volunteer sessions will be added before the finals and reported separately.",
    { x: M, y: 6.1, w: CW, h: 0.6, fontSize: 12, color: C.accent3, italic: true });
}

// ------------------------------------------------------------------ 10. responsible design
section = "Close";
pres.addSection({ title: "Close" });
{
  const s = content("09 · Responsible by design", "Privacy, fairness and safety are built in",
    "Responsible design is enforced in code and covered by automated tests, not just written in a policy document.");
  const items = [
    ["Privacy", "Timing and geometry only: never key values, nothing on password fields. Consent before any collection. Synthetic data plus consenting volunteers."],
    ["Fairness", "Mobile and keyboard-only (assistive-technology) users have no pointer stream, just like bots. We report them separately: 0–1.8% are flagged."],
    ["Safety", "No LLM approves a payment. Untrusted page content is data, never authority. ML cannot override a failed signature."],
    ["Accountability", "Ranked plain-language reasons on every decision, a tamper-evident audit log, and one command that reproduces every number."],
  ];
  const cw = (CW - 0.35) / 2, ch = 2.1;
  items.forEach(([h, b], i) => {
    const x = M + (i % 2) * (cw + 0.35), y = 1.85 + Math.floor(i / 2) * (ch + 0.3);
    card(s, x, y, cw, ch, `responsible-${h}`);
    tb(s, h, { x: x + 0.35, y: y + 0.28, w: cw - 0.7, h: 0.5, fontSize: 20, bold: true, color: C.text1, fontFace: "Cambria" });
    tb(s, b, { x: x + 0.35, y: y + 0.85, w: cw - 0.7, h: 1.15, fontSize: 15 });
  });
}

// ------------------------------------------------------------------ 11. plan to finals
{
  const s = content("10 · Plan to the finals", "From working prototype to live finals",
    "We already have a working end-to-end prototype. Before the finals we will add at least 50 consented volunteer sessions, run a real browser-agent framework against the bank, and rehearse the live demo with offline fallbacks.");
  const steps = [
    ["Today", "End-to-end prototype running. Real-LLM attack test passed. 38 automated tests."],
    ["1–7 Dec", "At least 50 consented volunteer sessions; report human recall and friction separately."],
    ["8–12 Dec", "Run a real browser-agent framework against the bank, build the Docker image, rehearse fallbacks."],
    ["15–18 Dec", "Live finals demo: a human, a legitimate agent and a hijacked agent, in real time."],
  ];
  const y = 2.35, sw = CW / 4;
  s.addShape(pres.shapes.LINE, { x: M + 0.15, y, w: CW - 0.3, h: 0, line: { color: C.accent4, width: 1 }, objectName: "timeline" });
  steps.forEach(([when, what], i) => {
    const x = M + i * sw;
    s.addShape(pres.shapes.OVAL, { x: x + 0.05, y: y - 0.12, w: 0.24, h: 0.24, fill: { color: i === 0 ? C.accent1 : C.background1 }, line: { color: i === 0 ? C.accent1 : C.accent3, width: 1.25 }, objectName: `milestone-${i + 1}` });
    tb(s, when, { x, y: y + 0.35, w: sw - 0.3, h: 0.5, fontSize: 18, bold: true, color: C.text1, fontFace: "Cambria" });
    tb(s, what, { x, y: y + 0.9, w: sw - 0.35, h: 1.4, fontSize: 14 });
  });
  card(s, M, 4.85, CW, 1.5, "risks");
  tb(s, [
    { text: "Risks we state openly", options: { bold: true, color: C.text1, breakLine: true, fontFace: "Cambria", fontSize: 17, paraSpaceAfter: 6 } },
    { text: "Synthetic data overstates accuracy, so we already test against real LLMs and will add consented volunteers before the finals. The strongest mimics evade behaviour (33%), but signatures still hold. Camouflaged human account takeover and APP scams remain hard (about 28% caught).", options: {} },
  ], { x: M + 0.35, y: 5.05, w: CW - 0.7, h: 1.2, fontSize: 14 });
}

// ------------------------------------------------------------------ 12. close
{
  const s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Close" });
  s.addText("TEAM STARDUST  ·  TM-74F08D93A9F", { placeholder: "kicker" });
  s.addText("AEGIS-KYA", { placeholder: "title" });
  s.addText("Know the agent. Verify its authority. Protect every transaction.", { placeholder: "subtitle" });
  const team = [
    ["Abhishek Kumar Singh", "Team leader · ML and features"],
    ["Abhinav Rai", "Security and backend"],
    ["Gaurav Singh Rajpoot", "Data and evaluation"],
    ["Naman Singh", "Frontend and visualisation"],
  ];
  const cw = CW / 4;
  team.forEach(([name, role], i) => {
    tb(s, [{ text: name, options: { bold: true, color: C.text1, breakLine: true } }, { text: role, options: { color: C.text2 } }],
      { x: M + i * cw, y: 4.6, w: cw - 0.3, h: 0.9, fontSize: 15, objectName: `member-${i + 1}` });
  });
  tb(s, "Code, data and every result: github.com/positron-nb/starDust_AgenticAI", { x: M, y: 6.1, w: CW, h: 0.4, fontSize: 13, color: C.accent3 });
  s.addNotes("Close on the promise and the team. A working prototype already exists; we are ready to demonstrate it live at the finals.");
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
