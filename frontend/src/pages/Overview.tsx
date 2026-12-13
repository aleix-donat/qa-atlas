import { Link } from "react-router-dom";
import { api } from "../api";
import { ExecutionBars, RiskDistribution, ScoreDial } from "../charts";
import { WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { Badge, Confidence, Empty, ErrorBox, Loading, Meter, Metric, Notice, PageHeader, parseTs, Table } from "../ui";

const tone = (v: number | null) => (v == null ? undefined : v >= 85 ? "ok" : v >= 60 ? "warn" : "bad");

function Body({ pid }: { pid: number }) {
  const { data: ov, error, loading, reload } = useAsync(() => api(`/projects/${pid}/overview`), [pid]);
  if (loading && !ov) return <Loading what="quality overview" />;
  if (error) return <ErrorBox error={error} retry={reload} />;
  if (!ov) return null;
  const route = (ref: string) => (ref.startsWith("result:") ? `/investigation/${ref.split(":")[1]}` : ref.startsWith("test:") ? "/flaky" : ref.startsWith("assessment:") ? "/impact" : "/quality");
  const parts = ov.score_parts;
  const q = ov.quality_score as number | null;
  const failing = ov.critical_failures.length;
  return (
    <div className="stack-s">
      {ov.seed_data_present && <Notice kind="demo">Part of this history is <b>seeded demo data</b> (executions labelled “seed”, hatched in the ledger). Real executions are numbered.</Notice>}
      <div className="board">
        <section className="cell signal" aria-label="Project quality">
          <header className="cell-h"><span>01 · Signal</span></header>
          <h2 className="sr-only">Project quality</h2>
          <Metric label="Composite score" xl tone={tone(q)} value={q == null ? "—" : Math.round(q)} hint={failing ? `${failing} failing ${failing === 1 ? "test needs" : "tests need"} attention` : "No failing tests in the latest results"} />
          <ScoreDial value={q} label="quality" />
          <div className="stack-s" style={{ marginTop: 14 }}>
            {([["Latest pass rate", parts.pass_rate, `${ov.tests_with_results}/${ov.tests_total} tests have results`, "60%"], ["Average reliability", parts.reliability, "from execution history", "25%"], ["Accessibility", parts.accessibility, parts.accessibility == null ? "not scanned yet" : "latest scan", "15%"]] as const).map(([l, v, hint, w]) => (
              <div key={l}>
                <div className="row between"><span className="label" style={{ margin: 0 }}>{l} · weight {w}</span><b className="mono">{v == null ? "—" : Math.round(v)}</b></div>
                <Meter value={v ?? 0} tone={tone(v)} label={l} />
                <span className="sub-line">{hint}</span>
              </div>
            ))}
          </div>
          <p className="muted" style={{ fontSize: 11, margin: "14px 0 0" }}>Score = 60% latest pass rate + 25% reliability + 15% accessibility, over the parts that have data.</p>
        </section>

        <div className="board-mid">
          <section className="cell">
            <header className="cell-h"><span>02 · Ledger</span><Link to="/execution">All executions →</Link></header>
            <h2 className="cell-t">Execution history</h2>
            {ov.execution_history.length ? <ExecutionBars items={ov.execution_history} /> : <Empty title="No executions yet">Run a suite from Live Executions or a risk plan from Change Impact.</Empty>}
          </section>
          <div className="strip2">
            <section className="cell">
              <header className="cell-h"><span>03 · Risk of latest change</span></header>
              <RiskDistribution dist={ov.risk_distribution} />
            </section>
            <section className="cell">
              <header className="cell-h"><span>04 · Reliability matrix</span><Link to="/flaky">Open →</Link></header>
              {Object.keys(ov.reliability_counts).length === 0 ? <p className="muted">No reliability data yet.</p> : (
                <div className="relmat">{Object.entries(ov.reliability_counts).map(([k, v]) => <div key={k}><b className="mono">{v as number}</b><Badge value={k} /></div>)}</div>
              )}
            </section>
          </div>
          <section className="cell">
            <header className="cell-h"><span>05 · Change register</span><Link to="/impact">Analyse a change →</Link></header>
            <Table compact rowKey={(r: any) => r.id} rows={ov.recent_changes} empty={<Empty title="No analysed changes">Use Change Impact to analyse a diff.</Empty>}
              cols={[{ key: "t", head: "Change", cell: (r: any) => r.title }, { key: "f", head: "Files", cell: (r: any) => r.files, cls: "num" }, { key: "a", head: "When", cell: (r: any) => parseTs(r.at).toLocaleDateString() }]} />
          </section>
        </div>

        <div className="board-side">
          <section className="cell alert">
            <header className="cell-h"><span>06 · Issue register</span><Link to="/investigation">All failures →</Link></header>
            <h2 className="cell-t">Critical failures</h2>
            <Table compact rowKey={(r: any) => r.result_id} rows={ov.critical_failures} empty={<Empty title="No failing tests">Latest results of every test are passing.</Empty>}
              cols={[{ key: "t", head: "Test", cell: (r: any) => <Link to={`/investigation/${r.result_id}`}>{r.test}</Link> },
                { key: "c", head: "Likely cause", cell: (r: any) => (r.classification ? <Badge value={r.classification} /> : <span className="muted">not investigated</span>) },
                { key: "f", head: "Confidence", cell: (r: any) => (r.confidence != null ? <Confidence value={r.confidence} /> : "—") }]} />
          </section>
          <section className="cell">
            <header className="cell-h"><span>07 · Next</span></header>
            <h2 className="cell-t">Recommended actions</h2>
            {ov.recommended_actions.length === 0 ? <p className="muted">Nothing needs attention.</p> : (
              <ol className="acts">
                {ov.recommended_actions.map((a: any, i: number) => (
                  <li key={i}><span className="mono">{String(i + 1).padStart(2, "0")}</span><Link to={route(a.ref)}>{a.text}</Link></li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

export default function Overview() {
  return (
    <>
      <PageHeader eyebrow="Workspace" title="Quality overview" sub="Where quality stands, what is at risk, and what to do next. Every number is computed from stored executions." />
      <WithProject>{(p) => <Body pid={p.id} />}</WithProject>
    </>
  );
}
