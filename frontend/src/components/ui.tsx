import type { ReactNode } from "react";
import type { Action, Actor } from "../services/api";

export function Card({ title, right, children, className = "", pad = true }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={`panel ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
          <div className="label">{title}</div>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Kpi({ label, value, sub, tone = "text-text", icon }: { label: string; value: ReactNode; sub?: ReactNode; tone?: string; icon?: ReactNode }) {
  return (
    <div className="panel p-4">
      <div className="flex items-center justify-between">
        <div className="label">{label}</div>
        <div className="text-muted">{icon}</div>
      </div>
      <div className={`mt-2 text-2xl font-semibold tabular-nums ${tone}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-muted">{sub}</div>}
    </div>
  );
}

export const ACTION_STYLE: Record<Action, { label: string; cls: string; hex: string }> = {
  allow: { label: "ALLOW", cls: "bg-allow/15 text-allow ring-allow/40", hex: "#34d399" },
  step_up: { label: "STEP-UP", cls: "bg-stepup/15 text-stepup ring-stepup/40", hex: "#fbbf24" },
  hold: { label: "HOLD", cls: "bg-hold/15 text-hold ring-hold/40", hex: "#fb923c" },
  block: { label: "BLOCK", cls: "bg-block/15 text-block ring-block/40", hex: "#f43f5e" },
};
export const ACTOR_STYLE: Record<Actor, { label: string; cls: string; hex: string }> = {
  human: { label: "Human", cls: "bg-human/15 text-human ring-human/40", hex: "#60a5fa" },
  scripted_bot: { label: "Scripted bot", cls: "bg-bot/15 text-bot ring-bot/40", hex: "#c084fc" },
  llm_agent: { label: "LLM agent", cls: "bg-agent/15 text-agent ring-agent/40", hex: "#2dd4bf" },
};

export function ActionBadge({ action, big = false }: { action: Action; big?: boolean }) {
  const s = ACTION_STYLE[action] || ACTION_STYLE.allow;
  return <span className={`inline-flex items-center rounded-md ring-1 font-bold tracking-wider ${s.cls} ${big ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-[11px]"}`}>{s.label}</span>;
}

export function ActorBadge({ actor }: { actor: Actor }) {
  const s = ACTOR_STYLE[actor] || ACTOR_STYLE.human;
  return <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ${s.cls}`}>{s.label}</span>;
}

export function Pill({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "green" | "red" | "amber" | "blue" }) {
  const t = {
    slate: "bg-ink-700 text-muted",
    green: "bg-allow/15 text-allow",
    red: "bg-block/15 text-block",
    amber: "bg-stepup/15 text-stepup",
    blue: "bg-brand/15 text-brand",
  }[tone];
  return <span className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium ${t}`}>{children}</span>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="flex h-full min-h-24 items-center justify-center rounded-lg border border-dashed border-line p-6 text-sm text-muted">{children}</div>;
}

export function Mono({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`mono text-[12px] ${className}`}>{children}</span>;
}

export function trustColor(t: number) {
  if (t >= 75) return "#34d399";
  if (t >= 50) return "#fbbf24";
  if (t >= 25) return "#fb923c";
  return "#f43f5e";
}
