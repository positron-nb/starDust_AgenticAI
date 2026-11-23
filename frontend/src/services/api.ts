// Thin API client.  Dashboard calls carry the admin token (demo default; override with VITE_ADMIN_TOKEN).
export const ADMIN_TOKEN: string = (import.meta as any).env?.VITE_ADMIN_TOKEN || "aegis-demo-admin";

export type Action = "allow" | "step_up" | "hold" | "block";
export type Actor = "human" | "scripted_bot" | "llm_agent";

export interface Reason { code: string; severity: string; direction: "risk" | "trust"; message: string; evidence: Record<string, any> }
export interface MandateCheck { check: string; passed: boolean; detail: string }
export interface Decision {
  session_id: string;
  actor_class: Actor;
  actor_probabilities: Record<string, number>;
  declared_agent: boolean;
  agent_trust_score: number;
  fraud_probability: number;
  model_fraud_probability: number;
  action: Action;
  decision_basis: string;
  reason_codes: string[];
  reasons: Reason[];
  mandate_status: string;
  mandate_checks: MandateCheck[];
  trust_components: Record<string, number | null>;
  exposure_amount: number;
  expected_costs: Record<Action, number>;
  counterfactual_without_mandate?: { action: Action; fraud_probability: number; agent_trust_score: number; description: string } | null;
  scoring_latency_ms: number;
  model_version: string;
}

async function req<T>(path: string, init: RequestInit = {}, admin = true): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(init.headers as any) };
  if (admin) headers["X-Admin-Token"] = ADMIN_TOKEN;
  const r = await fetch(path, { ...init, headers });
  const text = await r.text();
  const body = text ? JSON.parse(text) : null;
  if (!r.ok) throw Object.assign(new Error(body?.detail || body?.error || r.statusText), { status: r.status, body });
  return body as T;
}

export const api = {
  overview: () => req<any>("/api/v1/dashboard/overview"),
  live: () => req<any[]>("/api/v1/dashboard/live"),
  session: (id: string) => req<any>(`/api/v1/dashboard/sessions/${id}`),
  scoreSession: (id: string) => req<Decision>(`/api/v1/dashboard/sessions/${id}/score`, { method: "POST" }),
  decisions: (n = 50) => req<any[]>(`/api/v1/dashboard/decisions?limit=${n}`),
  metrics: () => req<any>("/api/v1/dashboard/metrics"),
  audit: (n = 50) => req<any>(`/api/v1/dashboard/audit?limit=${n}`),
  scenarios: () => req<any[]>("/api/v1/dashboard/scenarios"),
  scoreScenario: (id: string) => req<any>(`/api/v1/dashboard/scenarios/${id}/score`, { method: "POST" }),
  liveDemo: (kind: string, fast = false) => req<any>("/api/v1/dashboard/live-demo", { method: "POST", body: JSON.stringify({ kind, fast }) }),
  liveDemoStatus: (id: string) => req<any>(`/api/v1/dashboard/live-demo/${id}`),
  health: () => req<any>("/api/v1/health", {}, false),
};

// ---- mock bank (customer channel; no admin token)
export function bankClient(getToken: () => string | null) {
  const h = () => {
    const t = getToken();
    return { "X-Client-Channel": "web", ...(t ? { Authorization: `Bearer ${t}` } : {}) } as Record<string, string>;
  };
  return {
    start: (device: any) => req<any>("/api/v1/bank/session/start", { method: "POST", body: JSON.stringify({ device }), headers: h() }, false),
    login: (username: string, password: string, device: any, preauth_token: string | null, study_code?: string) =>
      req<any>("/api/v1/bank/login", { method: "POST", body: JSON.stringify({ username, password, device, preauth_token, study_code }), headers: h() }, false),
    get: <T = any>(p: string) => req<T>(`/api/v1/bank/${p}`, { headers: h() }, false),
    post: <T = any>(p: string, body: any) => req<T>(`/api/v1/bank/${p}`, { method: "POST", body: JSON.stringify(body), headers: h() }, false),
  };
}

export const fmtINR = (x: number | null | undefined) =>
  x == null ? "—" : "₹" + Number(x).toLocaleString("en-IN", { maximumFractionDigits: 0 });
export const pct = (x: number | null | undefined, d = 1) => (x == null ? "—" : (x * 100).toFixed(d) + "%");
