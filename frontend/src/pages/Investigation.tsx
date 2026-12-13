import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, evidenceUrl, getToken } from "../api";
import { HistoryStrip } from "../charts";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { useStrip } from "../shell";
import { AuthImage, Badge, Btn, Confidence, Empty, ErrorBox, fmtMs, fmtTime, KV, Loading, Metric, Notice, PageHeader, Panel, pathOf, Search, Table, Tag, Term, useToast } from "../ui";

const REVIEWS: [string, string, "primary" | "default"][] = [
  ["confirm_defect", "Confirm application defect", "primary"], ["test_issue", "Test issue (not an app bug)", "default"],
  ["infrastructure", "Infrastructure problem", "default"], ["dismiss", "Dismiss", "default"],
];
const TIERS = [["confirmed", "Confirmed observations", "✓"], ["probable", "Probable explanations", "▲"], ["hypothesis", "Unverified hypotheses", "?"]] as const;

function EvidenceViewer({ e, rid }: { e: any; rid: number }) {
  const d = e.data ?? {};
  if (e.kind === "screenshot") return <AuthImage path={evidenceUrl(e.id)} alt="Screenshot of the page when the test failed" />;
  if (e.kind === "console") {
    const m: any[] = d.messages ?? [];
    return m.length ? <Term label="Browser console" lines={m.map((x) => ({ text: `[${x.type}] ${x.text}`, level: x.type === "warning" ? "warn" : "error" }))} /> : <p className="muted">No console messages.</p>;
  }
  if (e.kind === "network") {
    const ev: any[] = d.events ?? [];
    return (
      <Table compact rowKey={(_n: any, i: number) => i} rows={ev.filter((n) => n.resource !== "image").slice(0, 60)} empty={<p className="muted">No network events.</p>}
        cols={[{ key: "m", head: "Method", cell: (n: any) => <span className="mono">{n.method}</span> }, { key: "u", head: "URL", cell: (n: any) => <span className="mono">{pathOf(n.url)}</span> },
          { key: "s", head: "Status", cell: (n: any) => <Badge value={n.status >= 400 || n.status === 0 ? "failed" : "passed"} label={String(n.status || n.failure)} /> }]} />
    );
  }
  if (e.kind === "log") {
    const l: any[] = d.entries ?? [];
    return l.length ? <Term label="Application log" lines={l.map((x) => ({ text: `[${x.level}] ${x.msg}${x.trace ? ` — ${x.trace}` : ""}`, level: x.level === "ERROR" ? "error" : "warn" }))} /> : <p className="muted">No application log entries in the window.</p>;
  }
  if (e.kind === "http") {
    return <><KV items={[["Exchange", e.title], ["Status", <Badge key="s" value={d.status >= 400 ? "failed" : "passed"} label={String(d.status)} />]]} />{d.body_snippet && <pre className="code" style={{ marginTop: 10 }}>{String(d.body_snippet).slice(0, 1500)}</pre>}</>;
  }
  if (e.kind === "trace") return <TraceDownload id={e.id} rid={rid} />;
  return <pre className="code" aria-label={`${e.kind} evidence`}>{JSON.stringify(d, null, 2).slice(0, 6000)}</pre>;
}

function TraceDownload({ id, rid }: { id: number; rid: number }) {
  const dl = async () => {
    const res = await fetch(`/api/v1${evidenceUrl(id)}`, { headers: { authorization: `Bearer ${getToken()}` } });
    const a = document.createElement("a"); a.href = URL.createObjectURL(await res.blob()); a.download = `trace-${rid}.zip`; a.click();
  };
  return <div className="stack-s"><p>Full Playwright trace: every action, DOM snapshot and network call.</p><div><Btn kind="primary" onClick={dl}>Download trace (zip)</Btn></div><p className="muted">Open with <span className="mono">npx playwright show-trace trace.zip</span></p></div>;
}

