import { ArrowLeftRight, Bot, History, Landmark, LogOut, ShieldCheck, ShoppingBag, UserPlus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { bankClient, fmtINR } from "../services/api";
import { Collector, deviceInfo } from "./collector";

type Screen = "/login" | "/dashboard" | "/payees" | "/payees/add" | "/transfer" | "/pay/merchant" | "/history" | "/agents";

export default function BankApp() {
  const [consent, setConsent] = useState<boolean>(() => { try { return localStorage.getItem("aegis_consent") === "1"; } catch { return false; } });
  const [token, setToken] = useState<string | null>(null);
  const tokenRef = useRef<string | null>(null);
  const preauth = useRef<string | null>(null);
  const [screen, setScreen] = useState<Screen>("/login");
  const [me, setMe] = useState<any>(null);
  const client = useMemo(() => bankClient(() => tokenRef.current), []);
  const col = useRef<Collector | null>(null);

  useEffect(() => {
    document.title = "AEGIS Demo Bank";
    if (!consent) return;
    const c = new Collector(async (events) => {
      if (tokenRef.current) await client.post("telemetry", { events });
      else if (preauth.current) await client.post("telemetry", { events, preauth_token: preauth.current });
    });
    col.current = c;
    client.start(deviceInfo()).then((r) => { preauth.current = r.preauth_token; c.start(); c.view("/login"); });
    return () => { c.flush(); c.stop(); };
  }, [consent]); // eslint-disable-line

  const go = (s: Screen) => { setScreen(s); col.current?.view(s); };
  const onLogin = (tok: string, info: any) => { tokenRef.current = tok; setToken(tok); setMe(info); go("/dashboard"); };
  const logout = async () => { try { await client.post("logout", {}); } catch { /* ignore */ } await col.current?.flush(); tokenRef.current = null; setToken(null); setScreen("/login"); window.location.reload(); };

  if (!consent) return <Consent onAccept={() => { try { localStorage.setItem("aegis_consent", "1"); } catch { /* ignore */ } setConsent(true); }} />;

  return (
    <div className="bank min-h-full">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-2 font-bold text-blue-800"><Landmark className="h-6 w-6" /> AEGIS Demo Bank <span className="ml-2 rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">synthetic money only</span></div>
          {token && <button data-track="logout" onClick={logout} className="btn-ghost flex items-center gap-1 text-sm"><LogOut className="h-4 w-4" /> Log out</button>}
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <StudyPanel loggedIn={!!token} onFinish={logout} />
        {!token ? <Login client={client} preauth={preauth} col={col} onLogin={onLogin} /> : (
          <div className="grid gap-5 md:grid-cols-[210px_1fr]">
            <nav className="card h-fit p-2 text-sm">
              {([["/dashboard", "Overview", Landmark, "nav_dashboard"], ["/payees", "Payees", UserPlus, "nav_payees"], ["/transfer", "Transfer", ArrowLeftRight, "nav_transfer"],
                ["/pay/merchant", "Pay merchant", ShoppingBag, "nav_pay"], ["/history", "History", History, "nav_history"], ["/agents", "AI agents", Bot, "nav_agents"]] as const).map(([s, l, I, t]) => (
                <button key={s} data-track={t} onClick={() => go(s as Screen)} className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left ${screen === s ? "bg-blue-50 font-semibold text-blue-800" : "hover:bg-slate-50"}`}><I className="h-4 w-4" />{l}</button>
              ))}
            </nav>
            <section>
              {screen === "/dashboard" && <Dashboard client={client} me={me} go={go} />}
              {(screen === "/payees" || screen === "/payees/add") && <Payees client={client} col={col} add={screen === "/payees/add"} go={go} />}
              {screen === "/transfer" && <Pay client={client} col={col} merchant={false} />}
              {screen === "/pay/merchant" && <Pay client={client} col={col} merchant />}
              {screen === "/history" && <HistoryView client={client} />}
              {screen === "/agents" && <Agents client={client} col={col} />}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

function Consent({ onAccept }: { onAccept: () => void }) {
  const [ok, setOk] = useState(false);
  return (
    <div className="bank flex min-h-full items-center justify-center p-6">
      <div className="card max-w-lg p-6">
        <div className="mb-2 flex items-center gap-2 text-lg font-bold text-blue-800"><ShieldCheck className="h-6 w-6" /> Before you start</div>
        <p className="text-sm text-slate-600">This is a <b>mock bank with synthetic money</b>, built for the AEGIS-KYA fraud-detection prototype. To tell humans, scripts and AI agents apart it records <b>interaction timing and pointer geometry</b> (page views, clicks, key timing, scrolls).</p>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-600">
          <li>No key values or field contents are recorded; nothing at all is recorded on password fields.</li>
          <li>Use only the demo accounts below - never real credentials or personal data.</li>
          <li>Sessions may be exported, pseudonymised, for model evaluation. You can stop at any time by closing the tab.</li>
          {new URLSearchParams(window.location.search).get("study") && <li><b>Volunteer study:</b> this session is tagged only with your participant code. Sign the written consent form (docs/CONSENT_FORM.md) before taking part.</li>}
        </ul>
        <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">Demo logins: <b>asha</b> / <b>asha-demo-pass</b> · <b>rohan</b> / <b>rohan-demo-pass</b></div>
        <label className="mt-4 flex items-center gap-2 text-sm"><input type="checkbox" className="!w-auto" checked={ok} onChange={(e) => setOk(e.target.checked)} /> I understand and agree to interaction-timing collection for this demo.</label>
        <button disabled={!ok} onClick={onAccept} className="btn mt-4 w-full disabled:opacity-40">Continue</button>
      </div>
    </div>
  );
}

function Login({ client, preauth, col, onLogin }: any) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const submit = async (e: any) => {
    e.preventDefault();
    col.current?.submit("login_form", 2);
    await col.current?.flush();
    try {
      const study = new URLSearchParams(window.location.search).get("study");
      const r = await client.login(u, p, deviceInfo(), preauth.current, study && /^[A-Za-z0-9_-]{1,16}$/.test(study) ? study : undefined);
      onLogin(r.token, r);
    } catch (x: any) { setErr(x.status === 429 ? "Too many attempts. Try later." : "Invalid username or password."); }
  };
  return (
    <form onSubmit={submit} className="card mx-auto mt-10 max-w-sm space-y-3 p-6">
      <div className="text-lg font-bold">Sign in to net banking</div>
      <div><label className="text-xs text-slate-500">Username</label><input aria-label="Username" data-track="username" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" /></div>
      <div><label className="text-xs text-slate-500">Password</label><input aria-label="Password" data-track="password" type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" /></div>
      {err && <div className="text-sm text-red-600">{err}</div>}
      <button data-track="login_btn" className="btn w-full">Sign in</button>
    </form>
  );
}

function useLoad<T>(fn: () => Promise<T>, deps: any[] = []) {
  const [d, setD] = useState<T | null>(null);
  useEffect(() => { fn().then(setD).catch(() => setD(null)); }, deps); // eslint-disable-line
  return [d, setD] as const;
}

function Dashboard({ client, me, go }: any) {
  const [acc] = useLoad<any>(() => client.get("accounts"));
  const [tx] = useLoad<any[]>(() => client.get("transactions"));
  return (
    <div className="space-y-4">
      <div className="card bg-gradient-to-br from-blue-700 to-indigo-700 p-5 text-white">
        <div className="text-sm opacity-80">Welcome, {me?.name}</div>
        <div className="mt-1 text-xs opacity-70">Savings account {acc?.account}</div>
        <div className="mt-2 text-3xl font-bold">{fmtINR(acc?.balance)}</div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <button data-track="nav_transfer" onClick={() => go("/transfer")} className="card p-4 text-left hover:border-blue-300"><ArrowLeftRight className="mb-2 h-5 w-5 text-blue-700" /><b>Transfer</b><div className="text-xs text-slate-500">to a saved payee</div></button>
        <button data-track="nav_pay" onClick={() => go("/pay/merchant")} className="card p-4 text-left hover:border-blue-300"><ShoppingBag className="mb-2 h-5 w-5 text-blue-700" /><b>Pay a merchant</b><div className="text-xs text-slate-500">shops & billers</div></button>
        <button data-track="nav_agents" onClick={() => go("/agents")} className="card p-4 text-left hover:border-blue-300"><Bot className="mb-2 h-5 w-5 text-blue-700" /><b>AI agents</b><div className="text-xs text-slate-500">delegate & revoke</div></button>
      </div>
      <div className="card p-4"><div className="mb-2 font-semibold">Recent activity</div><TxTable rows={(tx || []).slice(0, 5)} /></div>
    </div>
  );
}

function TxTable({ rows }: { rows: any[] }) {
  if (!rows.length) return <div className="text-sm text-slate-500">No transactions yet.</div>;
  const tone: Record<string, string> = { completed: "text-emerald-700 bg-emerald-50", blocked: "text-red-700 bg-red-50", held_for_review: "text-orange-700 bg-orange-50", pending_step_up: "text-amber-700 bg-amber-50" };
  return (
    <table className="w-full text-sm"><tbody>
      {rows.map((r) => (
        <tr key={r.txn_id} className="border-t border-slate-100">
          <td className="py-2">{r.payee_name}<div className="text-xs text-slate-500">{new Date(r.created_ms).toLocaleString()}{r.agent_id ? ` · via ${r.agent_id}` : ""}</div></td>
          <td className="text-right font-semibold">{fmtINR(r.amount)}</td>
          <td className="pl-3 text-right"><span className={`rounded px-2 py-0.5 text-xs font-semibold ${tone[r.status] || ""}`}>{r.status.replace(/_/g, " ")}</span></td>
        </tr>))}
    </tbody></table>
  );
}

function Payees({ client, col, add, go }: any) {
  const [list, setList] = useLoad<any[]>(() => client.get("payees"), [add]);
  const [f, setF] = useState({ name: "", account: "", ifsc: "" });
  const [msg, setMsg] = useState("");
  const save = async (e: any) => {
    e.preventDefault();
    col.current?.submit("add_payee_form", 3);
    try { await client.post("payees", f); setMsg("Payee added."); setF({ name: "", account: "", ifsc: "" }); setList(await client.get("payees")); go("/payees"); }
    catch (x: any) { setMsg(x.message); }
  };
  return (
    <div className="space-y-4">
      <div className="card p-4">
        <div className="mb-2 flex items-center justify-between"><b>Saved payees</b>{!add && <button data-track="add_payee_btn" className="btn-ghost text-sm" onClick={() => go("/payees/add")}>+ Add payee</button>}</div>
        {(list || []).map((p) => <div key={p.payee_id} className="flex justify-between border-t border-slate-100 py-2 text-sm"><span>{p.name}</span><span className="text-slate-500">{p.account_masked}</span></div>)}
        {msg && <div className="mt-2 text-sm text-emerald-700">{msg}</div>}
      </div>
      {add && (
        <form onSubmit={save} className="card space-y-3 p-4">
          <b>Add a payee</b>
          <div><label className="text-xs text-slate-500">Payee name</label><input aria-label="Payee name" data-track="payee_name" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
          <div><label className="text-xs text-slate-500">Account number (synthetic)</label><input aria-label="Account number" data-track="payee_account" required value={f.account} onChange={(e) => setF({ ...f, account: e.target.value })} /></div>
          <div><label className="text-xs text-slate-500">IFSC</label><input aria-label="IFSC" data-track="payee_ifsc" value={f.ifsc} onChange={(e) => setF({ ...f, ifsc: e.target.value })} /></div>
          <button data-track="save_btn" className="btn">Save payee</button>
        </form>
      )}
    </div>
  );
}

function Pay({ client, col, merchant }: any) {
  const [opts] = useLoad<any[]>(() => client.get(merchant ? "merchants" : "payees"), [merchant]);
  const [target, setTarget] = useState("");
  const [amount, setAmount] = useState("");
  const [remarks, setRemarks] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [otp, setOtp] = useState("");
  const submit = (e: any) => { e.preventDefault(); col.current?.submit("payment_form", merchant ? 2 : remarks ? 3 : 2); setConfirm(true); };
  const doPay = async () => {
    await col.current?.flush();
    const body: any = { amount: Number(amount), remarks: remarks || undefined };
    if (merchant) body.merchant_id = target; else body.payee_id = target;
    try { setRes(await client.post(merchant ? "pay" : "transfer", body)); } catch (x: any) { setRes({ status: "error", message: x.message }); }
    setConfirm(false);
  };
  const verify = async () => {
    try { await client.post("step-up/verify", { txn_id: res.txn_id, otp }); setRes({ ...res, status: "completed", message: "Verified - payment completed." }); }
    catch { setRes({ ...res, message: "Invalid code." }); }
  };
  const label = (o: any) => (merchant ? `${o.name} (${o.category})` : `${o.name} · ${o.account_masked}`);
  return (
    <div className="space-y-4">
      <form onSubmit={submit} className="card space-y-3 p-4">
        <b>{merchant ? "Pay a merchant" : "Transfer to a payee"}</b>
        <div><label className="text-xs text-slate-500">{merchant ? "Merchant" : "Payee"}</label>
          <select aria-label={merchant ? "Merchant" : "Payee"} data-track={merchant ? "merchant_select" : "payee_select"} required value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Select…</option>{(opts || []).map((o: any) => <option key={o.payee_id || o.merchant_id} value={o.payee_id || o.merchant_id}>{label(o)}</option>)}
          </select></div>
        <div><label className="text-xs text-slate-500">Amount (₹)</label><input aria-label="Amount in rupees" data-track="amount" inputMode="decimal" required value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ""))} /></div>
        {!merchant && <div><label className="text-xs text-slate-500">Remarks (optional)</label><input aria-label="Remarks" data-track="remarks" value={remarks} onChange={(e) => setRemarks(e.target.value)} /></div>}
        <button data-track={merchant ? "pay_btn" : "submit_btn"} className="btn">Continue</button>
      </form>
      {confirm && (
        <div className="card border-blue-300 p-4">
          <div className="text-sm">Confirm {merchant ? "payment" : "transfer"} of <b>{fmtINR(Number(amount))}</b>?</div>
          <div className="mt-3 flex gap-2"><button data-track="confirm_btn" className="btn" onClick={doPay}>Confirm</button><button className="btn-ghost" onClick={() => setConfirm(false)}>Cancel</button></div>
        </div>
      )}
      {res && (
        <div className={`card p-4 ${res.status === "completed" ? "border-emerald-300" : res.status === "blocked" ? "border-red-300" : "border-amber-300"}`}>
          <div className="font-semibold">{res.message}</div>
          {res.status === "pending_step_up" && (
            <div className="mt-3 space-y-2">
              {res.demo_otp && <div className="text-xs text-slate-500">Demo only - the code that would be sent to the account holder's phone: <b>{res.demo_otp}</b></div>}
              <div className="flex gap-2"><input aria-label="One-time code" data-track="otp" placeholder="6-digit code" value={otp} onChange={(e) => setOtp(e.target.value)} /><button className="btn" onClick={verify}>Verify</button></div>
            </div>
          )}
          {res.decision && (
            <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
              <b>Demo transparency panel</b> (hidden from customers in production): actor <b>{res.decision.actor_class}</b>, trust <b>{res.decision.agent_trust_score}</b>, action <b>{res.decision.action}</b>, scored in {res.decision.scoring_latency_ms} ms · {res.decision.reason_codes.join(", ")}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function HistoryView({ client }: any) {
  const [tx] = useLoad<any[]>(() => client.get("transactions"));
  return <div className="card p-4"><div className="mb-2 font-semibold">Transaction history</div><TxTable rows={tx || []} /><div className="h-64" /></div>;
}

function Agents({ client, col }: any) {
  const [agents] = useLoad<any[]>(() => client.get("agents"));
  const [mandates, setMandates] = useLoad<any[]>(() => client.get("mandates"));
  const [merchants] = useLoad<any[]>(() => client.get("merchants"));
  const [f, setF] = useState({ agent_id: "", merchant: "m_shopnova", amount_max: "80000", uses: "3", ttl: "24", intent: "Buy noise-cancelling headphones from ShopNova; spend at most Rs 80,000." });
  const [out, setOut] = useState<any>(null);
  const delegate = async (e: any) => {
    e.preventDefault();
    col.current?.submit("delegate_form", 5);
    const r = await client.post("delegate", { agent_id: f.agent_id, allowed_payees: [f.merchant], allowed_actions: ["merchant_payment"], amount_max: Number(f.amount_max),
      budget_total: Number(f.amount_max) * Number(f.uses), max_occurrences: Number(f.uses), frequency_window_h: 24, ttl_hours: Number(f.ttl), intent: f.intent });
    setOut(r.signed_mandate);
    setMandates(await client.get("mandates"));
  };
  const revoke = async (id: string) => { await client.post(`mandates/${id}/revoke`, {}); setMandates(await client.get("mandates")); };
  return (
    <div className="space-y-4">
      <div className="card p-4 text-sm text-slate-600"><b className="text-slate-900">Delegate authority to an AI agent.</b> The bank signs a mandate (Ed25519) stating exactly which merchant, how much, how often and until when. Any transaction outside it is refused - even if the agent is tricked.</div>
      <form onSubmit={delegate} className="card grid gap-3 p-4 sm:grid-cols-2">
        <div><label className="text-xs text-slate-500">Agent</label><select aria-label="Agent" required value={f.agent_id} onChange={(e) => setF({ ...f, agent_id: e.target.value })}><option value="">Select…</option>{(agents || []).filter((a) => a.status === "active").map((a) => <option key={a.agent_id} value={a.agent_id}>{a.name} ({a.agent_id})</option>)}</select>
          {!agents?.length && <div className="mt-1 text-xs text-slate-500">No agents registered yet - run a live agent demo once from the control room.</div>}</div>
        <div><label className="text-xs text-slate-500">Allowed merchant</label><select aria-label="Allowed merchant" value={f.merchant} onChange={(e) => setF({ ...f, merchant: e.target.value })}>{(merchants || []).map((m) => <option key={m.merchant_id} value={m.merchant_id}>{m.name}</option>)}</select></div>
        <div><label className="text-xs text-slate-500">Max per transaction (₹)</label><input aria-label="Maximum per transaction" value={f.amount_max} onChange={(e) => setF({ ...f, amount_max: e.target.value })} /></div>
        <div><label className="text-xs text-slate-500">Max uses / 24 h</label><input aria-label="Maximum uses per 24 hours" value={f.uses} onChange={(e) => setF({ ...f, uses: e.target.value })} /></div>
        <div><label className="text-xs text-slate-500">Valid for (hours)</label><input aria-label="Validity in hours" value={f.ttl} onChange={(e) => setF({ ...f, ttl: e.target.value })} /></div>
        <div className="sm:col-span-2"><label className="text-xs text-slate-500">Instruction</label><input aria-label="Instruction" value={f.intent} onChange={(e) => setF({ ...f, intent: e.target.value })} /></div>
        <button className="btn sm:col-span-2">Sign & issue mandate</button>
      </form>
      {out && <pre className="card max-h-48 overflow-auto p-3 text-[11px]">{JSON.stringify(out, null, 1)}</pre>}
      <div className="card p-4"><b>Mandates</b>
        {(mandates || []).map((m) => (
          <div key={m.mandate_id} className="flex items-center justify-between border-t border-slate-100 py-2 text-sm">
            <div><span className="font-mono text-xs">{m.mandate_id}</span> → {m.agent_id}<div className="text-xs text-slate-500">{m.signed_mandate.mandate.constraints.allowed_payees.join(", ")} · ≤ {fmtINR(m.signed_mandate.mandate.constraints.amount_max)}</div></div>
            {m.status === "active" ? <button className="btn-ghost text-xs" onClick={() => revoke(m.mandate_id)}>Revoke</button> : <span className="text-xs text-red-600">{m.status}</span>}
          </div>))}
      </div>
    </div>
  );
}

const STUDY_TASKS = [
  "Log in with the demo account the team gave you",
  "Look at your balance on the Overview page",
  "Open History and scroll through it",
  "Add a new payee (any made-up name and number)",
  "Transfer a small amount (e.g. Rs 500) to that payee",
  "Pay any merchant a small amount",
];

function StudyPanel({ loggedIn, onFinish }: { loggedIn: boolean; onFinish: () => void }) {
  const code = new URLSearchParams(window.location.search).get("study");
  const [done, setDone] = useState<boolean[]>(STUDY_TASKS.map(() => false));
  if (!code) return null;
  const all = done.every(Boolean);
  return (
    <div className="card mb-5 border-blue-300 bg-blue-50/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-semibold text-blue-900">Volunteer study · participant {code}</div>
        <div className="text-xs text-slate-500">Work at your normal pace. Never enter real personal or banking details.</div>
      </div>
      <ol className="mt-2 grid gap-1 text-sm sm:grid-cols-2">
        {STUDY_TASKS.map((t, i) => (
          <li key={i}><label className="flex items-center gap-2">
            <input type="checkbox" className="!w-auto" aria-label={t} checked={done[i]} onChange={() => setDone(done.map((d, j) => (j === i ? !d : d)))} />
            <span className={done[i] ? "text-slate-400 line-through" : ""}>{i + 1}. {t}</span></label></li>
        ))}
      </ol>
      {loggedIn && <button className="btn mt-3" disabled={!all} onClick={onFinish}>{all ? "Finish session (logs out)" : "Tick all tasks to finish"}</button>}
    </div>
  );
}
