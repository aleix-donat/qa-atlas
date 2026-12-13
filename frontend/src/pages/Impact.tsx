import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { FactorBars, ImpactGraph, RiskRanking } from "../charts";
import { useStrip } from "../shell";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { Badge, Btn, Empty, ErrorBox, Field, Loading, Notice, PageHeader, Segmented, Table, Tag, useToast } from "../ui";

const WEIGHT_KEYS = ["change_magnitude", "sensitivity", "criticality", "history", "dependency"];
const DEFAULT_W: Record<string, number> = { change_magnitude: 0.25, sensitivity: 0.2, criticality: 0.25, history: 0.15, dependency: 0.15 };

function Weights({ project, onSaved }: { project: any; onSaved: () => void }) {
  const { can, refresh } = useApp();
  const toast = useToast();
  const cur = project.config?.risk_weights ?? {};
  const [w, setW] = useState<Record<string, number>>(() => Object.fromEntries(WEIGHT_KEYS.map((k) => [k, cur[k] ?? DEFAULT_W[k]])));
  const sum = Object.values(w).reduce((a, b) => a + (Number.isFinite(b) ? b : 0), 0) || 1;
  return (
    <details>
      <summary>Scoring weights <span className="muted">· normalised to 1.00, changes are audited</span></summary>
      <div className="row" style={{ marginTop: 10, alignItems: "flex-end" }}>
        {WEIGHT_KEYS.map((k) => (
          <Field key={k} label={k.replace(/_/g, " ")}>{(id) => <><input id={id} type="number" min={0} step={0.05} style={{ width: 96 }} value={w[k]} disabled={!can("engineer")} onChange={(e) => setW({ ...w, [k]: Number(e.target.value) })} /><span className="sub-line mono">{Math.round((w[k] / sum) * 100)}% effective</span></>}</Field>
        ))}
        {can("engineer") && <Btn onClick={async () => { try { await api(`/projects/${project.id}/config`, { method: "PATCH", body: { risk_weights: w } }); await refresh(); onSaved(); toast.push("Risk weights saved. New analyses use them."); } catch (e) { toast.push((e as Error).message, "error"); } }}>Save weights</Btn>}
      </div>
    </details>
  );
}

