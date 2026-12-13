import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, artifactUrl } from "../api";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { useStrip } from "../shell";
import { AuthImage, Badge, Btn, Empty, ErrorBox, Field, fmtTime, KV, Loading, Notice, PageHeader, pathOf, Segmented, Table, useToast } from "../ui";

const IMPACTS = ["critical", "serious", "moderate", "minor"] as const;

function A11y({ aid }: { aid: number }) {
  const { can } = useApp();
  const toast = useToast();
  const [path, setPath] = useState("/products");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const scans = useAsync(() => api<any[]>(`/applications/${aid}/a11y-scans`), [aid]);
  const cur = scans.data?.find((s) => s.id === sel) ?? scans.data?.[0];
  const scan = async () => {
    setBusy(true); setErr(null);
    try { const r = await api(`/applications/${aid}/a11y-scans`, { method: "POST", body: { path } }); setSel(r.id); await scans.reload(); toast.push(`Scan of ${path} complete.`); } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  const [vsel, setVsel] = useState<string | null>(null);
  const vio = cur?.violations?.find((x: any) => x.id === vsel) ?? cur?.violations?.[0];
  useStrip(cur ? [["SCAN", `#${cur.id}`], ["PAGE", pathOf(cur.url) || "/"], ...(vio ? [["RULE", vio.id] as [string, string]] : [])] : [], `${cur?.id}:${vio?.id}`);
  return (
    <div className="stack-s">
      <section className="ctl" aria-label="Scan a page">
        <span className="ctl-k">SCAN · axe-core + keyboard probe</span>
        <Field label="Path">{(id) => <input id={id} value={path} onChange={(e) => setPath(e.target.value)} />}</Field>
        <Btn kind="primary" busy={busy} disabled={!can("engineer") || !path.startsWith("/")} onClick={scan}>Run scan</Btn>
        <span className="muted grow">Automated checks find roughly a third to a half of accessibility issues; a clean scan is not proof of accessibility.</span>
        {err && <ErrorBox error={err} />}
      </section>
      {scans.loading && !scans.data ? <Loading /> : !cur ? <Empty title="No scans yet">Run a scan to list WCAG findings for a page.</Empty> : (
        <>
          <dl className="figs c4" aria-label="Violations by impact">
            {IMPACTS.map((k) => <div key={k} className={(cur.counts[k] ?? 0) > 0 && (k === "critical" || k === "serious") ? "bad" : ""}><dt>{k}</dt><dd>{cur.counts[k] ?? 0}</dd></div>)}
          </dl>
          <div className="ab">
            <aside className="reg-plain" aria-label="Scan register">
              <header className="reg-h"><span>Scan register</span><span className="mono">{scans.data?.length}</span></header>
              <Table follow compact stackable={false} rowKey={(x: any) => x.id} rows={scans.data ?? []} onRow={(x: any) => { setSel(x.id); setVsel(null); }} selected={(x: any) => x.id === cur.id}
                cols={[{ key: "u", head: "Page", sort: (x: any) => pathOf(x.url), cell: (x: any) => <>{pathOf(x.url) || "/"}<span className="sub-line mono">{fmtTime(x.created_at)} · {x.version_label || "—"}</span></> },
                  { key: "c", head: "C/S/M/m", cell: (x: any) => <span className="mono">{x.counts.critical ?? 0}/{x.counts.serious ?? 0}/{x.counts.moderate ?? 0}/{x.counts.minor ?? 0}</span> }]} />
            </aside>
            <section className="reg-plain" aria-label={`Violations on ${pathOf(cur.url)}`}>
              <header className="reg-h"><span>Violations on {pathOf(cur.url) || "/"}</span><span className="mono">{cur.violations.length}</span></header>
              <Table follow rowKey={(x: any) => x.id} rows={cur.violations} onRow={(x: any) => setVsel(x.id)} selected={(x: any) => x.id === vio?.id} empty={<Empty title="No automated violations detected">This does not prove the page is accessible.</Empty>}
                cols={[{ key: "i", head: "Impact", sort: (x: any) => IMPACTS.indexOf(x.impact ?? "minor"), cell: (x: any) => <Badge value={x.impact ?? "minor"} /> }, { key: "r", head: "Rule", sort: (x: any) => x.id, cell: (x: any) => <span className="mono">{x.id}</span> }, { key: "h", head: "Issue", cell: (x: any) => x.help },
                  { key: "n", head: "Elements", sort: (x: any) => x.node_count, cell: (x: any) => x.node_count, cls: "num" }, { key: "w", head: "WCAG", cell: (x: any) => x.wcag.join(", ") }]} />
              {vio && (
                <div className="pad stack-s" aria-label={`Rule ${vio.id}`}>
                  <h3 className="insp-h">{vio.id} · <a href={vio.help_url} target="_blank" rel="noreferrer noopener">rule reference</a></h3>
                  <p style={{ margin: 0 }}>{vio.description ?? vio.help}</p>
                  {vio.nodes.slice(0, 4).map((nd: any, i: number) => <pre key={i} className="code" style={{ margin: 0, maxHeight: 110, overflow: "auto" }}>{nd.html}</pre>)}
                </div>
              )}
            </section>
            <aside className="reg-plain ab-side" aria-label="Probe and capture">
              <header className="reg-h"><span>Keyboard navigation</span></header>
              <div className="pad">
                <KV items={[["Focusable", cur.keyboard.focusable_elements], ["Tab stops", <span key="t">{cur.keyboard.tab_stops} {cur.keyboard.reached_all ? <Badge value="passed" label="all reached" /> : <Badge value="warn" label="not all reached" />}</span>],
                  ["Trap", cur.keyboard.possible_keyboard_trap ? <Badge key="k" value="failed" label="possible" /> : "not detected"], ["No focus ring", cur.keyboard.without_visible_focus.length ? cur.keyboard.without_visible_focus.join("; ") : "none detected"]]} />
                <p className="muted" style={{ marginTop: 8, marginBottom: 0 }}>{cur.keyboard.note}</p>
              </div>
              <header className="reg-h"><span>Scanned page</span></header>
              <div className="pad">{cur.screenshot ? <AuthImage path={artifactUrl(cur.screenshot)} alt="Page that was scanned" /> : <Empty title="No screenshot" />}</div>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}

function Compare({ cmp }: { cmp: any }) {
  const [view, setView] = useState<"side" | "swipe" | "diff">("side");
  const [pos, setPos] = useState(50);
  const hasBase = !!cmp.baseline_path;
  return (
    <div className="stack-s">
      <Segmented label="Comparison view" value={view} onChange={setView} options={[["side", "Side by side"], ["swipe", "Swipe"], ["diff", "Difference"]]} />
      {view === "side" && (
        <div className="compare">
          <figure><figcaption>Baseline {hasBase ? "(approved)" : ""}</figcaption>{hasBase && <AuthImage path={artifactUrl(cmp.baseline_path)} alt="Baseline screenshot" />}</figure>
          <figure><figcaption>Current</figcaption><AuthImage path={artifactUrl(cmp.current_path)} alt="Current screenshot" /></figure>
          <figure><figcaption>Difference (red)</figcaption>{cmp.diff_path && <AuthImage path={artifactUrl(cmp.diff_path)} alt="Highlighted differences" />}</figure>
        </div>
      )}
      {view === "swipe" && hasBase && (
        <div>
          <div className="swipe"><AuthImage path={artifactUrl(cmp.current_path)} alt="Current screenshot (right of the slider)" />
            <div className="top" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}><AuthImage path={artifactUrl(cmp.baseline_path)} alt="Baseline screenshot (left of the slider)" /></div></div>
          <label htmlFor="swp" style={{ marginTop: 8 }}>Baseline ← {pos}% → current</label>
          <input id="swp" type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} />
        </div>
      )}
      {view === "diff" && (cmp.diff_path ? <AuthImage path={artifactUrl(cmp.diff_path)} alt="Highlighted differences" /> : <Empty title="No difference image" />)}
    </div>
  );
}

function Visual({ aid }: { aid: number }) {
  const { can } = useApp();
  const toast = useToast();
  const [path, setPath] = useState("/");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const v = useAsync(() => api(`/applications/${aid}/visual`), [aid]);
  const act = async (kind: "baselines" | "compare") => {
    setBusy(true); setErr(null);
    try { const r = await api(`/applications/${aid}/visual/${kind}`, { method: "POST", body: { path } }); if (kind === "compare") setSel(r.id); await v.reload(); toast.push(kind === "baselines" ? `Baseline approved for ${path}. Audited.` : `Compared ${path} with its baseline.`); }
    catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  const cmp = v.data?.comparisons.find((c: any) => c.id === sel) ?? v.data?.comparisons[0];
  useStrip(cmp ? [["COMPARE", `#${cmp.id}`], ["ROUTE", cmp.route], ["VERDICT", cmp.verdict.replace(/_/g, " ")]] : [], `${cmp?.id}`);
  return (
    <div className="stack-s">
      <section className="ctl" aria-label="Baseline and compare">
        <span className="ctl-k">CONTROL</span>
        <Field label="Path">{(id) => <input id={id} value={path} onChange={(e) => setPath(e.target.value)} />}</Field>
        <Btn busy={busy} disabled={!can("engineer")} onClick={() => act("baselines")}>Approve current as baseline</Btn>
        <Btn kind="primary" busy={busy} disabled={!can("engineer")} onClick={() => act("compare")}>Compare to baseline</Btn>
        <span className="muted grow">Baselines are human-approved and audited. Per-channel tolerance ignores anti-aliasing; layout shifts are measured separately from pixel change.</span>
        {err && <ErrorBox error={err} />}
      </section>
      {v.loading && !v.data ? <Loading /> : v.error ? <ErrorBox error={v.error} /> : !cmp ? <Empty title="No comparisons yet">Approve a baseline, change the app, then compare.</Empty> : (
        <div className="vb">
          <aside className="reg-plain" aria-label="Comparison history">
            <header className="reg-h"><span>Comparison register</span><span className="mono">{v.data.comparisons.length}</span></header>
            <Table follow compact stackable={false} rowKey={(c: any) => c.id} rows={v.data.comparisons} onRow={(c: any) => setSel(c.id)} selected={(c: any) => c.id === cmp.id}
              cols={[{ key: "i", head: "#", sort: (c: any) => c.id, cell: (c: any) => c.id, cls: "num" }, { key: "r", head: "Route", sort: (c: any) => c.route, cell: (c: any) => <>{c.route}<span className="sub-line mono">{fmtTime(c.created_at)} · {c.version_label || "—"}</span></> }, { key: "k", head: "Verdict", sort: (c: any) => c.verdict, cell: (c: any) => <Badge value={c.verdict} /> }]} />
          </aside>
          <section className="reg-plain vb-main" aria-label={`Comparison ${cmp.id}`}>
            <header className="reg-h"><span>Comparison #{cmp.id} · {cmp.route}</span><Badge value={cmp.verdict} /></header>
            <div className="pad"><Compare cmp={cmp} /></div>
          </section>
          <aside className="reg-plain vb-side" aria-label="Measurements">
            <header className="reg-h"><span>Measurements</span></header>
            <div className="pad stack-s">
              <div className="figs"><div><dt>Changed pixels</dt><dd>{(cmp.metrics.changed_pixel_ratio * 100).toFixed(2)}%</dd><span className="muted mono">tolerance {cmp.metrics.thresholds.pixel_tolerance}/255 per channel</span></div></div>
              <KV items={[["Shifted", cmp.metrics.shifted_elements.length ? cmp.metrics.shifted_elements.map((x: any) => `${x.element.split("\n")[0]} (Δx ${x.delta.x}, Δy ${x.delta.y})`).join("; ") : "none"], ["Colours", cmp.metrics.color_changes.join(", ") || "none"], ["Missing / new", [...cmp.metrics.missing_elements, ...cmp.metrics.new_elements].map((x: string) => x.split("\n")[0]).join(", ") || "none"]]} />
              <Notice kind="warn"><span><b>Uncertainty.</b> {cmp.metrics.uncertainty.join(" ")}</span></Notice>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}

function Body() {
  const { app } = useApp();
  const [params] = useSearchParams();
  const tab = params.get("tab") === "visual" ? "visual" : "a11y";
  if (!app) return <Empty title="No application registered">Register an application first.</Empty>;
  return (
    <>
      <div className="tabpanel" key={tab}>{tab === "a11y" ? <A11y aid={app.id} /> : <Visual aid={app.id} />}</div>
    </>
  );
}

export default function Quality() {
  const [params] = useSearchParams();
  const visual = params.get("tab") === "visual";
  return (<><PageHeader eyebrow="Quality assurance" title={visual ? "Visual regression" : "Accessibility"} sub="Automated WCAG checks, a keyboard-navigation probe, and tolerant visual comparison with explicit uncertainty." /><WithProject>{() => <Body />}</WithProject></>);
}
