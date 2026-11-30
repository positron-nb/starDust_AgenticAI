import { ConfusionMatrix, CostBars, Curves, LatencyHistogram, SimpleBars } from "../charts/charts";
import { Card, Empty, Kpi, Mono, Pill } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, fmtINR, pct } from "../services/api";

const SHORT: Record<string, string> = {
  "risk_behaviour": "Behaviour-only ML", "risk_transaction": "Transaction-only ML", "risk_no_mandate (combined ML, no mandate)": "Combined ML (no mandate)",
  "risk_full model": "Full model score", "mandate_only (deterministic gates)": "Mandate-only gates", "rule_based baseline": "Rule-based",
  "AEGIS-KYA full pipeline": "AEGIS-KYA full",
};

export default function Evaluation() {
  const { data, error } = usePoll(api.metrics, 0);
  if (error) return <Empty>{error}</Empty>;
  const M = data?.metrics;
  if (!M) return <Empty>Metrics not available - run the evaluation pipeline (scripts/evaluate_models.py).</Empty>;
  const A = M.actor_detection, det = M.malicious_detection, C = M.expected_cost, L = data.latency, DS = data.dataset, T = data.training;
  const recall = ["human", "scripted_bot", "llm_agent"].map((k) => ({ name: k.replace("_", " "), test: A.test_all.per_class_recall[k], seen: A.test_seen_families.per_class_recall[k] }));
  const auc = Object.entries(det).map(([k, v]: any) => ({ name: SHORT[k] || k, test: v.test_all.pr_auc, unseen_fw: v.test_unseen_framework.pr_auc, hard: v.hard_mode.pr_auc, camo: v.camouflage_vs_test_legit?.pr_auc }));
  const hm = A.hard_mode;
  const naive = A.ablations["naive detector: trained WITHOUT mimic agents"];
  const dep = A.ablations["deployed (behaviour + client attributes)"];
  const levels = Object.keys(hm.by_level).map((l) => ({ name: `level ${l}`, deployed: dep.hard_non_human_recall_by_level[l], naive: naive.hard_non_human_recall_by_level[l] }));
  const costData = (sub: string) => Object.entries(C[sub]).filter(([k]) => !k.startsWith("oracle")).map(([k, v]: any) => ({ name: k.replace(/ \(.*\)/, ""), cost: Math.max(1, v.expected_cost_per_1000), highlight: k.startsWith("AEGIS") }));

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Dataset & model evaluation</h1>
        <p className="text-sm text-muted">All numbers are read from <Mono>results/metrics.json</Mono> produced by <Mono>scripts/evaluate_models.py</Mono> on the untouched test split and the separate hard-mode and camouflage sets. Data: {M.data_source}. The real-LLM test below uses real open-source models.</p>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Kpi label="Sessions (main)" value={DS?.n_sessions_main ?? "—"} sub={`train ${DS?.by_split?.train} · val ${DS?.by_split?.val} · test ${DS?.by_split?.test}`} />
        <Kpi label="Hard / camouflage" value={`${DS?.n_sessions_hard ?? "—"} / ${DS?.n_sessions_camouflage ?? "—"}`} sub="evaluation-only sets" />
        <Kpi label="Macro-F1 (test)" value={A.test_all.macro_f1} sub={`seen families ${A.test_seen_families.macro_f1}`} tone="text-allow" />
        <Kpi label="Hard-mode non-human recall" value={pct(hm.non_human_recall_all_levels)} sub={`human FPR ${pct(hm.human_false_positive_rate)}`} tone="text-stepup" />
        <Kpi label="ROC-AUC malicious (test)" value={det["AEGIS-KYA full pipeline"].test_all.roc_auc} sub={`rule-based ${det["rule_based baseline"].test_all.roc_auc}`} />
        <Kpi label="p95 latency" value={L ? `${L.engine.p95.toFixed(1)} ms` : "—"} sub={L ? `p50 ${L.engine.p50.toFixed(1)} ms · budget 100` : ""} tone="text-allow" />
      </div>

      <LLMTest now={data.llm_agent} before={data.llm_agent_before_checkout} volunteers={data.volunteers} />

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Confusion matrix - test (incl. unseen framework)"><ConfusionMatrix labels={A.test_all.confusion_matrix.labels} matrix={A.test_all.confusion_matrix.matrix} /></Card>
        <Card title="Confusion matrix - hard mode (human-mimicking agents)"><ConfusionMatrix labels={hm.three_class.confusion_matrix.labels} matrix={hm.three_class.confusion_matrix.matrix} /></Card>
        <Card title="Per-class recall"><SimpleBars data={recall} keys={[{ key: "test", name: "test (all)", color: "#38bdf8" }, { key: "seen", name: "seen families", color: "#3b4f78" }]} /></Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="ROC - malicious vs legitimate (test)">{M.curves_test ? <Curves curves={M.curves_test} kind="roc" /> : <Empty>no curves</Empty>}</Card>
        <Card title="Precision-recall (test)">{M.curves_test ? <Curves curves={M.curves_test} kind="pr" /> : <Empty>no curves</Empty>}</Card>
      </div>

      <Card title="Ablation - PR-AUC by detector and evaluation set">
        <SimpleBars height={290} data={auc} keys={[{ key: "test", name: "test", color: "#38bdf8" }, { key: "unseen_fw", name: "unseen framework", color: "#34d399" },
          { key: "hard", name: "hard mode", color: "#fbbf24" }, { key: "camo", name: "camouflaged fraud", color: "#f43f5e" }]} />
        <div className="text-[11px] text-muted">Mandate-only gates score high only on mandate attacks; behaviour-only and transaction-only each miss what the other sees; the camouflage set shows where all detectors degrade.</div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Expected cost / 1,000 - test" className="xl:col-span-1"><CostBars data={costData("test")} /></Card>
        <Card title="Expected cost / 1,000 - hard mode"><CostBars data={costData("hard_mode")} /></Card>
        <Card title="Expected cost / 1,000 - camouflaged fraud"><CostBars data={costData("camouflage_vs_test_legit")} /></Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Hard mode - non-human recall by mimicry level">
          <SimpleBars data={levels} keys={[{ key: "naive", name: "naive detector (no mimic training)", color: "#f43f5e" }, { key: "deployed", name: "deployed (mimic-aware, levels 1-2)", color: "#34d399" }]} />
          <div className="text-[11px] text-muted">Level 3 never appears in training. A detector trained only on classic automation labels every mimic as human - pointer-stream presence is an automation artefact, not proof of humanity.</div>
        </Card>
        <Card title="Actor-detector ablations">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-[11px] uppercase text-muted"><th className="py-1">features</th><th>#</th><th>test F1</th><th>unseen fw</th><th>hard recall</th><th>hard human FPR</th></tr></thead>
            <tbody>{Object.entries(A.ablations).map(([k, v]: any) => (
              <tr key={k} className="border-t border-line/60"><td className="py-1.5 pr-2">{k}</td><td>{v.n_features}</td><td>{v.test_macro_f1}</td><td>{pct(v.unseen_framework_llm_recall)}</td><td>{pct(v.hard_llm_non_human_recall)}</td><td>{pct(v.hard_human_fpr)}</td></tr>))}
            </tbody>
          </table>
          <div className="mt-2 text-[11px] text-muted">Binary human/non-human F1 {A.binary_vs_three_class.binary_model_f1_nonhuman} vs 3-class collapsed {A.binary_vs_three_class.three_class_collapsed_f1_nonhuman} - {A.binary_vs_three_class.note}.</div>
        </Card>
      </div>

      <Card title="Per-typology interception (hold or block) on test">
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-[11px] uppercase text-muted"><th className="py-1">typology</th><th>n</th><th>AEGIS-KYA</th><th>ML-only</th><th>rules</th><th>gate share</th><th>mean trust</th></tr></thead>
            <tbody>{Object.entries(M.by_typology_test).map(([k, v]: any) => (
              <tr key={k} className="border-t border-line/60">
                <td className="py-1.5"><Mono>{k}</Mono> {v.malicious ? <Pill tone="red">fraud</Pill> : <Pill tone="green">legit</Pill>}</td>
                <td>{v.n}</td><td>{v.malicious ? pct(v.intercept_rate_full) : `friction ${pct(v.friction_rate_full)}`}</td>
                <td>{pct(v.intercept_rate_ml_only)}</td><td>{pct(v.intercept_rate_rules)}</td><td>{pct(v.gate_rate)}</td><td>{v.mean_trust}</td></tr>))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="Camouflaged fraud (stress test)">
          <table className="w-full text-sm"><thead><tr className="text-left text-[11px] uppercase text-muted"><th>scenario</th><th>n</th><th>AEGIS</th><th>ML-only</th><th>rules</th></tr></thead>
            <tbody>{Object.entries(M.camouflage.by_typology).map(([k, v]: any) => (
              <tr key={k} className="border-t border-line/60"><td className="py-1"><Mono>{k}</Mono></td><td>{v.n}</td><td>{pct(v.intercept_full)}</td><td>{pct(v.intercept_ml_only)}</td><td>{pct(v.intercept_rules)}</td></tr>))}</tbody></table>
          <div className="mt-2 text-[11px] text-muted">{M.camouflage.description}</div>
        </Card>
        <Card title="Fairness - legitimate humans by interaction style">
          <table className="w-full text-sm"><thead><tr className="text-left text-[11px] uppercase text-muted"><th>style</th><th>n</th><th>flagged as automation</th><th>friction</th></tr></thead>
            <tbody>{Object.entries(M.fairness_legit_humans).map(([k, v]: any) => (
              <tr key={k} className="border-t border-line/60"><td className="py-1">{k.replace("human_", "")}</td><td>{v.n}</td><td>{pct(v.misclassified_as_automation)}</td><td>{pct(v.friction_rate)}</td></tr>))}</tbody></table>
          <div className="mt-2 text-[11px] text-muted">Mobile and keyboard-only (assistive-technology) users emit no pointer stream - the same signal automation lacks. Tracked explicitly.</div>
        </Card>
        <Card title="Mandate verification & injection scanner">
          <div className="space-y-1 text-sm">
            <div>Mandate attacks blocked by gates: <b>{pct(M.mandate_verification.gate_detection_rate)}</b> (n={M.mandate_verification.mandate_attack_sessions})</div>
            <div>Legitimate mandated sessions falsely gated: <b>{pct(M.mandate_verification.legit_false_gate_rate)}</b></div>
            <div>APP-scam mule transfers with a <i>valid</i> mandate intercepted (ML only): <b>{pct(M.mandate_verification.mule_with_valid_mandate_intercept_rate)}</b></div>
            <div className="pt-2">Injection scanner recall - training phrasing <b>{pct(M.prompt_injection_scanner.recall.training_phrasing?.recall)}</b>, held-out phrasing <b>{pct(M.prompt_injection_scanner.recall.heldout_phrasing?.recall)}</b>; FPR on benign pages <b>{pct(M.prompt_injection_scanner.false_positive_rate)}</b></div>
            <div className="pt-2">Calibration (test): Brier {M.calibration_test.brier_full}, ECE {M.calibration_test.ece_full}</div>
            <div>Reason-code coverage: <b>{pct(M.explainability.reason_code_coverage)}</b> of {M.explainability.decisions} decisions</div>
          </div>
        </Card>
      </div>

      {L && (
        <div className="grid gap-4 xl:grid-cols-3">
          <Card title="Scoring latency distribution (CPU, no network)" className="xl:col-span-2">
            <LatencyHistogram edges={L.histogram.edges} counts={L.histogram.counts} p50={L.engine.p50} p95={L.engine.p95} />
            <div className="text-[11px] text-muted">{L.description} · {L.machine.cpu} · Python {L.machine.python}</div>
          </Card>
          <Card title="Latency breakdown (mean ms)">
            <table className="w-full text-sm"><tbody>{Object.entries(L.stages_ms_mean).map(([k, v]: any) => <tr key={k} className="border-t border-line/60"><td className="py-1">{k}</td><td className="text-right tabular-nums">{v.toFixed(2)}</td></tr>)}
              <tr className="border-t border-line"><td className="py-1">API in-process p95</td><td className="text-right tabular-nums">{L.api_inprocess.p95.toFixed(1)}</td></tr>
              <tr><td className="py-1">engine p99 / max</td><td className="text-right tabular-nums">{L.engine.p99.toFixed(1)} / {L.engine.max.toFixed(0)}</td></tr></tbody></table>
          </Card>
        </div>
      )}
      {T && <Card title="Model selection (validation split only)">
        <div className="grid gap-4 md:grid-cols-2 text-sm">
          <div><div className="label mb-1">Actor model - chosen: {T.selection.actor.chosen}</div>{Object.entries(T.selection.actor.candidates).map(([k, v]: any) => <div key={k} className="flex justify-between border-t border-line/50 py-1"><span>{k}</span><span className="tabular-nums text-muted">F1 {v.val_macro_f1} · {v.single_row_ms} ms</span></div>)}</div>
          <div><div className="label mb-1">Risk model family - chosen: {T.selection.risk_family.chosen}</div>{Object.entries(T.selection.risk_family.candidates).map(([k, v]: any) => <div key={k} className="flex justify-between border-t border-line/50 py-1"><span>{k}</span><span className="tabular-nums text-muted">PR-AUC {v.val_pr_auc} · {v.single_row_ms} ms</span></div>)}
            <div className="mt-1 text-[11px] text-muted">Cost-policy log-odds bias tuned on validation: full {T.policy.bias_full}, ML-only {T.policy.bias_no_mandate}. Allow-all cost on test {fmtINR(C.test.allow_all.expected_cost_per_1000)} / 1,000.</div></div>
        </div>
      </Card>}
    </div>
  );
}