function Body({ pid }: { pid: number }) {
  const nav = useNavigate();
  const toast = useToast();
  const { project, app, can } = useApp();
  const [res, setRes] = useState<any | null>(null);
  const [mode, setMode] = useState<"diff" | "demo">("diff");
  const [diff, setDiff] = useState("");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const scenarios = useAsync(() => api<any[]>("/demo/scenarios").catch(() => []), [pid]);
  const latest = useAsync(async () => {
    const ch = await api(`/projects/${pid}/changes?page_size=1`);
    const c = ch.items[0];
    if (!c?.assessment_id) return null;
    const a = await api(`/assessments/${c.assessment_id}`);
    return { change: { id: c.id, title: c.title, files: c.files }, assessment_id: a.id, weights: a.weights, components: a.components, plan: a.plan, ai: a.ai };
  }, [pid]);
  useEffect(() => { if (latest.data && !res) setRes(latest.data); }, [latest.data, res]);

  const analyse = async (fn: () => Promise<any>) => {
    setBusy(true); setErr(null);
    try { const out = await fn(); setRes(out.assessment ?? out); setOpen(null); latest.reload(); toast.push("Change analysed. Scores below are deterministic."); } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  const run = async () => {
    setBusy(true);
    try { const r = await api("/executions", { method: "POST", body: { project_id: pid, application_id: app!.id, assessment_id: res.assessment_id } }); toast.push(`Execution #${r.id} started with ${r.tests} tests.`); nav(`/execution/${r.id}`); }
    catch (e) { setErr(e as Error); setBusy(false); }
  };
  const comps: any[] = res?.components ?? [];
  const top = [...comps].sort((a, b) => b.score - a.score)[0];
  const sel = res?.plan.selected.length ?? 0, exc = res?.plan.excluded.length ?? 0;
  const maxScore = Math.max(1, ...(res?.plan.selected ?? []).map((s: any) => s.score));

  const focus = comps.find((c) => c.component === (open ?? top?.component));
  useStrip(res ? [["CHANGE", res.change?.title ?? "—"], ["PLAN", `${sel}/${sel + exc}`]] : [], `${res?.assessment_id}:${sel}`);
  return (
    <div className="impact-ws">
      <aside className="iw-left">
        <header className="reg-h"><span>01 · Change register</span></header>
        <div className="pad stack-s">
          <Segmented label="Change source" value={mode} onChange={setMode} options={[["diff", "Paste a diff"], ["demo", "Simulate on demo app"]]} />
          {mode === "diff" ? (
            <>
              <Field label="Title">{(id) => <input id={id} style={{ width: "100%" }} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
              <Field label="Unified diff (untrusted text; never applied or executed)">{(id) => <textarea id={id} rows={6} value={diff} onChange={(e) => setDiff(e.target.value)} placeholder="diff --git a/src/checkout/orders.py b/src/checkout/orders.py ..." />}</Field>
              <div><Btn kind="primary" busy={busy} disabled={!can("engineer") || diff.length < 20 || title.length < 2} onClick={() => analyse(() => api(`/projects/${pid}/changes`, { method: "POST", body: { title, diff } }))}>Analyse change</Btn></div>
            </>
          ) : (
            <>
              <Notice kind="demo">Demo lab: applying a scenario resets ShopLite, switches on its defects and analyses the matching synthetic diff.</Notice>
              {(scenarios.data ?? []).length === 0 ? <p className="muted">Demo scenarios need the seeded demo project.</p> : (
                <Table rowKey={(s: any) => s.id} rows={scenarios.data ?? []} cols={[
                  { key: "t", head: "Scenario", cell: (s: any) => <><b>{s.title}</b><span className="sub-line">{s.description}</span></> },
                  { key: "a", head: "", cell: (s: any) => <Btn disabled={!can("engineer") || project?.name !== "ShopLite Quality"} busy={busy} onClick={() => analyse(() => api(`/demo/scenarios/${s.id}/apply`, { method: "POST" }))}>Simulate</Btn> }]} />
              )}
            </>
          )}
          {project && <Weights project={project} onSaved={() => res && setRes({ ...res })} />}
          {err && <ErrorBox error={err} />}
        </div>
        {res && (
          <>
            <header className="reg-h"><span>Changed files</span><span className="mono">{res.change?.files?.length ?? 0}</span></header>
            <div className="pad">
              <Table compact rowKey={(f: any) => f.path} rows={res.change?.files ?? []}
                cols={[{ key: "p", head: "File", cell: (f: any) => <><span className="mono" style={{ overflowWrap: "anywhere" }}>{f.path}</span>{Object.keys(f.sensitive ?? {}).length > 0 && <span className="sub-line">sensitive: {Object.entries(f.sensitive).map(([k, v]) => `${k}×${v}`).join(", ")}</span>}</> },
                  { key: "a", head: "+", cell: (f: any) => f.added, cls: "num" }, { key: "r", head: "−", cell: (f: any) => f.removed, cls: "num" }]} />
            </div>
          </>
        )}
      </aside>

      <section className="iw-main">
        {latest.loading && !res ? <div className="pad"><Loading what="latest assessment" /></div> : latest.error ? <div className="pad"><ErrorBox error={latest.error} /></div> : !res ? <div className="pad"><Empty title="No change analysed yet">Provide a diff or simulate a scenario on the left.</Empty></div> : (
          <>
            <header className="reg-h"><span>02 · Dependency analysis</span><span className="mono">{res.change?.title}</span></header>
            <dl className="figs">
              <div><dt>Highest component risk</dt><dd className="mono">{top ? top.score : "—"}</dd><dd>{top ? <><b>{top.component}</b> <Badge value={top.level} /></> : "no component matched"}</dd></div>
              <div><dt>Tests selected</dt><dd className="mono">{sel}/{sel + exc}</dd><dd className="muted">threshold {res.plan.threshold}</dd></div>
              <div><dt>Excluded</dt><dd className="mono">{exc}</dd><dd className="muted">each with a stated reason</dd></div>
            </dl>
            <div className="pad stack-s">
              {res.ai && (res.ai.used ? <Notice><span><b>AI interpretation ({res.ai.provider}).</b> {res.ai.summary}<ul style={{ margin: "6px 0" }}>{res.ai.concerns?.map((c: any, i: number) => <li key={i}><span className="mono">{c.file}</span>: {c.concern}</li>)}</ul><i>{res.ai.disclaimer}</i></span></Notice>
                : <Notice kind="warn"><span><b>Degraded mode:</b> {res.ai.reason}. Risk scores are deterministic and unaffected.</span></Notice>)}
              {comps.length === 0 ? <Empty title="No component matched the changed files">Define components with file globs in Applications.</Empty> : (
                <>
                  <h2 className="sr-only">Risk by component</h2>
                  <ImpactGraph files={res.change?.files ?? []} comps={comps} tests={res.plan.selected} picked={open} onPick={setOpen} />
                  <RiskRanking items={comps} threshold={res.plan.threshold} picked={open} onPick={(c) => setOpen(open === c ? null : c)} />
                </>
              )}
            </div>
          </>
        )}
      </section>

      <aside className="iw-right" aria-label="Risk inspector">
        <header className="reg-h"><span>03 · Risk inspector</span>{focus && <span className="mono">{focus.component}</span>}</header>
        <div className="pad stack-s">
          {focus ? (
            <>
              <div className="row tight"><b style={{ fontSize: 17 }}>{focus.component}</b><Badge value={focus.level} /><span className="mono">{focus.score}</span>{!focus.direct && <Tag>indirect</Tag>}</div>
              <p style={{ margin: 0 }}>{focus.reason}</p>
              {(focus.routes ?? []).length > 0 && <p className="muted" style={{ margin: 0 }}>Routes: <span className="mono">{focus.routes.join(", ")}</span></p>}
              <h3 className="insp-h">Why this score</h3>
              <FactorBars factors={focus.factors} />
              <p className="muted" style={{ fontSize: 11 }}>Weights: {Object.entries(res.weights).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")}</p>
            </>
          ) : <p className="muted">Analyse a change, then select a component in the graph to see exactly how its score was built.</p>}
        </div>
      </aside>

      {res && (
        <section className="iw-plan">
          <header className="reg-h"><span>04 · Test selection register</span>
            <Btn kind="primary" size="sm" busy={busy} disabled={!can("engineer") || !app || sel === 0} onClick={run}>Run prioritised plan ({sel})</Btn></header>
          <div className="pad">
            <p className="muted">{res.plan.summary} (threshold {res.plan.threshold}).</p>
            <div className="cols c2">
              <div><h3 className="insp-h">Selected, in execution order</h3>
                <Table rowKey={(s: any) => s.test_id} rows={res.plan.selected} empty={<Empty title="No tests selected" />}
                  cols={[{ key: "p", head: "#", cell: (s: any) => s.priority, cls: "num" },
                    { key: "n", head: "Test", cell: (s: any) => <>{s.name} {s.flaky && <Badge value="flaky" />}<span className="sub-line">{s.reasons.join("; ")}</span></> },
                    { key: "s", head: "Score", sort: (s: any) => s.score, cell: (s: any) => <span className="row tight" style={{ justifyContent: "flex-end", flexWrap: "nowrap" }}><span className="lane" style={{ width: 54, minWidth: 0 }} aria-hidden><i style={{ width: `${(s.score / maxScore) * 100}%`, background: "var(--accent)" }} /></span>{s.score}</span>, cls: "num" }]} /></div>
              <div><h3 className="insp-h">Excluded, with reason</h3>
                <Table rowKey={(s: any) => s.test_id} rows={res.plan.excluded} empty={<Empty title="Nothing excluded" />}
                  cols={[{ key: "n", head: "Test", cell: (s: any) => s.name }, { key: "r", head: "Why excluded", cell: (s: any) => <span className="muted">{s.reason}</span> }]} /></div>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}

export default function Impact() {
  return (<><PageHeader eyebrow="Quality intelligence" title="Change impact" sub="From diff to prioritised test plan. Scores are a transparent weighted sum; every factor shows its contribution and reason." /><WithProject>{(p) => <Body pid={p.id} />}</WithProject></>);
}
