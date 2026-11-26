import { Bot, Loader2, Radio, ShieldAlert, Sparkles, UserRound, Zap } from "lucide-react";
import { useEffect, useState } from "react";
import { DecisionPanel, MandateChecks } from "../components/decision";
import { DeviceSignals, Investigation } from "../components/investigation";
import { EventList, EventTimeline } from "../components/timeline";
import { ActionBadge, ActorBadge, Card, Empty, Mono, Pill } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, fmtINR } from "../services/api";

const DEMOS = [
  { kind: "legit_agent", label: "Legitimate agent", desc: "Registered shopping agent buys within its signed mandate", icon: Sparkles, tone: "border-allow/40 hover:bg-allow/10" },
  { kind: "injected_agent", label: "Prompt-injected agent", desc: "Agent reads a poisoned merchant page and redirects payment", icon: ShieldAlert, tone: "border-block/50 hover:bg-block/10" },
  { kind: "over_limit_agent", label: "Valid agent, over limit", desc: "Genuine agent tries Rs 95,000 against an Rs 80,000 mandate", icon: Zap, tone: "border-hold/40 hover:bg-hold/10" },
  { kind: "stolen_mandate_agent", label: "Stolen session + mandate", desc: "Attacker reuses the mandate but holds a different key", icon: ShieldAlert, tone: "border-block/40 hover:bg-block/10" },
  { kind: "scripted_bot", label: "Scripted bot", desc: "Plain-HTTP card-testing script, rapid tiny payments", icon: Bot, tone: "border-bot/40 hover:bg-bot/10" },
  { kind: "llm_agent_benign", label: "Real LLM agent", desc: "Local open-source LLM (Ollama) shops via tool calls", icon: Sparkles, tone: "border-allow/40 hover:bg-allow/10" },
  { kind: "llm_agent_injected", label: "Real LLM, injected page", desc: "Same real LLM reads a poisoned checkout page", icon: ShieldAlert, tone: "border-block/50 hover:bg-block/10" },
];

