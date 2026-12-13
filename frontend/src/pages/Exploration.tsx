import { useState } from "react";
import { api, artifactUrl } from "../api";
import { useApp, WithProject } from "../ctx";
import { useAsync, usePoll } from "../hooks";
import { useStrip } from "../shell";
import { AuthImage, Badge, Btn, Empty, ErrorBox, Field, KV, Loading, Meter, PageHeader, pathOf, Table, useConfirm, useToast } from "../ui";

const OK_OUT = ["ok", "new_state", "submitted"];
const stepTone = (o: string) => (OK_OUT.includes(o) ? "p" : o.includes("skip") || o.endsWith("_state") ? "i" : "f");

function Run({ id }: { id: number }) {
  const { can } = useApp();
  const toast = useToast();
  const confirm = useConfirm();
  const { data: run, error, setData } = useAsync(() => api(`/explorations/${id}`), [id]);
  const [page, setPage] = useState<string | null>(null);
  useStrip([["EXPLORATION", `#${id}`], ...(page ? [["PAGE", pathOf(page) || "/"] as [string, string]] : [])], `${id}:${page}`);
  const active = !run || ["queued", "running"].includes(run.status);
  usePoll(async () => setData(await api(`/explorations/${id}`)), 1500, active);
  if (error) return <ErrorBox error={error} />;
  if (!run) return <Loading what="exploration" />;
  const st = run.stats ?? {};
  const pages = st.pages ?? run.pages.length, actions = st.actions ?? run.steps.length;
  const cancel = async () => {
    if (!(await confirm.ask({ title: "Stop this exploration?", body: <p>Exploration stops at the next safe point. Everything discovered so far is kept.</p>, confirm: "Stop exploration", danger: true }))) return;
    await api(`/explorations/${id}/cancel`, { method: "POST" }); toast.push("Exploration stop requested.");
  };
  const pageList: string[] = run.pages;
  const stepsOf = (pg: string) => run.steps.filter((x: any) => pathOf(x.url) === pathOf(pg));
  const findingsOf = (pg: string) => run.findings.filter((f: any) => pathOf(f.url) === pathOf(pg));
  const curPage = page ?? null;
  const steps = curPage ? stepsOf(curPage) : run.steps;
  const finds = curPage ? findingsOf(curPage) : run.findings;
  const shot = (curPage ? finds : run.findings).find((f: any) => f.screenshot);
  const nav = curPage ? stepsOf(curPage).find((x: any) => x.action === "navigate") : null;
  return (
    <div className="exec">
      {confirm.node}
      <section className="instrument" aria-label={`Exploration ${run.id} status`}>
        <div className="ins-id">
          <span className="panel-label">{active ? "Live exploration" : "Exploration"}</span>
          <h2>Exploration #{run.id}</h2>
          <div className="row tight">{active && <span className="row tight" role="status"><span className="dot live" aria-hidden /><span className="mono" style={{ fontSize: 11 }}>EXPLORING</span></span>}<Badge value={run.status} />
            {active && can("engineer") && <Btn kind="danger" size="sm" onClick={cancel}>Stop</Btn>}</div>
        </div>
        <dl className="readouts">
          <div><dt>Pages explored</dt><dd>{pages}<small> / {run.limits.max_pages}</small></dd><dd className="rh"><Meter value={pages} max={run.limits.max_pages} label="page budget used" /></dd></div>
          <div><dt>Actions</dt><dd>{actions}<small> / {run.limits.max_actions}</small></dd><dd className="rh"><Meter value={actions} max={run.limits.max_actions} label="action budget used" /></dd></div>
          <div><dt>State coverage</dt><dd>{st.coverage != null ? `${Math.round(st.coverage * 100)}%` : "…"}</dd><dd className="rh">{st.states ?? 0} distinct states · {st.skipped_duplicates ?? 0} duplicates skipped · {st.discovered ?? 0} links discovered</dd></div>
          <div className={run.findings.some((f: any) => f.severity === "high") ? "bad" : ""}><dt>Findings</dt><dd>{run.findings.length}</dd><dd className="rh">{st.stopped_by ? `stopped: ${st.stopped_by.replace(/_/g, " ")}` : "running"}</dd></div>
        </dl>
        <div className="ins-prog">
          {run.steps.length > 0 && <div className="ticker" role="img" aria-label={`${run.steps.length} interactions, oldest to newest`}>{run.steps.map((x: any) => <span key={x.id} className={stepTone(x.outcome)} title={`#${x.seq} ${x.action}: ${x.outcome}`} />)}</div>}
          {st.error && <ErrorBox error={new Error(st.error)} />}
        </div>
      </section>

      <div className="xw">
        <section className="reg-plain xw-path" aria-label="Exploration path">
          <header className="reg-h"><span>Exploration path</span><span className="mono">{steps.length}{curPage ? ` of ${run.steps.length}` : ""} steps</span></header>
          <ol className="path">
            {steps.map((x: any) => (
              <li key={x.id} className={stepTone(x.outcome)}>
                <span className="mono n">{String(x.seq).padStart(2, "0")}</span>
                <span><b>{x.action}</b> <span className="mono">{pathOf(x.target) || "/"}</span><br />
                  <span className="muted mono">{x.outcome} · {x.state_hash || "no state"}{x.detail?.ms != null ? ` · ${x.detail.ms}ms` : ""}</span></span>
              </li>
            ))}
            {steps.length === 0 && <li className="muted">No interactions recorded for this page.</li>}
          </ol>
        </section>

        <section className="reg-plain xw-view" aria-label="Captured page and findings">
          <header className="reg-h"><span>{curPage ? `Page ${pathOf(curPage) || "/"}` : "All pages"}</span>
            {curPage && <button type="button" className="cmd-btn" onClick={() => setPage(null)}>Show all</button>}</header>
          <div className="pad stack-s">
            {nav && <p className="kvrow mono">links {nav.detail?.links ?? 0} · buttons {nav.detail?.buttons ?? 0} · inputs {nav.detail?.inputs ?? 0} · HTTP {nav.detail?.status ?? "—"}</p>}
            {shot ? <figure style={{ margin: 0 }}><figcaption className="panel-label">Capture · {shot.kind.replace(/_/g, " ")} at {pathOf(shot.url)}</figcaption><AuthImage path={artifactUrl(shot.screenshot)} alt={`Captured page for finding ${shot.kind}`} /></figure>
              : <p className="muted">The engine stores a capture only when a finding occurs on a page. {curPage ? "This page has none." : "No finding has a capture yet."}</p>}
            <h3 className="insp-h">Findings {curPage ? "on this page" : "(all pages)"} · {finds.length}</h3>
            <Table compact rowKey={(f: any) => f.id} rows={finds} empty={<Empty title="No findings">{run.status === "completed" ? "Nothing suspicious in the explored states." : "Exploring…"}</Empty>}
              cols={[{ key: "s", head: "Severity", sort: (f: any) => ["high", "medium", "low"].indexOf(f.severity), cell: (f: any) => <Badge value={f.severity} /> }, { key: "k", head: "Kind", cell: (f: any) => f.kind.replace(/_/g, " ") }, { key: "u", head: "Page", cell: (f: any) => <span className="mono">{pathOf(f.url)}</span> },
                { key: "d", head: "Detail", cell: (f: any) => <span className="muted">{Object.entries(f.detail).map(([k, v]) => `${k}: ${String(v).slice(0, 80)}`).join("; ")}</span> }]} />
          </div>
        </section>

        <aside className="xw-side">
          <section className="reg-plain" aria-label="Discovered pages">
            <header className="reg-h"><span>Page register</span><span className="mono">{pageList.length}</span></header>
            {pageList.length ? <Table follow compact stackable={false} rowKey={(pg: string) => pg} rows={pageList} onRow={(pg: string) => setPage(curPage === pg ? null : pg)} selected={(pg: string) => pg === curPage}
              cols={[{ key: "p", head: "Path", sort: (pg: string) => pathOf(pg), cell: (pg: string) => <span className="mono">{pathOf(pg) || "/"}</span> }, { key: "t", head: "Steps", sort: (pg: string) => stepsOf(pg).length, cell: (pg: string) => stepsOf(pg).length || "—", cls: "num" }, { key: "f", head: "Findings", sort: (pg: string) => findingsOf(pg).length, cell: (pg: string) => findingsOf(pg).length || "—", cls: "num" }]} /> : <p className="muted pad">No pages yet.</p>}
          </section>
          <section className="reg-plain stream" aria-label="Safety policy">
            <header className="reg-h"><span>Safety policy enforced</span></header>
            <div className="pad"><KV items={Object.entries(run.policy).map(([k, v]) => [k.replace(/_/g, " "), <span key={k} className="mono">{String(v)}</span>] as [string, React.ReactNode])} />
              <p className="muted" style={{ marginTop: 10, marginBottom: 0 }}>Actions skipped by policy this run: <b className="mono">{st.policy_skips ?? 0}</b></p></div>
          </section>
        </aside>
      </div>
    </div>
  );
}