/** Draggable + keyboard-operable divider; width persists per workstation. */
function useSplit(key: string, def: number, min: number, max: number) {
  const [w, setW] = useState(() => Number(localStorage.getItem(key)) || def);
  const set = (v: number) => { const c = Math.max(min, Math.min(max, v)); setW(c); localStorage.setItem(key, String(c)); };
  const onPointerDown = (e: React.PointerEvent) => {
    const x0 = e.clientX, w0 = w;
    const mv = (ev: PointerEvent) => set(w0 - (ev.clientX - x0));
    const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
  };
  const onKeyDown = (e: React.KeyboardEvent) => { if (e.key === "ArrowLeft") { e.preventDefault(); set(w + 24); } if (e.key === "ArrowRight") { e.preventDefault(); set(w - 24); } };
  return { w, handle: { role: "separator", "aria-orientation": "vertical" as const, "aria-label": "Resize reasoning panel", "aria-valuenow": w, "aria-valuemin": min, "aria-valuemax": max, tabIndex: 0, onPointerDown, onKeyDown } };
}

function Workspace({ rid }: { rid: number }) {
  const { can } = useApp();
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(() => api(`/results/${rid}`), [rid]);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const split = useSplit("qa-atlas-split-reason", 380, 280, 620);
  useStrip([["RESULT", `#${rid}`], ["STATE", data?.status ?? "…"]], `${rid}:${data?.status}`);
  if (loading && !data) return <Loading what="investigation" />;
  if (error) return <ErrorBox error={error} retry={reload} />;
  if (!data) return null;
  const inv = data.investigation;
  const ev = data.evidence as any[];
  const timeline = [...ev].sort((a, b) => a.seq_ms - b.seq_ms);
  const cur = timeline.find((e) => e.id === sel) ?? timeline.find((e) => e.kind === "screenshot") ?? timeline[0];
  const tone = (e: any) => (e.kind === "http" && e.data?.status >= 400 ? "bad" : e.kind === "console" || e.kind === "log" ? "warn" : "");
  const review = async (decision: string, label: string) => {
    setBusy(true);
    try { await api(`/results/${rid}/review`, { method: "POST", body: { decision, comment } }); setComment(""); await reload(); toast.push(`Decision recorded: ${label}. It is audited.`); }
    catch (e) { toast.push((e as Error).message, "error"); } finally { setBusy(false); }
  };
  const investigate = async () => { try { await api(`/results/${rid}/investigate`, { method: "POST" }); await reload(); toast.push("Investigation updated."); } catch (e) { toast.push((e as Error).message, "error"); } };
  const tiers: Record<string, any[]> = { confirmed: [], probable: [], hypothesis: [] };
  (inv?.findings ?? []).forEach((f: any) => tiers[f.tier]?.push(f));
  const prior: any[] = inv?.history?.prior_runs ?? [];
  const failedCount = ev.filter((e) => e.kind === "http" && e.data?.status >= 400).length;

  return (
    <div className="station" style={{ ["--rw" as any]: `${split.w}px` }}>
      <section className="band" aria-label="Failure summary">
        <div className="band-id">
          <span className="panel-label">Result #{rid}</span>
          <h2 className="band-title">{data.test.name}</h2>
          <div className="row tight"><Badge value={data.status} />{data.failure_category && <Badge value="idle" label={data.failure_category} />}<Tag>attempts {data.attempts}</Tag><Tag>{fmtMs(data.duration_ms)}</Tag>{data.version_label && <Tag>{data.version_label}</Tag>}</div>
        </div>
        <div className="band-diff">
          <div className="exp"><span className="label">Expected</span>{data.expected ?? "—"}</div>
          <div className="act"><span className="label">Actual</span>{data.actual ?? "—"}</div>
          <div className="at"><span className="label">Failed at</span><span className="mono">{data.stage ?? "—"}</span> · {data.error_message ?? "—"}</div>
        </div>
        <div className="band-verdict">
          <span className="panel-label">Diagnosis</span>
          <h2 className="band-class">Likely cause</h2>
          {inv ? <><div className="row between"><b className="v-name">{inv.classification.replace(/_/g, " ")}</b><Badge value={inv.classification} /></div><Confidence value={inv.confidence} /></> : <span className="muted">Not investigated yet.</span>}
        </div>
      </section>

      <div className="bench-grid">
        <aside className="reg reg-tl" aria-label="Evidence timeline">
          <header className="reg-h"><span>Evidence timeline</span><span className="mono">{ev.length}{failedCount > 0 ? ` · ${failedCount} failing` : ""}</span></header>
          {timeline.length === 0 ? <p className="muted pad">No evidence was captured for this result.</p> : (
            <ul className="tl" aria-label="Evidence">
              {timeline.map((e) => (
                <li key={e.id} className={tone(e)}>
                  <button type="button" aria-current={cur?.id === e.id} onClick={() => setSel(e.id)}>
                    <span className="pin" /><span className="t">+{fmtMs(e.seq_ms)}</span>
                    <span className="tl-title"><b>{e.kind}</b> #{e.id}<br /><span style={{ color: "var(--text-3)" }}>{e.title}</span></span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <header className="reg-h"><span>History of this test</span></header>
          <div className="pad stack-s">
            {inv?.history?.flaky ? <>
              <div className="kvline"><span>Reliability</span><b className="mono">{inv.history.flaky.reliability}</b></div>
              <div className="kvline"><span>Prior runs</span><b className="mono">{inv.history.flaky.runs}</b></div>
              <div className="kvline"><span>Failure rate</span><b className="mono">{Math.round(inv.history.flaky.fail_rate * 100)}%</b></div>
              <div className="row tight"><Badge value={inv.history.flaky.classification} /><HistoryStrip statuses={prior.map((p) => p.status).reverse()} /></div>
            </> : <p className="muted">No prior runs.</p>}
            {inv?.history?.related_failures?.length > 0 && <p style={{ margin: 0 }}>Related failures in this execution: {inv.history.related_failures.map((r: any) => <Link key={r.result_id} to={`/investigation/${r.result_id}`}> #{r.result_id}</Link>)}</p>}
            {prior.length > 0 && <details><summary>Prior executions ({prior.length})</summary>
              <Table compact rowKey={(_h: any, i: number) => i} rows={prior} cols={[{ key: "s", head: "Result", cell: (h: any) => <Badge value={h.status} /> }, { key: "v", head: "Version", cell: (h: any) => h.version ?? "—" }, { key: "d", head: "Duration", cell: (h: any) => fmtMs(h.duration_ms), cls: "num" }]} /></details>}
          </div>
        </aside>

        <section className="reg reg-insp" aria-label="Evidence inspector">
          <header className="reg-h"><span>Evidence inspector</span>{cur && <span className="mono">{cur.kind} · #{cur.id} · {cur.title}</span>}</header>
          <div className="insp-body">{cur ? <EvidenceViewer e={cur} rid={rid} /> : <p className="muted">Nothing to inspect.</p>}</div>
          {inv && (
            <div className="insp-notes">
              {inv.ai?.used ? <Notice><span><b>AI summary ({inv.ai.provider}):</b> {inv.ai.summary}<br /><i>{inv.ai.disclaimer}</i> {inv.ai.hypotheses_dropped ? `${inv.ai.hypotheses_dropped} hypothesis(es) dropped for citing non-existent evidence.` : ""}</span></Notice>
                : <Notice kind="warn"><span><b>AI unavailable (degraded mode):</b> {inv.ai?.reason}. Findings are deterministic rules over collected evidence.</span></Notice>}
              <h3>Suggested next steps</h3>
              <ol className="steps">{inv.next_steps.map((s: string) => <li key={s}>{s}</li>)}</ol>
            </div>
          )}
        </section>

        <div className="splitter" {...split.handle} title="Drag or use ← → to resize" />

        <aside className="reg reg-reason" aria-label="Reasoning and review">
          <header className="reg-h"><span>Findings by evidential strength</span></header>
          <div className="pad">
            {inv ? <>
              <p style={{ marginTop: 0 }}>{inv.summary}</p>
              {inv.confidence < 0.6 && <Notice kind="warn">Low confidence: treat this as a lead to verify, not a conclusion.</Notice>}
              <p className="muted" style={{ fontSize: 12 }}>{inv.history?.confidence_note}</p>
            </> : <Empty title="Not investigated yet">{can("engineer") && <Btn kind="primary" onClick={investigate}>Run investigation</Btn>}</Empty>}
            {inv && TIERS.map(([t, title, glyph]) => (
              <div key={t}>
                <h3 className={`tier-h ${t}`}><span aria-hidden>{glyph}</span>{title} <span className="mono">({tiers[t].length})</span></h3>
                {tiers[t].length === 0 ? <p className="muted" style={{ fontSize: 12 }}>None.</p> : tiers[t].map((f, i) => (
                  <div key={i} className={`finding ${t}`}>{f.statement}
                    <div className="meta">
                      {f.source === "ai" ? <Tag kind="ai">AI hypothesis</Tag> : <Tag>rule</Tag>}
                      {f.evidence_ids.length ? f.evidence_ids.map((id: number) => <button key={id} type="button" className="linkish" onClick={() => setSel(id)}>evidence #{id}</button>) : <span>no direct evidence cited</span>}
                      <span>→ {f.classification_hint.replace(/_/g, " ")}</span>
                    </div>
                  </div>
                ))}
              </div>
            ))}
          </div>
          <section className="decision" aria-label="Human review">
            <div className="stack-s">
              <p style={{ margin: 0 }}><b>Only a human decision confirms a defect.</b> <span className="muted">AI and rules propose; this record is audited and attributed.</span></p>
              {data.reviews.map((r: any) => <p key={r.id} style={{ margin: 0 }}><Badge value={r.decision === "confirm_defect" ? "confirmed" : "idle"} label={r.decision} /> by <span className="mono">{r.reviewer}</span> · {fmtTime(r.created_at)}{r.comment && ` — “${r.comment}”`}</p>)}
              {can("engineer") ? (
                <>
                  <div className="field"><label htmlFor="rc">Comment (optional)</label><textarea id="rc" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} /></div>
                  <div className="row">{REVIEWS.map(([k, l, kind]) => <Btn key={k} busy={busy} kind={kind} onClick={() => review(k, l)}>{l}</Btn>)}<span className="grow" /><Btn kind="quiet" onClick={investigate}>Re-run investigation</Btn></div>
                </>
              ) : <p className="muted" style={{ margin: 0 }}>Viewers cannot record review decisions.</p>}
            </div>
          </section>
        </aside>
      </div>
    </div>
  );
}

function List({ pid }: { pid: number }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useAsync(() => api(`/projects/${pid}/failures?page_size=30`), [pid]);
  if (loading && !data) return <Loading what="failures" />;
  if (error) return <ErrorBox error={error} retry={reload} />;
  const items = (data.items as any[]).filter((f) => f.test_name.toLowerCase().includes(q.toLowerCase()));
  const pending = (data.items as any[]).filter((f) => !f.review).length;
  return (
    <div className="stack">
      <div className="cols c3">
        <Metric rule label="Failures on record" value={data.total ?? data.items.length} hint="real executions only" />
        <Metric rule label="Awaiting human review" value={pending} tone={pending ? "warn" : "ok"} hint="of the latest 30" />
        <Metric rule label="Investigated" value={(data.items as any[]).filter((f) => f.classification).length} hint="rules + optional AI" />
      </div>
      <Panel label="Queue" title="Recent failures" aside={<Search value={q} onChange={setQ} label="Filter by test name" />}>
        <Table rowKey={(f: any) => f.result_id} rows={items} onRow={(f: any) => nav(`/investigation/${f.result_id}`)}
          empty={<Empty title={q ? "No failures match" : "No failures recorded"}>{q ? "Clear the filter to see all." : "Run an execution against a defective demo scenario to see investigations."}</Empty>}
          cols={[{ key: "t", head: "Test", cell: (f: any) => <b>{f.test_name}</b> }, { key: "c", head: "Category", cell: (f: any) => f.category ?? "—" }, { key: "k", head: "Likely cause", cell: (f: any) => (f.classification ? <Badge value={f.classification} /> : "—") },
            { key: "f", head: "Confidence", cell: (f: any) => (f.confidence != null ? <Confidence value={f.confidence} /> : "—") }, { key: "r", head: "Review", cell: (f: any) => (f.review ? <Badge value="approved" label={f.review} /> : <Badge value="pending" />) },
            { key: "w", head: "When", cell: (f: any) => <span className="mono">{fmtTime(f.at)}</span> }]} />
      </Panel>
    </div>
  );
}

export default function Investigation() {
  const { resultId } = useParams();
  return (
    <>
      <PageHeader eyebrow="Investigation" title="Failure analysis" sub="Expected versus actual, correlated evidence, and an honest split between what was observed, what is probable and what is only hypothesised.">
        {resultId && <Link className="btn" to="/investigation">← All failures</Link>}
      </PageHeader>
      <WithProject>{(p) => (resultId ? <Workspace rid={Number(resultId)} /> : <List pid={p.id} />)}</WithProject>
    </>
  );
}