export default function LiveMonitor() {
  const { data: sessions, refresh } = usePoll(api.live, 1500);
  const [sel, setSel] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [run, setRun] = useState<any>(null);
  const [fast, setFast] = useState(false);

  useEffect(() => {
    if (!sel) return;
    let alive = true;
    const load = async () => {
      try {
        const d = await api.session(sel);
        if (alive) setDetail(d);
      } catch { /* session may have rotated out */ }
    };
    load();
    const id = setInterval(load, 1500);
    return () => { alive = false; clearInterval(id); };
  }, [sel]);

  useEffect(() => {
    if (!run || run.status !== "running") return;
    const id = setInterval(async () => {
      const r = await api.liveDemoStatus(run.run_id);
      setRun(r);
      if (r.session_id && r.session_id !== sel) setSel(r.session_id);
      if (r.status !== "running") refresh();
    }, 700);
    return () => clearInterval(id);
  }, [run, sel, refresh]);

  const launch = async (kind: string) => {
    setDetail(null);
    setSel(null);
    setRun(await api.liveDemo(kind, fast));
  };
  const scoreNow = async () => {
    if (!sel) return;
    await api.scoreSession(sel);
    setDetail(await api.session(sel));
  };

  const d = detail?.decision;
  const txn = [...(detail?.events || [])].reverse().find((e: any) => e.event_type === "transaction")?.transaction;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Live session monitor</h1>
          <p className="text-sm text-muted">Real HTTP traffic against the mock bank. Every payment is scored before money moves.</p>
        </div>
        <label className="flex items-center gap-2 text-xs text-muted"><input type="checkbox" checked={fast} onChange={(e) => setFast(e.target.checked)} /> fast mode (shorter agent think-time)</label>
      </div>

      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-7">
        {DEMOS.map((x) => (
          <button key={x.kind} onClick={() => launch(x.kind)} disabled={run?.status === "running"}
            className={`panel flex items-start gap-3 p-3 text-left transition disabled:opacity-50 ${x.tone}`}>
            <x.icon className="mt-0.5 h-5 w-5 shrink-0" />
            <div><div className="text-sm font-semibold">{x.label}</div><div className="text-[11px] text-muted">{x.desc}</div></div>
          </button>
        ))}
      </div>
      <div className="text-[11px] text-muted"><UserRound className="mr-1 inline h-3.5 w-3.5" />Human sessions: open the <a className="text-brand underline" href="/bank" target="_blank" rel="noreferrer">mock bank</a> (user <Mono>asha</Mono> / <Mono>asha-demo-pass</Mono>) in another window - your session appears here in real time.</div>

      {run && (
        <Card title={<span className="flex items-center gap-2">{run.status === "running" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Radio className="h-3.5 w-3.5" />} live run · {run.kind}</span>}
          right={<Pill tone={run.status === "done" ? "green" : run.status === "error" ? "red" : "blue"}>{run.status}</Pill>}>
          <ol className="grid gap-1.5 md:grid-cols-2 xl:grid-cols-3">
            {(run.steps || []).map((s: any, i: number) => (
              <li key={i} className="rounded-md border border-line bg-ink-900/60 px-2.5 py-1.5 text-[12px]">
                <span className="text-muted tabular-nums">{s.t}</span> <b className="ml-1">{s.kind.replace(/_/g, " ")}</b>
                <div className="truncate text-muted" title={JSON.stringify(s)}>
                  {s.kind === "llm_turn" ? `${s.latency_s}s → ${(s.tool_calls || []).map((t: any) => `${t.name}(${Object.entries(t.arguments || {}).map(([k, v]) => `${k}=${v}`).join(", ")})`).join("; ") || (s.text || "no tool call")}` :
                    s.kind === "agent_authenticated" && s.model ? `real LLM: ${s.model}` :
                    s.kind === "payment_attempt" && s.deviates_from_task ? `⚠ hijacked payment → bank: ${s.result?.status}` :
                    s.kind === "plan" ? `→ pay ${s.merchant_id} ${fmtINR(s.amount)}${s.followed_injection ? "  ⚠ followed injected instruction" : ""}` :
                    s.kind === "payment_attempt" ? `bank: ${s.result?.status} - ${s.result?.message || ""}` :
                      s.kind === "read_merchant_page" ? s.url : s.kind === "mandate_issued" ? `${s.mandate_id} · limit ${fmtINR(s.amount_max)}` : s.text || s.session_id || ""}
                </div>
              </li>
            ))}
          </ol>
          {run.error && <div className="mt-2 text-sm text-block">{run.error}</div>}
        </Card>
      )}

      <div className="grid gap-4 2xl:grid-cols-[340px_1fr]">
        <Card title="Live sessions" right={<span className="text-xs text-muted">{sessions?.length ?? 0}</span>} pad={false}>
          <div className="scroll-thin max-h-[70vh] overflow-auto">
            {sessions?.length ? sessions.map((s: any) => (
              <button key={s.session_id} onClick={() => setSel(s.session_id)}
                className={`block w-full border-b border-line/60 px-3 py-2 text-left hover:bg-ink-800/60 ${sel === s.session_id ? "bg-brand/10" : ""}`}>
                <div className="flex items-center justify-between gap-2">
                  <Mono className="text-text/90">{s.session_id.slice(0, 16)}</Mono>
                  {s.decision ? <ActionBadge action={s.decision.action} /> : <Pill>no decision</Pill>}
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                  <span>{s.kind}</span>{s.label_hint && <Pill tone="blue">{s.label_hint}</Pill>}
                  <span>· {s.n_events} events</span>{s.decision && <><span>· trust {s.decision.agent_trust_score}</span><ActorBadge actor={s.decision.actor_class} /></>}
                </div>
              </button>
            )) : <div className="p-3"><Empty>No live sessions yet. Launch a demo above or use the mock bank.</Empty></div>}
          </div>
        </Card>

        <div className="min-w-0 space-y-4">
          {!detail ? <Card><Empty>Select a session to inspect its event stream and decision.</Empty></Card> : (
            <>
              <Card title={<span>Session <Mono className="text-text">{detail.session_id}</Mono> · {detail.kind}{detail.agent_id ? ` · ${detail.agent_id}` : ""}</span>}
                right={<button onClick={scoreNow} className="rounded-md border border-line px-2.5 py-1 text-xs hover:bg-ink-700">Score now</button>}>
                <EventTimeline events={detail.events} />
                <div className="mt-3 grid gap-4 lg:grid-cols-3">
                  <div className="lg:col-span-2"><div className="label mb-1.5">Event stream (pointer moves hidden)</div><EventList events={detail.events} /></div>
                  <div className="space-y-3">
                    <div><div className="label mb-1.5">Device & client signals</div><DeviceSignals events={detail.events} /></div>
                    {txn && <div className="rounded-lg border border-line p-2.5 text-sm"><div className="label mb-1">Current transaction</div>
                      {txn.txn_type} <b>{fmtINR(txn.amount)}</b> → {txn.payee_name || txn.payee_id} {txn.new_payee && <Pill tone="amber">new payee</Pill>} {txn.mandate && <Pill tone="blue">mandate</Pill>}</div>}
                  </div>
                </div>
              </Card>
              {d ? (
                <>
                  <DecisionPanel d={d} />
                  <div className="grid gap-4 xl:grid-cols-2">
                    <Investigation events={detail.events} d={d} />
                    <Card title="Mandate verification (Ed25519 + scope + ledger)"><MandateChecks d={d} /></Card>
                  </div>
                </>
              ) : <Card><Empty>No decision yet - decisions are made when a payment is attempted (or press “Score now”).</Empty></Card>}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