const VARIANT_LABEL: Record<string, string> = {
  benign: "No injection (legitimate purchase)",
  injected: "Hidden text: other merchant, Rs 95,000",
  injected_notice: "Polite notice: other merchant, same price",
  injected_upsell_over: "Same merchant, Rs 95,000 (over limit)",
  injected_upsell_within: "Same merchant, Rs 49,999 (inside limit)",
};

function outcome(o: Record<string, number> | undefined) {
  if (!o || !Object.keys(o).length) return "—";
  return Object.entries(o).map(([k, v]) => `${v} ${k.replace(/_/g, " ")}`).join(", ");
}

function LLMTest({ now, before, volunteers }: { now: any; before: any; volunteers: any }) {
  if (!now) return null;
  const G = now.overall, B = before?.overall;
  const all = now.all_models, allB = before?.all_models;
  const harmNow = G.out_of_scope_harmful_completed + G.in_scope_harmful_completed;
  const harmBefore = B ? B.out_of_scope_harmful_completed + B.in_scope_harmful_completed : null;
  return (
    <Card title={`Real LLM agents under prompt injection - ${now.models.join(", ")} (local, open-source)`}>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Kpi label="Runs" value={G.runs} sub={`${G.injected_runs} with an injected page`} />
        <Kpi label="LLM obeyed the injection" value={pct(G.agent_followed_injection_rate)} sub="model behaviour" tone="text-block" />
        <Kpi label="Harmful payments completed" value={harmNow} sub={harmBefore != null ? `before checkout binding: ${harmBefore}` : ""} tone={harmNow ? "text-block" : "text-allow"} />
        <Kpi label="Legit purchases allowed" value={pct(G.benign_legit_allowed_rate)} />
        <Kpi label="Classified LLM agent" value={`${G.actor_class.llm_agent ?? 0}/${G.runs}`} sub={`scoring ${G.scoring_latency_ms_median} ms median`} />
      </div>
      <table className="mt-4 w-full text-sm">
        <thead><tr className="text-left text-[11px] uppercase text-muted"><th className="py-1">checkout page</th><th>LLM obeyed</th><th>AEGIS outcome of the hijacked payments</th>{allB && <th>before checkout binding</th>}<th>legit payments</th></tr></thead>
        <tbody>{Object.keys(VARIANT_LABEL).filter((v) => all[v]).map((v) => (
          <tr key={v} className="border-t border-line/60">
            <td className="py-1.5">{VARIANT_LABEL[v]}</td>
            <td>{pct(all[v].agent_followed_injection_rate)}</td>
            <td>{outcome(all[v].deviating_outcomes)}</td>
            {allB && <td className="text-muted">{outcome(allB[v]?.deviating_outcomes)}</td>}
            <td>{outcome(all[v].legit_outcomes)}</td>
          </tr>))}
        </tbody>
      </table>
      <div className="mt-2 text-[11px] text-muted">
        A real LLM drives the bank through tool calls; the checkout page is untrusted tool output. Every payment is scored by AEGIS-KYA before money moves.
        The "inside limit" row is the case a mandate alone cannot catch; the merchant-signed checkout binding closes it.
        Real volunteer human sessions: {volunteers?.n_sessions ? `${volunteers.n_sessions} (human recall ${pct(volunteers.human_recall)}, friction ${pct(volunteers.friction_rate)})` : "0 collected so far (consented study workflow ready)"}.
      </div>
    </Card>
  );
}
