import { useMemo } from "react";
import { fmtINR } from "../services/api";
import { Mono } from "./ui";

export const LANES = ["page_view", "click", "pointer_move", "scroll", "keystroke", "form_submit", "api_call", "agent_context", "transaction"] as const;
const LANE_COLOR: Record<string, string> = {
  page_view: "#818cf8", click: "#60a5fa", pointer_move: "#334f7e", scroll: "#22d3ee", keystroke: "#a3e635",
  form_submit: "#fbbf24", api_call: "#94a3b8", agent_context: "#f472b6", transaction: "#f43f5e",
};

export function EventTimeline({ events, upTo, height = 210 }: { events: any[]; upTo?: number; height?: number }) {
  const shown = upTo == null ? events : events.slice(0, upTo);
  const { t0, span } = useMemo(() => {
    if (!events.length) return { t0: 0, span: 1 };
    const t0 = events[0].timestamp;
    return { t0, span: Math.max(1, events[events.length - 1].timestamp - t0) };
  }, [events]);
  const W = 1000, padL = 96, laneH = (height - 26) / LANES.length;
  const x = (t: number) => padL + ((t - t0) / span) * (W - padL - 10);
  return (
    <svg viewBox={`0 0 ${W} ${height}`} className="h-auto w-full" role="img" aria-label="Session event timeline">
      {LANES.map((l, i) => (
        <g key={l}>
          <rect x={padL} y={i * laneH + 2} width={W - padL - 6} height={laneH - 4} rx={4} fill="#0e1830" />
          <text x={padL - 8} y={i * laneH + laneH / 2 + 4} textAnchor="end" fontSize="11" fill="#8ea0bf">{l}</text>
        </g>
      ))}
      {shown.map((e, i) => {
        const li = LANES.indexOf(e.event_type);
        if (li < 0) return null;
        const big = e.event_type === "transaction" || e.event_type === "agent_context";
        const y = li * laneH + laneH / 2;
        return big
          ? <circle key={i} cx={x(e.timestamp)} cy={y} r={6} fill={LANE_COLOR[e.event_type]} stroke="#fff" strokeWidth={1.2} />
          : <rect key={i} x={x(e.timestamp) - 1} y={y - laneH / 2 + 5} width={2} height={laneH - 10} fill={LANE_COLOR[e.event_type]} />;
      })}
      <text x={padL} y={height - 4} fontSize="10" fill="#8ea0bf">0 s</text>
      <text x={W - 10} y={height - 4} fontSize="10" fill="#8ea0bf" textAnchor="end">{(span / 1000).toFixed(1)} s</text>
    </svg>
  );
}

export function describe(e: any): string {
  switch (e.event_type) {
    case "page_view": return `viewed ${e.page}`;
    case "click": return `click ${e.target ?? ""}${e.dx_center != null ? ` (offset ${Math.hypot(e.dx_center, e.dy_center).toFixed(1)}px)` : ""}`;
    case "keystroke": return `key ${e.key_class ?? ""} in ${e.field ?? "?"}${e.hold_ms != null ? ` hold ${e.hold_ms}ms` : ""}`;
    case "form_submit": return `submit ${e.target ?? e.page} (${e.fields_filled ?? 0} fields)`;
    case "api_call": return `${e.method} ${e.endpoint} → ${e.status}${e.auth_result ? ` (${e.auth_result})` : ""}`;
    case "pointer_move": return `pointer (${Math.round(e.x)}, ${Math.round(e.y)})`;
    case "scroll": return `scroll ${e.scroll_dy}`;
    case "agent_context": return `${e.agent_context?.trusted ? "trusted" : "UNTRUSTED"} ${e.agent_context?.source}: “${(e.agent_context?.content || "").slice(0, 90)}…”`;
    case "transaction": {
      const t = e.transaction || {};
      return `${t.txn_type} ${fmtINR(t.amount)} → ${t.payee_name || t.payee_id}${t.mandate ? " [mandate attached]" : ""}`;
    }
    default: return e.event_type;
  }
}

export function EventList({ events, upTo, max = 60 }: { events: any[]; upTo?: number; max?: number }) {
  const shown = (upTo == null ? events : events.slice(0, upTo)).filter((e) => e.event_type !== "pointer_move");
  const tail = shown.slice(-max);
  const t0 = events[0]?.timestamp ?? 0;
  return (
    <div className="scroll-thin max-h-80 overflow-auto rounded-lg border border-line bg-ink-950/60">
      <table className="w-full text-[12px]">
        <tbody>
          {tail.map((e, i) => (
            <tr key={i} className={`border-b border-line/60 ${e.event_type === "transaction" ? "bg-block/10" : e.event_type === "agent_context" && !e.agent_context?.trusted ? "bg-pink-500/10" : ""}`}>
              <td className="w-16 px-2 py-1 text-right text-muted tabular-nums">{((e.timestamp - t0) / 1000).toFixed(2)}s</td>
              <td className="w-28 px-2 py-1"><Mono>{e.event_type}</Mono></td>
              <td className="px-2 py-1 text-text/85">{describe(e)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