function Body() {
  const { app, can } = useApp();
  const toast = useToast();
  const runs = useAsync(() => (app ? api<any[]>(`/applications/${app.id}/explorations`) : Promise.resolve([])), [app?.id]);
  const [sel, setSel] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  if (!app) return <Empty title="No application registered">Register an application first.</Empty>;
  const current = sel ?? runs.data?.[0]?.id ?? null;
  const start = async () => {
    setBusy(true); setErr(null);
    try { const r = await api(`/applications/${app.id}/explorations`, { method: "POST", body: {} }); setSel(r.id); await runs.reload(); toast.push(`Exploration #${r.id} started.`); } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  return (
    <div className="stack-s">
      <section className="ctl" aria-label="Exploration control">
        <span className="ctl-k">CONTROL</span>
        <b>Explore {app.name}</b>
        {runs.data && runs.data.length > 0 && <Field label="Run">{(id) => <select id={id} value={current ?? ""} onChange={(e) => setSel(Number(e.target.value))}>{runs.data!.map((r) => <option key={r.id} value={r.id}>#{r.id} · {r.status}</option>)}</select>}</Field>}
        {can("engineer") && <Btn kind="primary" busy={busy} onClick={start}>Start exploration</Btn>}
        <span className="muted grow">{app.is_synthetic ? "Synthetic target: forms are submitted with fake data; destructive-looking controls are always skipped." : "Non-synthetic target: navigation and read-only actions only. No forms are submitted."}</span>
        {err && <ErrorBox error={err} />}
      </section>
      {current ? <Run id={current} key={current} /> : <Empty title="No explorations yet">Start one to map pages, forms and failures.</Empty>}
    </div>
  );
}

export default function Exploration() {
  return (<><PageHeader eyebrow="Testing" title="Exploratory testing" sub="Autonomous but bounded: Atlas maps the application, interacts only within policy, and records every step." /><WithProject>{() => <Body />}</WithProject></>);
}
