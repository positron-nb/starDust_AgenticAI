import { CheckCircle2, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import type { Decision, Reason } from "../services/api";
import { fmtINR } from "../services/api";
import { ACTION_STYLE, ACTOR_STYLE, ActionBadge, ActorBadge, Card, Mono, Pill, trustColor } from "./ui";

export function TrustGauge({ value, size = 168 }: { value: number; size?: number }) {
  const r = size / 2 - 14;
  const c = Math.PI * r; // half circle
  const frac = Math.max(0, Math.min(1, value / 100));
  const col = trustColor(value);
  return (
    <svg width={size} height={size / 2 + 26} viewBox={`0 0 ${size} ${size / 2 + 26}`} role="img" aria-label={`Agent trust score ${value} of 100`}>
      <path d={`M 14 ${size / 2} A ${r} ${r} 0 0 1 ${size - 14} ${size / 2}`} fill="none" stroke="#1f2e4d" strokeWidth="14" strokeLinecap="round" />
      <path d={`M 14 ${size / 2} A ${r} ${r} 0 0 1 ${size - 14} ${size / 2}`} fill="none" stroke={col} strokeWidth="14" strokeLinecap="round"
        strokeDasharray={`${c * frac} ${c}`} style={{ transition: "stroke-dasharray .6s ease" }} />
      <text x={size / 2} y={size / 2 - 4} textAnchor="middle" fontSize="38" fontWeight="700" fill={col}>{value}</text>
      <text x={size / 2} y={size / 2 + 18} textAnchor="middle" fontSize="11" fill="#8ea0bf" letterSpacing="1.5">TRUST / 100</text>
    </svg>
  );
}

export function ProbBars({ probs }: { probs: Record<string, number> }) {
  const order = ["human", "scripted_bot", "llm_agent"] as const;
  return (
    <div className="space-y-2">
      {order.map((k) => (
        <div key={k}>
          <div className="mb-1 flex justify-between text-xs"><span className="text-muted">{ACTOR_STYLE[k].label}</span><span className="tabular-nums">{((probs[k] || 0) * 100).toFixed(1)}%</span></div>
          <div className="h-2 rounded bg-ink-700"><div className="h-2 rounded transition-all" style={{ width: `${(probs[k] || 0) * 100}%`, background: ACTOR_STYLE[k].hex }} /></div>
        </div>
      ))}
    </div>
  );
}

const SEV: Record<string, string> = { critical: "text-block", high: "text-hold", medium: "text-stepup", low: "text-muted", info: "text-brand" };

export function ReasonList({ reasons, limit = 10 }: { reasons: Reason[]; limit?: number }) {
  return (
    <ol className="space-y-2">
      {reasons.slice(0, limit).map((r, i) => (
        <li key={r.code} className="flex gap-3 rounded-lg border border-line bg-ink-900/60 p-2.5">
          <div className="mt-0.5 w-5 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <Mono className={r.direction === "trust" ? "text-allow" : SEV[r.severity] || ""}>{r.code}</Mono>
              <Pill tone={r.direction === "trust" ? "green" : r.severity === "critical" ? "red" : r.severity === "high" ? "amber" : "slate"}>{r.direction === "trust" ? "trust" : r.severity}</Pill>
            </div>
            <div className="mt-1 text-[13px] leading-snug text-text/90">{r.message}</div>
            {r.evidence && Object.keys(r.evidence).length > 0 && (
              <div className="mt-1 truncate text-[11px] text-muted" title={JSON.stringify(r.evidence)}>
                {Object.entries(r.evidence).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length)).slice(0, 4)
                  .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ")}
              </div>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function MandateChecks({ d }: { d: Decision }) {
  if (!d.mandate_checks?.length) return <div className="text-sm text-muted">No mandate presented with this session.</div>;
  return (
    <ul className="grid gap-1.5 sm:grid-cols-2">
      {d.mandate_checks.map((c, i) => (
        <li key={i} className="flex items-start gap-2 rounded-md border border-line bg-ink-900/50 px-2 py-1.5" title={c.detail}>
          {c.passed ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-allow" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-block" />}
          <div className="min-w-0">
            <Mono className="text-muted">{c.check}</Mono>
            <div className={`text-[12px] leading-snug ${c.passed ? "text-text/80" : "text-block"}`}>{c.detail}</div>
          </div>
        </li>
      ))}
    </ul>
  );
}

const COMP_LABEL: Record<string, string> = {
  delegation_validity: "Delegation validity", mandate_scope: "Mandate scope", behavioural_consistency: "Behavioural safety",
  transaction_risk: "Transaction safety", provenance: "Provenance",
};

export function Components({ c }: { c: Record<string, number | null> }) {
  return (
    <div className="space-y-2">
      {Object.entries(COMP_LABEL).map(([k, label]) => {
        const v = c[k];
        return (
          <div key={k}>
            <div className="mb-1 flex justify-between text-xs"><span className="text-muted">{label}</span><span className="tabular-nums">{v == null ? "n/a" : Math.round(v)}</span></div>
            <div className="h-1.5 rounded bg-ink-700">{v != null && <div className="h-1.5 rounded" style={{ width: `${v}%`, background: trustColor(v) }} />}</div>
          </div>
        );
      })}
    </div>
  );
}

export function CostTable({ d }: { d: Decision }) {
  const best = Object.entries(d.expected_costs).sort((a, b) => a[1] - b[1])[0]?.[0];
  return (
    <div>
      <div className="mb-2 text-xs text-muted">Exposure {fmtINR(d.exposure_amount)} · P(fraud) {(d.fraud_probability * 100).toFixed(1)}%</div>
      <div className="grid grid-cols-4 gap-1.5">
        {(["allow", "step_up", "hold", "block"] as const).map((a) => (
          <div key={a} className={`rounded-md border p-2 text-center ${a === d.action ? "border-brand bg-brand/10" : "border-line"}`}>
            <div className="text-[10px] font-bold tracking-wider" style={{ color: ACTION_STYLE[a].hex }}>{ACTION_STYLE[a].label}</div>
            <div className="mt-0.5 text-sm tabular-nums">{fmtINR(d.expected_costs[a])}</div>
            {a === best && d.decision_basis === "expected_cost" && <div className="text-[10px] text-brand">min cost</div>}
          </div>
        ))}
      </div>
      <div className="mt-2 text-[11px] text-muted">
        Basis: <span className="text-text">{d.decision_basis === "security_gate" ? "deterministic security gate (mandate failure) - ML cannot override" : "minimum expected cost under the official cost matrix"}</span>
      </div>
    </div>
  );
}

export function DecisionHeader({ d }: { d: Decision }) {
  const blocked = d.action === "block";
  return (
    <div className="flex flex-wrap items-center gap-5">
      <TrustGauge value={d.agent_trust_score} />
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <div className={`rounded-xl p-2 ${blocked ? "bg-block/15 pulse-block" : "bg-allow/10"}`}>
            {blocked ? <ShieldAlert className="h-7 w-7 text-block" /> : <ShieldCheck className="h-7 w-7 text-allow" />}
          </div>
          <ActionBadge action={d.action} big />
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm"><span className="text-muted">Actor</span><ActorBadge actor={d.actor_class} />{d.declared_agent && <Pill tone="blue">declared agent</Pill>}</div>
        <div className="text-sm"><span className="text-muted">Mandate</span> <Pill tone={d.mandate_status === "valid" ? "green" : d.mandate_status === "not_presented" ? "slate" : "red"}>{d.mandate_status.replace(/_/g, " ")}</Pill></div>
        <div className="text-xs text-muted">Scored in <span className="text-text tabular-nums">{d.scoring_latency_ms.toFixed(1)} ms</span> · {d.model_version}</div>
      </div>
    </div>
  );
}

export function Counterfactual({ d }: { d: Decision }) {
  const cf = d.counterfactual_without_mandate;
  if (!cf) return null;
  const changed = cf.action !== d.action;
  return (
    <div className={`rounded-lg border p-3 ${changed ? "border-stepup/50 bg-stepup/5" : "border-line"}`}>
      <div className="label mb-1">Counterfactual - without mandate verification</div>
      <div className="flex items-center gap-2 text-sm">
        ML-only decision: <ActionBadge action={cf.action} /> <span className="text-muted">trust {cf.agent_trust_score} · P(fraud) {(cf.fraud_probability * 100).toFixed(1)}%</span>
      </div>
      {changed && <div className="mt-1 text-xs text-stepup">Mandate verification changed the outcome for this session.</div>}
    </div>
  );
}

export function DecisionPanel({ d, compact = false }: { d: Decision; compact?: boolean }) {
  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <Card title="Decision" className="xl:col-span-2">
        <DecisionHeader d={d} />
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div><div className="label mb-2">Actor probabilities</div><ProbBars probs={d.actor_probabilities} /></div>
          <div><div className="label mb-2">Trust evidence</div><Components c={d.trust_components} /></div>
        </div>
        {!compact && <div className="mt-4"><div className="label mb-2">Expected cost by action</div><CostTable d={d} /></div>}
        {!compact && <div className="mt-3"><Counterfactual d={d} /></div>}
      </Card>
      <Card title="Ranked reason codes" className="xl:col-span-3" right={<span className="text-xs text-muted">{d.reason_codes.length} reasons</span>}>
        <ReasonList reasons={d.reasons} limit={compact ? 6 : 10} />
      </Card>
    </div>
  );
}
