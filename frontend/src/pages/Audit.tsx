import { Link2, ShieldCheck, ShieldX } from "lucide-react";
import { ActionBadge, Card, Empty, Mono } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";

export default function Audit() {
  const { data } = usePoll(() => api.audit(100), 3000);
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Audit trail</h1>
        <p className="text-sm text-muted">Append-only, SHA-256 hash-chained decision log. Raw behavioural telemetry is not retained in the audit record - only a digest of the scored input.</p>
      </div>
      <Card title="Chain integrity">
        {data ? (
          <div className="flex items-center gap-3">
            {data.chain_valid ? <ShieldCheck className="h-8 w-8 text-allow" /> : <ShieldX className="h-8 w-8 text-block" />}
            <div><div className="text-lg font-semibold">{data.chain_valid ? "Chain verified" : "Chain BROKEN - tampering detected"}</div>
              <div className="text-sm text-muted">{data.records} records verified from genesis</div></div>
          </div>
        ) : "…"}
      </Card>
      <Card title="Most recent records" pad={false}>
        {data?.tail?.length ? (
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full text-[12px]">
              <thead><tr className="border-b border-line text-left uppercase tracking-wider text-muted"><th className="px-3 py-2">time</th><th>session</th><th>actor</th><th>trust</th><th>action</th><th>basis</th><th>reasons</th><th>input digest</th><th className="pr-3">hash ← prev</th></tr></thead>
              <tbody>{data.tail.map((r: any) => (
                <tr key={r.hash} className="border-b border-line/50">
                  <td className="px-3 py-1.5 text-muted">{new Date(r.ts_ms).toLocaleTimeString()}</td>
                  <td><Mono>{r.session_id.slice(0, 14)}</Mono></td><td>{r.actor_class}</td><td>{r.trust}</td><td><ActionBadge action={r.action} /></td>
                  <td className="text-muted">{r.basis}</td><td><Mono className="text-muted">{r.reason_codes.slice(0, 3).join(", ")}</Mono></td>
                  <td><Mono className="text-muted">{r.input_sha256.slice(0, 10)}…</Mono></td>
                  <td className="pr-3"><Mono className="text-brand">{r.hash.slice(0, 8)}</Mono> <Link2 className="inline h-3 w-3 text-muted" /> <Mono className="text-muted">{r.prev_hash.slice(0, 8)}</Mono></td>
                </tr>))}</tbody>
            </table>
          </div>
        ) : <div className="p-4"><Empty>No audit records yet.</Empty></div>}
      </Card>
    </div>
  );
}
