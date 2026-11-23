import { Activity, BarChart3, Building2, FileLock2, LayoutDashboard, PlayCircle, Shield } from "lucide-react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { usePoll } from "./hooks/usePoll";
import { api } from "./services/api";
import Overview from "./pages/Overview";
import LiveMonitor from "./pages/LiveMonitor";
import Replay from "./pages/Replay";
import Evaluation from "./pages/Evaluation";
import Audit from "./pages/Audit";
import BankApp from "./bank/BankApp";

const NAV = [
  { to: "/console", label: "Security overview", icon: LayoutDashboard, end: true },
  { to: "/console/live", label: "Live session monitor", icon: Activity },
  { to: "/console/replay", label: "Scenario replay", icon: PlayCircle },
  { to: "/console/evaluation", label: "Model evaluation", icon: BarChart3 },
  { to: "/console/audit", label: "Audit trail", icon: FileLock2 },
];

function Console() {
  const { data: health, error } = usePoll(api.health, 10000);
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-line bg-ink-900/80 p-4 lg:flex">
        <div className="mb-6 flex items-center gap-2.5">
          <div className="rounded-lg bg-brand/15 p-2"><Shield className="h-6 w-6 text-brand" /></div>
          <div>
            <div className="text-[15px] font-bold tracking-wide">AEGIS-KYA</div>
            <div className="text-[11px] text-muted">Know Your Agent · control room</div>
          </div>
        </div>
        <nav className="space-y-1">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}
              className={({ isActive }) => `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${isActive ? "bg-brand/15 text-brand" : "text-muted hover:bg-ink-800 hover:text-text"}`}>
              <n.icon className="h-4 w-4" /> {n.label}
            </NavLink>
          ))}
          <a href="/bank" target="_blank" rel="noreferrer" className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-muted hover:bg-ink-800 hover:text-text">
            <Building2 className="h-4 w-4" /> Mock bank (customer) ↗
          </a>
        </nav>
        <div className="mt-auto space-y-2 rounded-lg border border-line p-3 text-[11px] text-muted">
          <div className="flex items-center gap-2">
            <span className={`h-2 w-2 rounded-full ${health ? "bg-allow" : error ? "bg-block" : "bg-stepup"}`} />
            {health ? "Scoring API online" : error ? "API unreachable" : "connecting…"}
          </div>
          {health && <div className="mono break-all">{health.model_version}</div>}
          <div>Synthetic data only. No real money or customers.</div>
        </div>
      </aside>
      <main className="grid-bg min-w-0 flex-1 p-4 lg:p-6">
        <div className="mb-4 flex items-center gap-2 lg:hidden"><Shield className="h-5 w-5 text-brand" /><b>AEGIS-KYA</b></div>
        <Routes>
          <Route index element={<Overview />} />
          <Route path="live" element={<LiveMonitor />} />
          <Route path="replay" element={<Replay />} />
          <Route path="evaluation" element={<Evaluation />} />
          <Route path="audit" element={<Audit />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/console/*" element={<Console />} />
      <Route path="/bank/*" element={<BankApp />} />
      <Route path="*" element={<Navigate to="/console" replace />} />
    </Routes>
  );
}
