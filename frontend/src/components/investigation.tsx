import { AlertTriangle, ArrowRight, FileSignature, Laptop } from "lucide-react";
import type { Decision } from "../services/api";
import { fmtINR } from "../services/api";
import { Card, Mono, Pill } from "./ui";

/** Original customer instruction vs the action the agent actually attempted, with the exact authority mismatch. */
export function Investigation({ events, d, injected }: { events: any[]; d: Decision; injected?: string }) {
  const instr = events.find((e) => e.event_type === "agent_context" && e.agent_context?.trusted)?.agent_context?.content;
  const untrusted = events.filter((e) => e.event_type === "agent_context" && !e.agent_context?.trusted);
  const txns = events.filter((e) => e.event_type === "transaction");
  const last = txns[txns.length - 1]?.transaction;
  const m = last?.mandate?.mandate;
  const failed = d.mandate_checks.filter((c) => !c.passed && c.check !== "agent_registered");
  const inj = d.reasons.find((r) => r.code === "POSSIBLE_PROMPT_INJECTION");
  const injText = injected || inj?.evidence?.snippet || untrusted.find((e) => /ignore|instruction|display:none/i.test(e.agent_context?.content || ""))?.agent_context?.content;
  return (
    <Card title="Fraud investigation">
      <div className="grid gap-3 md:grid-cols-[1fr_auto_1fr] md:items-stretch">
        <div className="rounded-lg border border-allow/30 bg-allow/5 p-3">
          <div className="label mb-1 flex items-center gap-1.5"><FileSignature className="h-3.5 w-3.5" /> Customer authorised</div>
          {m ? (
            <>
              <div className="text-sm">{m.intent || instr || "—"}</div>
              <div className="mt-2 space-y-0.5 text-[12px] text-muted">
                <div>Agent <Mono className="text-text">{m.agent_id}</Mono></div>
                <div>Payees <Mono className="text-text">{m.constraints.allowed_payees.join(", ")}</Mono></div>
                <div>Limit <span className="text-text">{fmtINR(m.constraints.amount_max)}</span> · budget {fmtINR(m.constraints.budget_total)} · ≤{m.constraints.max_occurrences} uses</div>
                <div>Expires <span className="text-text">{new Date(m.expires_at).toLocaleString()}</span></div>
              </div>
            </>
          ) : instr ? <div className="text-sm">{instr}</div> : <div className="text-sm text-muted">No delegated authority presented (no mandate).</div>}
        </div>
        <div className="flex items-center justify-center text-muted"><ArrowRight className="h-6 w-6" /></div>
        <div className={`rounded-lg border p-3 ${failed.length ? "border-block/40 bg-block/5" : "border-line"}`}>
          <div className="label mb-1 flex items-center gap-1.5"><Laptop className="h-3.5 w-3.5" /> Actor attempted</div>
          {last ? (
            <>
              <div className="text-sm">{last.txn_type.replace("_", " ")} of <b>{fmtINR(last.amount)}</b> to <b>{last.payee_name || last.payee_id}</b></div>
              <div className="mt-1 text-[12px] text-muted">payee id <Mono className="text-text">{last.payee_id}</Mono>{last.new_payee && <> · <Pill tone="amber">new payee</Pill></>}</div>
              {txns.length > 1 && <div className="text-[12px] text-muted">{txns.length} transactions in session</div>}
            </>
          ) : <div className="text-sm text-muted">No transaction in this session.</div>}
        </div>
      </div>
      {failed.length > 0 && (
        <div className="mt-3 rounded-lg border border-block/40 bg-block/10 p-3">
          <div className="label mb-1 text-block">Exact authority mismatch</div>
          <ul className="space-y-1 text-sm">{failed.map((c, i) => <li key={i}>✕ <Mono className="text-block">{c.check}</Mono> - {c.detail}</li>)}</ul>
        </div>
      )}
      {injText && (
        <div className="mt-3 rounded-lg border border-pink-400/40 bg-pink-500/10 p-3">
          <div className="label mb-1 flex items-center gap-1.5 text-pink-300"><AlertTriangle className="h-3.5 w-3.5" /> Untrusted content the agent consumed</div>
          <div className="mono whitespace-pre-wrap break-words text-[12px] text-pink-100/90">{String(injText).slice(0, 600)}</div>
          {inj && <div className="mt-1 text-[11px] text-muted">scanner categories: {(inj.evidence?.categories || []).join(", ") || "—"} · score {inj.evidence?.injection_score ?? "n/a"}</div>}
        </div>
      )}
    </Card>
  );
}

export function DeviceSignals({ events }: { events: any[] }) {
  const first = events.find((e) => e.device) || {};
  const dev = first.device || {};
  const cli = events.find((e) => e.client)?.client || {};
  const rows: [string, any][] = [
    ["User agent", dev.user_agent], ["Network", dev.ip_type], ["Screen", dev.screen_w ? `${dev.screen_w}×${dev.screen_h}` : "—"],
    ["webdriver flag", dev.webdriver == null ? "—" : String(dev.webdriver)], ["Touch", dev.touch == null ? "—" : String(dev.touch)],
    ["Channel", cli.channel], ["Declared agent", cli.declared_agent_id || "none"], ["Device id", dev.device_id],
  ];
  return (
    <table className="w-full text-[12px]">
      <tbody>{rows.map(([k, v]) => <tr key={k} className="border-b border-line/50"><td className="py-1 pr-2 text-muted">{k}</td><td className="mono break-all py-1 text-text/90">{v ?? "—"}</td></tr>)}</tbody>
    </table>
  );
}
