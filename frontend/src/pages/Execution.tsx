import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, evidenceUrl } from "../api";
import { useApp, WithProject } from "../ctx";
import { useAsync, usePoll } from "../hooks";
import { useStrip } from "../shell";
import { AuthImage, Badge, Btn, Empty, ErrorBox, Field, fmtMs, fmtTime, parseTs, KV, Loading, PageHeader, pathOf, SeedTag, Table, Tag, Term, useConfirm, useToast } from "../ui";

const ACTIVE = ["queued", "running"];
const BAD = ["failed", "error", "timeout"];

export function ResultEvidence({ rid }: { rid: number }) {
  const { data, error, loading } = useAsync(() => api(`/results/${rid}`), [rid]);
  if (loading) return <Loading what="evidence" />;
  if (error) return <ErrorBox error={error} />;
  if (!data) return null;
  const shot = data.evidence.find((e: any) => e.kind === "screenshot");
  const consoleMsgs = data.evidence.filter((e: any) => e.kind === "console").flatMap((e: any) => e.data.messages);
  const net = data.evidence.filter((e: any) => e.kind === "network").flatMap((e: any) => e.data.events ?? []);
  return (
    <div className="stack">
      {(data.expected || data.error_message) && <div className="diffblock"><div className="exp"><span className="label">Expected</span>{data.expected ?? "—"}</div><div className="act"><span className="label">Actual</span>{data.actual ?? data.error_message ?? "—"}</div></div>}
      <div>{shot ? <AuthImage path={evidenceUrl(shot.id)} alt={`Final page state of ${data.test.name}`} /> : <Empty title="No screenshot">API tests record HTTP exchanges instead.</Empty>}</div>
      <div><span className="panel-label">Console ({consoleMsgs.length})</span>
        {consoleMsgs.length ? <Term label="Console" lines={consoleMsgs.map((m: any) => ({ text: `[${m.type}] ${m.text}`, level: m.type === "warning" ? "warn" : "error" }))} /> : <p className="muted">No console errors or warnings.</p>}</div>
      <div><span className="panel-label">Network ({net.length})</span>
        <Table compact rowKey={(_n: any, i: number) => i} rows={net.filter((n: any) => n.resource !== "image").slice(0, 12)} empty={<p className="muted">No browser network events.</p>}
          cols={[{ key: "m", head: "Method", cell: (n: any) => <span className="mono">{n.method}</span> }, { key: "u", head: "URL", cell: (n: any) => <span className="mono">{pathOf(n.url)}</span> }, { key: "s", head: "Status", cell: (n: any) => <Badge value={n.status >= 400 || n.status === 0 ? "failed" : "passed"} label={String(n.status || n.failure)} /> }]} /></div>
      {data.status !== "passed" && <p><Link className="btn primary" to={`/investigation/${rid}`}>Open full investigation →</Link></p>}
    </div>
  );
}

