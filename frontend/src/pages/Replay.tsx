import { FastForward, Pause, Play, RotateCcw, SkipForward } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { DecisionPanel, MandateChecks } from "../components/decision";
import { Investigation } from "../components/investigation";
import { EventList, EventTimeline } from "../components/timeline";
import { Card, Empty, Pill } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";

const SPEEDS = [1, 4, 16, 64];

export default function Replay() {
  const { data: scenarios } = usePoll(api.scenarios, 0);
  const [sid, setSid] = useState<string | null>(null);
  const [res, setRes] = useState<any>(null);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(16);
  const [auto, setAuto] = useState(false);
  const timer = useRef<any>(null);

  const events: any[] = res?.events || [];
  const done = events.length > 0 && cursor >= events.length;

  const load = async (id: string, play = true) => {
    setSid(id);
    setPlaying(false);
    const r = await api.scoreScenario(id);
    setRes(r);
    setCursor(0);
    setPlaying(play);
  };

  useEffect(() => { if (scenarios?.length && !sid) load(scenarios[2]?.id || scenarios[0].id, false); }, [scenarios]); // eslint-disable-line

  useEffect(() => {
    clearTimeout(timer.current);
    if (!playing || !events.length) return;
    if (cursor >= events.length) {
      setPlaying(false);
      if (auto && scenarios) {
        const i = scenarios.findIndex((s: any) => s.id === sid);
        timer.current = setTimeout(() => load(scenarios[(i + 1) % scenarios.length].id, true), 6000);
      }
      return;
    }
    const dt = cursor === 0 ? 0 : events[cursor].timestamp - events[cursor - 1].timestamp;
    timer.current = setTimeout(() => setCursor((c) => c + 1), Math.min(1500, Math.max(8, dt / speed)));
    return () => clearTimeout(timer.current);
  }, [playing, cursor, events, speed, auto]); // eslint-disable-line

  const sc = res?.scenario;
  const reading = useMemo(() => {
    const e = events[cursor - 1];
    return e?.event_type === "agent_context" && !e.agent_context?.trusted;
  }, [cursor, events]);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Scenario replay</h1>
        <p className="text-sm text-muted">Deterministic sessions (fixed seeds) replayed through the live scoring engine. Event timing is real; playback is sped up.</p>
      </div>
      <div className="grid gap-2 sm:grid-cols-3 xl:grid-cols-9">
        {(scenarios || []).map((s: any, i: number) => (
          <button key={s.id} onClick={() => load(s.id)} className={`panel p-2.5 text-left text-xs transition hover:border-brand/60 ${sid === s.id ? "border-brand bg-brand/10" : ""}`}>
            <div className="text-[10px] text-muted">#{i + 1}</div>
            <div className="font-semibold leading-tight">{s.title}</div>
          </button>
        ))}
      </div>

      {!res ? <Card><Empty>Select a scenario.</Empty></Card> : (
        <>
          <Card title={sc?.title} right={
            <div className="flex items-center gap-1.5">
              <button className="rounded-md border border-line p-1.5 hover:bg-ink-700" onClick={() => { setCursor(0); setPlaying(false); }} title="Reset"><RotateCcw className="h-4 w-4" /></button>
              <button className="rounded-md border border-line p-1.5 hover:bg-ink-700" onClick={() => setPlaying((p) => !p)} title="Play / pause">{playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}</button>
              <button className="rounded-md border border-line p-1.5 hover:bg-ink-700" onClick={() => { setCursor(events.length); setPlaying(false); }} title="Jump to decision"><SkipForward className="h-4 w-4" /></button>
              <button className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-xs hover:bg-ink-700" onClick={() => setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length])}><FastForward className="h-3.5 w-3.5" />{speed}×</button>
              <label className="ml-2 flex items-center gap-1 text-xs text-muted"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />auto-play all</label>
            </div>}>
            <div className="mb-3 grid gap-3 md:grid-cols-3">
              <div className="md:col-span-2 text-sm">{sc?.narrative}</div>
              <div className="text-xs text-muted">Actor: <span className="text-text">{sc?.actor}</span><br />Expected: <span className="text-text">{sc?.expected}</span></div>
            </div>
            <div className="mb-2 h-1.5 rounded bg-ink-700"><div className="h-1.5 rounded bg-brand transition-all" style={{ width: `${(cursor / Math.max(1, events.length)) * 100}%` }} /></div>
            <div className="mb-2 flex flex-wrap gap-2 text-xs text-muted">
              <span>{cursor} / {events.length} events</span>
              {reading && <Pill tone="red">agent is reading UNTRUSTED content</Pill>}
              {done && <Pill tone="blue">decision issued</Pill>}
            </div>
            <EventTimeline events={events} upTo={cursor} />
            <div className="mt-3"><EventList events={events} upTo={cursor} max={14} /></div>
          </Card>
          {done ? (
            <div className="pop space-y-4">
              <DecisionPanel d={res.response} />
              <div className="grid gap-4 xl:grid-cols-2">
                <Investigation events={events} d={res.response} injected={sc?.injected_content} />
                <Card title="Mandate verification"><MandateChecks d={res.response} /></Card>
              </div>
            </div>
          ) : <Card><Empty>The decision appears when the session reaches its payment attempt. Press play, or skip to the decision.</Empty></Card>}
        </>
      )}
    </div>
  );
}
