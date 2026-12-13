import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { HistoryStrip, ReliabilityMap } from "../charts";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { useStrip } from "../shell";
import { Badge, Empty, ErrorBox, KV, Loading, Notice, PageHeader, Table, Tag, useToast } from "../ui";

function Detail({ sel }: { sel: any }) {
  const d = sel.details;
  return (
    <section className="reg-plain" aria-label="Selected test">
      <header className="reg-h"><span>Inspector</span><Link to="/tests" className="reg-link">Test suites →</Link></header>
      <div className="pad stack-s">
        <h2 className="insp-title">{sel.test_name}</h2>
        <div className="row tight"><Badge value={sel.classification} /><Tag>{sel.confidence} confidence</Tag><HistoryStrip statuses={d.history ?? []} /></div>
        <KV items={[
          ["Explanation", d.explanation], ["Suggested", d.recommendation],
          ["Alternations", `${d.flips} (retry recoveries ${d.recoveries})`],
          ["Same-version mix", d.mixed_result_versions?.length ? `Both passes and failures on ${d.mixed_result_versions.join(", ")}: points away from a code regression.` : "none observed"],
          ...(d.first_failing_version ? [["First failing", `${d.first_failing_version} (last passing: ${d.last_passing_version ?? "unknown"})`] as [string, string]] : []),
          ...(d.slow?.is_slow ? [["Duration", `median ${d.slow.median_ms}ms · p95 ${d.slow.p95_ms}ms · threshold ${d.slow.threshold_ms}ms`] as [string, string]] : []),
          ...(d.timing?.timing_sensitive ? [["Timing", `${d.timing.timing_failures} of ${d.timing.total_failures} failures were timeouts/element waits while other runs passed.`] as [string, string]] : []),
        ]} />
        <p className="muted" style={{ fontSize: 12, margin: 0 }}><b>Limits of this verdict.</b> {d.limitations}</p>
      </div>
    </section>
  );
}

function Body({ pid }: { pid: number }) {
  const { can } = useApp();
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(() => api(`/projects/${pid}/flaky`), [pid]);
  const [open, setOpen] = useState<number | null>(null);
  const sel0 = (data?.items as any[] | undefined)?.find((i) => i.test_id === open);
  useStrip(sel0 ? [["TEST", `#${sel0.test_id}`], ["VERDICT", sel0.classification.replace(/_/g, " ")]] : [], String(open));
  if (loading && !data) return <Loading what="reliability metrics" />;
  if (error) return <ErrorBox error={error} retry={reload} />;
  const items = data.items as any[];
  const sel = items.find((i) => i.test_id === open);
  const counts = data.counts as Record<string, number>;
  return (
    <div className="stack-s">
      <Notice>A test is called <b>flaky</b> only with at least {data.min_runs} terminal runs and repeated pass/fail alternation (or retry recoveries). One failure never qualifies. Persistent failures are reported as likely regressions instead.</Notice>
      <dl className="figs c4" aria-label="Verdict counts">
        {(["stable", "flaky", "consistently_failing", "isolated_failure"] as const).map((k) => (
          <div key={k}><dt>{k.replace(/_/g, " ")}</dt><dd className="mono" style={{ color: counts[k] ? (k === "stable" ? "var(--ok)" : k === "flaky" || k === "isolated_failure" ? "var(--warn)" : "var(--bad)") : undefined }}>{counts[k] ?? 0}</dd><dd><Badge value={k} /></dd></div>
        ))}
      </dl>
      <div className="lab">
        <section className="reg-plain" aria-label="Reliability register">
          <header className="reg-h"><span>Reliability register · lowest first</span>
            {can("engineer") && <button type="button" className="cmd-btn" onClick={async () => { await api(`/projects/${pid}/flaky/recompute`, { method: "POST" }); await reload(); toast.push("Reliability metrics recomputed from stored runs."); }}>Recompute</button>}</header>
          <Table follow rowKey={(i: any) => i.test_id} rows={items} onRow={(i: any) => setOpen(i.test_id)} selected={(i: any) => i.test_id === open} empty={<Empty title="No metrics yet" />}
            cols={[{ key: "n", head: "Test", sort: (i: any) => i.test_name, cell: (i: any) => i.test_name }, { key: "v", head: "Verdict", sort: (i: any) => i.classification, cell: (i: any) => <Badge value={i.classification} /> },
              { key: "r", head: "Reliab.", sort: (i: any) => i.reliability, cell: (i: any) => i.reliability, cls: "num" }, { key: "f", head: "Fail", sort: (i: any) => i.fail_rate, cell: (i: any) => `${Math.round(i.fail_rate * 100)}%`, cls: "num" },
              { key: "w", head: "Flip", sort: (i: any) => i.flip_rate, cell: (i: any) => i.flip_rate.toFixed(2), cls: "num" }, { key: "u", head: "Runs", sort: (i: any) => i.runs, cell: (i: any) => i.runs, cls: "num" },
              { key: "c", head: "Conf.", cell: (i: any) => i.confidence }, { key: "h", head: "History (old → new)", cell: (i: any) => <HistoryStrip statuses={i.details.history ?? []} /> },
              { key: "s", head: "Flags", cell: (i: any) => <span className="row tight">{i.details.slow?.is_slow && <Badge value="warn" label="slow" />}{i.details.timing?.timing_sensitive && <Badge value="warn" label="timing-sensitive" />}</span> }]} />
        </section>
        <div className="lab-side">
          <section className="reg-plain" aria-label="Reliability map">
            <header className="reg-h"><span>Map · fail rate × alternation</span></header>
            <div className="pad">{items.length ? <ReliabilityMap items={items} selected={open} onPick={setOpen} /> : <Empty title="No metrics yet">Metrics appear once tests have executed.</Empty>}</div>
          </section>
          {sel ? <Detail sel={sel} /> : <section className="reg-plain"><header className="reg-h"><span>Inspector</span></header><p className="muted pad">Select a test on the map or in the register (click or ↑↓) to see why it was classified this way, what the evidence is, and what it cannot tell you.</p></section>}
        </div>
      </div>
    </div>
  );
}

export default function Flaky() {
  return (<><PageHeader eyebrow="Investigation" title="Flaky tests" sub="Reliability scores computed from stored execution history, with explicit confidence and the limits of each verdict." /><WithProject>{(p) => <Body pid={p.id} />}</WithProject></>);
}
