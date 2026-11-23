import { Ban, Bot, Gauge, ShieldAlert, ShieldCheck, Timer, Users, Wallet } from "lucide-react";
import { Fragment, useState } from "react";
import { useNavigate } from "react-router-dom";
import { DecisionPanel } from "../components/decision";
import { ACTOR_STYLE, ActionBadge, ActorBadge, Card, Empty, Kpi, Mono } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, fmtINR } from "../services/api";

export default function Overview() {
  const { data: ov } = usePoll(api.overview, 2500);
  const { data: decs } = usePoll(() => api.decisions(30), 2500);
  const { data: metrics } = usePoll(api.metrics, 0);
  const [open, setOpen] = useState<number | null>(null);
  const nav = useNavigate();
  const live = ov?.live;
  const M = metrics?.metrics;
  const L = metrics?.latency;
  const cost = M?.expected_cost?.test;
  const dist = live?.actor_distribution || {};
  const totalActors = Object.values(dist).reduce((a: number, b: any) => a + (b as number), 0) as number;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Security overview</h1>
          <p className="text-sm text-muted">Know the agent. Verify its authority. Protect every transaction.</p>
        </div>
        <button onClick={() => nav("/console/live")} className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-ink-950 hover:bg-brand/90">Open live monitor →</button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Kpi label="Sessions scored" value={live?.sessions_scored ?? "—"} sub={`${live?.decisions ?? 0} decisions`} icon={<Users className="h-4 w-4" />} />
        <Kpi label="Transactions" value={live?.transactions_analysed ?? "—"} sub="analysed live" icon={<Wallet className="h-4 w-4" />} />
        <Kpi label="Fraud attempts" value={live?.fraud_attempts_detected ?? "—"} sub="held or blocked" tone="text-hold" icon={<ShieldAlert className="h-4 w-4" />} />
        <Kpi label="Blocked" value={live?.blocked ?? "—"} tone="text-block" icon={<Ban className="h-4 w-4" />} />
        <Kpi label="Avg trust" value={live?.avg_trust ?? "—"} sub="0-100, higher safer" icon={<ShieldCheck className="h-4 w-4" />} />
        <Kpi label="Live p50 / p95" value={live?.latency_p50_ms != null ? `${live.latency_p50_ms} / ${live.latency_p95_ms}` : "—"} sub="ms, server-side" icon={<Timer className="h-4 w-4" />} />
        <Kpi label="Benchmark p95" value={L?.engine?.p95 != null ? `${L.engine.p95.toFixed(1)} ms` : "—"} sub={`budget 100 ms · n=${L?.engine?.n ?? "—"}`} tone="text-allow" icon={<Gauge className="h-4 w-4" />} />
        <Kpi label="Test macro-F1" value={M?.actor_detection?.test_all?.macro_f1 ?? "—"} sub={`ROC-AUC ${M?.malicious_detection?.["AEGIS-KYA full pipeline"]?.test_all?.roc_auc ?? "—"}`} icon={<Bot className="h-4 w-4" />} />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Live actor distribution">
          {totalActors ? (
            <div className="space-y-3">
              {(["human", "scripted_bot", "llm_agent"] as const).map((k) => (
                <div key={k}>
                  <div className="mb-1 flex justify-between text-sm"><ActorBadge actor={k} /><span className="tabular-nums">{dist[k] || 0}</span></div>
                  <div className="h-2 rounded bg-ink-700"><div className="h-2 rounded" style={{ width: `${((dist[k] || 0) / totalActors) * 100}%`, background: ACTOR_STYLE[k].hex }} /></div>
                </div>
              ))}
              <div className="pt-1 text-xs text-muted">Actions: {Object.entries(live?.actions || {}).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>
            </div>
          ) : <Empty>No live decisions yet - run a scenario or a live demo.</Empty>}
        </Card>
        <Card title="Expected cost per 1,000 sessions (held-out test)" className="xl:col-span-2">
          {cost ? (
            <div className="grid gap-2 sm:grid-cols-5">
              {[["Allow-all", cost.allow_all], ["Rule-based", cost.rule_based], ["Mandate-only", cost["mandate_only (gates, else allow)"]],
                ["ML-only", cost["ml_only (no mandate, val-tuned cost policy)"]], ["AEGIS-KYA", cost["AEGIS-KYA full"]]].map(([n, c]: any) => (
                <div key={n} className={`rounded-lg border p-3 ${n === "AEGIS-KYA" ? "border-brand bg-brand/10" : "border-line"}`}>
                  <div className="label">{n}</div>
                  <div className="mt-1 text-lg font-semibold tabular-nums">{fmtINR(c?.expected_cost_per_1000)}</div>
                  <div className="text-[11px] text-muted">legit friction {((c?.legit_friction_rate ?? 0) * 100).toFixed(1)}%</div>
                </div>
              ))}
            </div>
          ) : <Empty>Run scripts/evaluate_models.py to populate offline metrics.</Empty>}
          <div className="mt-2 text-[11px] text-muted">Official Perfios cost matrix; synthetic held-out test split ({M?.n_test ?? "—"} sessions incl. unseen framework and unseen attack). See Model evaluation for hard-mode and camouflage stress tests.</div>
        </Card>
      </div>

      <Card title="Recent decisions" right={<span className="text-xs text-muted">click a row for the full explanation</span>} pad={false}>
        {decs?.length ? (
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left text-[11px] uppercase tracking-wider text-muted">
                <th className="px-4 py-2">Time</th><th className="px-2">Source</th><th className="px-2">Session</th><th className="px-2">Actor</th>
                <th className="px-2">Trust</th><th className="px-2">Action</th><th className="px-2">Top reasons</th><th className="px-2 text-right pr-4">Latency</th></tr></thead>
              <tbody>
                {decs.map((d: any, i: number) => (
                  <Fragment key={i}>
                    <tr onClick={() => setOpen(open === i ? null : i)} className="cursor-pointer border-b border-line/60 hover:bg-ink-800/60">
                      <td className="px-4 py-2 text-muted tabular-nums">{new Date(d.ts_ms).toLocaleTimeString()}</td>
                      <td className="px-2 text-xs">{d.label_hint || d.source}</td>
                      <td className="px-2"><Mono className="text-muted">{d.response.session_id.slice(0, 14)}</Mono></td>
                      <td className="px-2"><ActorBadge actor={d.response.actor_class} /></td>
                      <td className="px-2 tabular-nums">{d.response.agent_trust_score}</td>
                      <td className="px-2"><ActionBadge action={d.response.action} /></td>
                      <td className="px-2"><Mono className="text-muted">{d.response.reason_codes.slice(0, 3).join(", ")}</Mono></td>
                      <td className="px-2 pr-4 text-right tabular-nums text-muted">{d.response.scoring_latency_ms.toFixed(1)} ms</td>
                    </tr>
                    {open === i && <tr><td colSpan={8} className="bg-ink-950/50 p-4"><DecisionPanel d={d.response} /></td></tr>}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="p-4"><Empty>No decisions yet.</Empty></div>}
      </Card>
    </div>
  );
}
