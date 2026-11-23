import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtINR } from "../services/api";

const AXIS = { stroke: "#8ea0bf", fontSize: 11 };
const GRID = "#1f2e4d";
const TT = { contentStyle: { background: "#0b1324", border: "1px solid #1f2e4d", borderRadius: 8, fontSize: 12 }, labelStyle: { color: "#e6edf7" } };
export const SERIES = ["#38bdf8", "#34d399", "#fbbf24", "#c084fc", "#f43f5e", "#818cf8"];

export function ConfusionMatrix({ labels, matrix }: { labels: string[]; matrix: number[][] }) {
  const max = Math.max(1, ...matrix.flat());
  const short: Record<string, string> = { human: "Human", scripted_bot: "Bot", llm_agent: "LLM agent" };
  return (
    <div className="inline-block">
      <div className="ml-24 mb-1 text-center text-[11px] text-muted">predicted</div>
      <table className="text-sm">
        <thead>
          <tr><th />{labels.map((l) => <th key={l} className="px-2 pb-1 text-[11px] font-medium text-muted">{short[l] || l}</th>)}</tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => {
            const rs = row.reduce((a, b) => a + b, 0) || 1;
            return (
              <tr key={i}>
                <td className="pr-2 text-right text-[11px] text-muted">{short[labels[i]] || labels[i]}</td>
                {row.map((v, j) => (
                  <td key={j} className="p-0.5">
                    <div className="flex h-16 w-20 flex-col items-center justify-center rounded-md text-center"
                      style={{ background: i === j ? `rgba(52,211,153,${0.12 + 0.7 * v / max})` : `rgba(244,63,94,${v ? 0.1 + 0.6 * v / max : 0.04})` }}>
                      <div className="text-base font-semibold tabular-nums">{v}</div>
                      <div className="text-[10px] text-text/70">{((v / rs) * 100).toFixed(1)}%</div>
                    </div>
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="mt-1 text-[11px] text-muted">rows = actual class</div>
    </div>
  );
}

export function CostBars({ data, height = 260 }: { data: { name: string; cost: number; highlight?: boolean }[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ left: 10, right: 70 }}>
        <CartesianGrid stroke={GRID} horizontal={false} />
        <XAxis type="number" scale="log" domain={["auto", "auto"]} {...AXIS} tickFormatter={(v) => fmtINR(v)} />
        <YAxis type="category" dataKey="name" width={190} {...AXIS} />
        <Tooltip {...TT} formatter={(v: any) => fmtINR(v as number)} />
        <Bar dataKey="cost" radius={[0, 4, 4, 0]} label={{ position: "right", fill: "#e6edf7", fontSize: 11, formatter: (v: any) => fmtINR(v) }}>
          {data.map((d, i) => <Cell key={i} fill={d.highlight ? "#38bdf8" : "#3b4f78"} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Curves({ curves, kind, height = 280 }: { curves: Record<string, { roc: number[][]; pr: number[][] }>; kind: "roc" | "pr"; height?: number }) {
  const names = Object.keys(curves);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart margin={{ top: 5, right: 10, bottom: 10 }}>
        <CartesianGrid stroke={GRID} />
        <XAxis type="number" dataKey="x" domain={[0, 1]} {...AXIS} label={{ value: kind === "roc" ? "false positive rate" : "recall", position: "insideBottom", offset: -4, fill: "#8ea0bf", fontSize: 11 }} />
        <YAxis type="number" domain={[0, 1]} {...AXIS} />
        <Tooltip {...TT} formatter={(v: any) => Number(v).toFixed(3)} />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        {names.map((n, i) => (
          <Line key={n} name={n} data={curves[n][kind].map(([x, y]) => ({ x, y }))} dataKey="y" dot={false} strokeWidth={n.startsWith("AEGIS") ? 2.6 : 1.4}
            stroke={n.startsWith("AEGIS") ? "#38bdf8" : SERIES[(i + 1) % SERIES.length]} type="linear" isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function LatencyHistogram({ edges, counts, p50, p95, height = 220 }: { edges: number[]; counts: number[]; p50: number; p95: number; height?: number }) {
  const data = counts.map((c, i) => ({ ms: (edges[i] + edges[i + 1]) / 2, c }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 10, right: 10, bottom: 10 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="ms" {...AXIS} tickFormatter={(v) => `${Number(v).toFixed(0)}`} label={{ value: "ms", position: "insideBottomRight", offset: -2, fill: "#8ea0bf", fontSize: 11 }} />
        <YAxis {...AXIS} />
        <Tooltip {...TT} labelFormatter={(v) => `${Number(v).toFixed(1)} ms`} />
        <Bar dataKey="c" fill="#38bdf8" name="sessions" />
        <ReferenceLine x={data.reduce((a, d) => (Math.abs(d.ms - p50) < Math.abs(a - p50) ? d.ms : a), data[0]?.ms ?? 0)} stroke="#34d399" strokeDasharray="4 3" label={{ value: `p50 ${p50.toFixed(1)}`, fill: "#34d399", fontSize: 11, position: "top" }} />
        <ReferenceLine x={data.reduce((a, d) => (Math.abs(d.ms - p95) < Math.abs(a - p95) ? d.ms : a), data[0]?.ms ?? 0)} stroke="#fbbf24" strokeDasharray="4 3" label={{ value: `p95 ${p95.toFixed(1)}`, fill: "#fbbf24", fontSize: 11, position: "top" }} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function SimpleBars({ data, keys, height = 240, domain = [0, 1], pctAxis = true }: { data: any[]; keys: { key: string; name: string; color: string }[]; height?: number; domain?: [number, number]; pctAxis?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 10, right: 10, bottom: 10 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="name" {...AXIS} interval={0} tick={{ fontSize: 10.5, fill: "#8ea0bf" }} />
        <YAxis domain={domain} {...AXIS} tickFormatter={(v) => (pctAxis ? `${Math.round(v * 100)}%` : v)} />
        <Tooltip {...TT} formatter={(v: any) => (pctAxis ? `${(Number(v) * 100).toFixed(1)}%` : v)} />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        {keys.map((k) => <Bar key={k.key} dataKey={k.key} name={k.name} fill={k.color} radius={[3, 3, 0, 0]} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}