function Live({ id }: { id: number }) {
  const { can } = useApp();
  const toast = useToast();
  const confirm = useConfirm();
  const { data: ex, error, setData } = useAsync(() => api(`/executions/${id}`), [id]);
  const [sel, setSel] = useState<any | null>(null);
  const [now, setNow] = useState(Date.now());
  const active = !!ex && ACTIVE.includes(ex.status);
  usePoll(async () => { setData(await api(`/executions/${id}`)); setNow(Date.now()); }, 1000, active || !ex);
  useStrip([["EXEC", `#${id}`], ["STATE", ex?.status ?? "…"]], `${id}:${ex?.status}`);
  if (error) return <ErrorBox error={error} />;
  if (!ex) return <Loading what="execution" />;
  const counts: Record<string, number> = {};
  ex.results.forEach((r: any) => (counts[r.status] = (counts[r.status] ?? 0) + 1));
  const total = ex.results.length;
  const done = total - (counts.queued ?? 0) - (counts.running ?? 0);
  const failed = BAD.reduce((a, k) => a + (counts[k] ?? 0), 0);
  const browsers = ex.results.filter((r: any) => r.test_type === "browser" && r.status === "running").length;
  const maxMs = Math.max(1, ...ex.results.map((r: any) => r.duration_ms ?? 0));
  const elapsed = ex.summary?.duration_ms ?? (ex.started_at ? Math.max(0, now - parseTs(ex.started_at).getTime()) : null);
  const cancel = async () => {
    if (!(await confirm.ask({ title: `Cancel execution #${id}?`, body: <p>Running browsers are terminated immediately and unstarted tests are marked cancelled. Results already recorded are kept.</p>, confirm: "Cancel execution", danger: true }))) return;
    try { await api(`/executions/${id}/cancel`, { method: "POST" }); toast.push(`Execution #${id} cancelled.`); } catch (e) { toast.push((e as Error).message, "error"); }
  };
  const seed = ex.trigger === "seed";
  return (
    <div className="exec">
      {confirm.node}
      <section className="instrument" aria-label={`Execution ${ex.id} status`}>
        <div className="ins-id">
          <span className="panel-label">{seed ? "Historical run" : active ? "Live run" : "Run"}</span>
          <h2>Execution #{ex.id}</h2>
          <div className="row tight">{active && <span className="row tight" role="status"><span className="dot live" aria-hidden /><span className="mono" style={{ fontSize: 11 }}>LIVE · POLL 1s</span></span>}<Badge value={ex.status} />{seed ? <SeedTag /> : <Tag>{ex.trigger}</Tag>}
            {active && can("engineer") && <Btn kind="danger" size="sm" onClick={cancel}>Cancel</Btn>}</div>
        </div>
        <dl className="readouts">
          <div className="ok"><dt>Passed</dt><dd>{counts.passed ?? 0}</dd></div>
          <div className={failed ? "bad" : ""}><dt>Failed</dt><dd>{failed}</dd></div>
          <div><dt>Running / queued</dt><dd>{counts.running ?? 0}<small> / {counts.queued ?? 0}</small></dd><dd className="rh">{browsers} browser{browsers === 1 ? "" : "s"} active</dd></div>
          <div><dt>Elapsed</dt><dd>{fmtMs(elapsed)}</dd><dd className="rh">started {fmtTime(ex.started_at)}</dd></div>
        </dl>
        <div className="ins-prog">
          <div className="ticker" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-label="Execution progress">
            {ex.results.map((r: any) => <span key={r.id} className={r.status === "passed" ? "p" : BAD.includes(r.status) ? "f" : r.status === "running" ? "r" : "i"} title={`${r.test_name}: ${r.status}`} />)}
          </div>
          <p className="mono" style={{ fontSize: 11, margin: "6px 0 0", color: "var(--on-dark-2)" }}>{done}/{total} COMPLETE · {Object.entries(counts).map(([k, v]) => `${v} ${k}`).join(" · ")}</p>
        </div>
      </section>

      <div className="exec-ws">
        <section className="reg-plain" aria-label="Execution matrix">
          <header className="reg-h"><span>Execution matrix</span><span className="mono">{total} tests</span></header>
          <Table follow rowKey={(r: any) => r.id} rows={ex.results} onRow={(r: any) => setSel(r)} selected={(r: any) => sel?.id === r.id}
            cols={[{ key: "n", head: "Test", sort: (r: any) => r.test_name, cell: (r: any) => <>{r.test_name}<span className="sub-line">{r.error_message ?? (r.failure_category === "recovered_on_retry" ? "passed after retry" : "")}</span></> },
              { key: "t", head: "Type", cell: (r: any) => <Tag>{r.test_type}</Tag> }, { key: "s", head: "Status", sort: (r: any) => r.status, cell: (r: any) => <Badge value={r.status} /> },
              { key: "d", head: "Duration", sort: (r: any) => r.duration_ms ?? 0, cell: (r: any) => <span className="row tight" style={{ flexWrap: "nowrap", justifyContent: "flex-end" }}><span className={`lane ${BAD.includes(r.status) ? "bad" : r.status === "passed" ? "ok" : ""}`} style={{ width: 70, minWidth: 0 }} aria-hidden><i style={{ width: `${((r.duration_ms ?? 0) / maxMs) * 100}%` }} /></span>{fmtMs(r.duration_ms)}</span>, cls: "num" },
              { key: "a", head: "Tries", cell: (r: any) => r.attempts || "", cls: "num" },
              { key: "i", head: "", cell: (r: any) => BAD.includes(r.status) && !seed && <Link to={`/investigation/${r.id}`} onClick={(e) => e.stopPropagation()}>Investigate</Link> }]} />
        </section>
        <section className="reg-plain evid" aria-label="Diagnostic evidence">
          <header className="reg-h"><span>Diagnostic evidence</span>{sel && <span className="mono">result #{sel.id}</span>}</header>
          <div className="pad">
            {!sel ? <p className="muted">Select a result in the matrix (click, or ↑↓). Evidence is kept apart from the live stream: screenshot, console and network of that result.</p>
              : seed ? <p className="muted">Seeded demo results carry no stored evidence.</p>
              : <div className="stack-s"><h3 style={{ margin: 0 }}>{sel.test_name}</h3><KV items={[["Status", <Badge key="s" value={sel.status} />], ["Duration", fmtMs(sel.duration_ms)], ["Attempts", sel.attempts]]} /><ResultEvidence rid={sel.id} /></div>}
          </div>
        </section>
        <section className="reg-plain stream" aria-label="Event stream">
          <header className="reg-h"><span>Event stream</span>{active ? <span className="row tight"><span className="dot live" aria-hidden /><span className="mono">STREAMING</span></span> : <span className="mono">closed</span>}</header>
          <Term label="Execution event log" lines={ex.event_log.length ? ex.event_log.map((e: any) => ({ ts: new Date(e.ts * 1000).toLocaleTimeString(), text: e.msg, level: e.level })) : [{ text: active ? "waiting for events…" : "no events recorded" }]} />
        </section>
      </div>
    </div>
  );
}

function Body({ pid }: { pid: number }) {
  const nav = useNavigate();
  const { id } = useParams();
  const { app, can } = useApp();
  const toast = useToast();
  const confirm = useConfirm();
  const suites = useAsync(() => api<any[]>(`/projects/${pid}/suites`), [pid]);
  const list = useAsync(() => api(`/projects/${pid}/executions?page_size=8`), [pid, id]);
  const [suite, setSuite] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  usePoll(list.reload, 3000, true);
  const start = async (repeat = 1) => {
    if (repeat > 1 && !(await confirm.ask({ title: "Run the suite 5 times?", body: <p>Runs execute one after another to build real reliability history. This can take several minutes; you can leave this page and it keeps going until the last run starts.</p>, confirm: "Run 5×" }))) return;
    setBusy(true); setErr(null);
    try {
      let last = 0;
      for (let i = 0; i < repeat; i++) {
        const r = await api("/executions", { method: "POST", body: { project_id: pid, application_id: app!.id, suite_id: Number(suite) } });
        last = r.id;
        if (repeat > 1) { for (let t = 0; t < 600; t++) { const e = await api(`/executions/${r.id}`); if (!ACTIVE.includes(e.status)) break; await new Promise((res) => setTimeout(res, 1000)); } }
      }
      toast.push(repeat > 1 ? `Finished ${repeat} sequential runs.` : `Execution #${last} started.`);
      nav(`/execution/${last}`);
    } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  return (
    <div className="stack-s">
      {confirm.node}
      <section className="ctl" aria-label="Execution control">
        <span className="ctl-k">CONTROL</span>
        <Field label="Suite">{(sid) => <select id={sid} value={suite} onChange={(e) => setSuite(e.target.value)}><option value="">choose…</option>{suites.data?.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.test_ids.length})</option>)}</select>}</Field>
        <Btn kind="primary" busy={busy} disabled={!suite || !app || !can("engineer")} onClick={() => start(1)}>Run once</Btn>
        <Btn busy={busy} disabled={!suite || !app || !can("engineer")} onClick={() => start(5)} title="Runs the suite 5 times sequentially to build real reliability history">Run 5× (builds history)</Btn>
        <span className="muted">Risk-prioritised plans start from Change Impact.</span>
        {err && <ErrorBox error={err} />}
      </section>
      {id ? <Live id={Number(id)} /> : null}
      <section className="reg-plain" aria-label="Recent executions">
        <header className="reg-h"><span>Execution register</span><span className="mono">latest 8</span></header>
        {list.loading && !list.data ? <Loading /> : (
          <Table follow rowKey={(e: any) => e.id} rows={list.data?.items ?? []} onRow={(e: any) => nav(`/execution/${e.id}`)} selected={(e: any) => String(e.id) === id} empty={<Empty title="No executions yet">Pick a suite above and run it.</Empty>}
            cols={[{ key: "i", head: "#", sort: (e: any) => e.id, cell: (e: any) => e.id, cls: "num" }, { key: "s", head: "Status", cell: (e: any) => <Badge value={e.status} /> }, { key: "t", head: "Trigger", cell: (e: any) => e.trigger === "seed" ? <SeedTag /> : <Tag>{e.trigger}</Tag> },
              { key: "c", head: "Counts", cell: (e: any) => Object.entries(e.summary?.counts ?? {}).map(([k, v]) => `${v} ${k}`).join(", ") }, { key: "w", head: "When", cell: (e: any) => <span className="mono">{fmtTime(e.created_at)}</span> }]} />
        )}
      </section>
    </div>
  );
}

export default function Execution() {
  return (<><PageHeader eyebrow="Testing" title="Live executions" sub="Run suites or prioritised plans, watch progress and evidence arrive, and cancel safely. Browsers run in isolated child processes and are killed on cancel or timeout." /><WithProject>{(p) => <Body pid={p.id} />}</WithProject></>);
}
