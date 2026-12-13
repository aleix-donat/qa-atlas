import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { HistoryStrip } from "../charts";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { useStrip } from "../shell";
import { Badge, Btn, Empty, ErrorBox, fmtMs, KV, Loading, PageHeader, Pager, Search, Segmented, Table, Tag, useToast } from "../ui";

function Detail({ id }: { id: number }) {
  const { data, error, loading } = useAsync(() => api(`/tests/${id}`), [id]);
  if (loading) return <Loading what="test" />;
  if (error) return <ErrorBox error={error} />;
  if (!data) return null;
  return (
    <div className="insp">
      <section>
        <h3 className="insp-h">Reliability verdict</h3>
        {data.flaky ? <KV items={[["Verdict", <span key="v"><Badge value={data.flaky.classification} /> ({data.flaky.confidence} confidence)</span>], ["Reliability", data.flaky.reliability], ["Runs", data.flaky.runs], ["Explanation", data.flaky.details.explanation]]} /> : <p className="muted">No metric yet.</p>}
      </section>
      <section>
        <h3 className="insp-h">Execution history</h3>
        <Table compact rowKey={(h: any) => h.result_id} rows={data.history} empty={<Empty title="Never executed" />}
          cols={[{ key: "s", head: "Result", cell: (h: any) => (h.status === "passed" ? <Badge value="passed" /> : <Link to={`/investigation/${h.result_id}`}><Badge value={h.status} /></Link>) },
            { key: "v", head: "Version", cell: (h: any) => h.version ?? "—" }, { key: "d", head: "Duration", cell: (h: any) => fmtMs(h.duration_ms), cls: "num" }, { key: "a", head: "Tries", cell: (h: any) => h.attempts, cls: "num" }]} />
      </section>
      <section>
        <h3 className="insp-h">Declarative steps</h3>
        <pre className="code" aria-label="test steps">{JSON.stringify(data.spec.steps, null, 2)}</pre>
        <p className="muted" style={{ marginTop: 8 }}>Tests are data validated against a fixed schema; no stored code is ever executed.</p>
      </section>
    </div>
  );
}

function Body({ pid }: { pid: number }) {
  const { can } = useApp();
  const toast = useToast();
  const [type, setType] = useState<"" | "browser" | "api">("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [sel, setSel] = useState<any | null>(null);
  const { data, error, loading, reload } = useAsync(() => api(`/projects/${pid}/tests?page=${page}&page_size=15${type ? `&type=${type}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`), [pid, type, q, page]);
  const suites = useAsync(() => api<any[]>(`/projects/${pid}/suites`), [pid]);
  const toggle = async (t: any) => {
    try { await api(`/tests/${t.id}/enabled?enabled=${!t.enabled}`, { method: "PATCH" }); await reload(); toast.push(`${t.name} ${t.enabled ? "disabled" : "enabled"}.`); } catch (e) { toast.push((e as Error).message, "error"); }
  };
  useStrip(sel ? [["TEST", `#${sel.id}`], ["TYPE", sel.type]] : [], String(sel?.id ?? ""));
  return (
    <div className="register">
      <div className="reg-main">
        <div className="toolbar">
          <Search value={q} onChange={(v) => { setQ(v); setPage(1); }} label="Search tests" />
          <Segmented label="Test type" value={type} onChange={(v) => { setType(v); setPage(1); }} options={[["", "All"], ["browser", "Browser"], ["api", "API"]]} />
          <span className="grow" />
          <span className="suite-line">{suites.data?.length ? suites.data.map((s) => <span key={s.id} className="chip">{s.name} <b>{s.test_ids.length}</b></span>) : <span className="muted">No suites</span>}</span>
        </div>
        {loading && !data ? <Loading what="tests" /> : error ? <ErrorBox error={error} retry={reload} /> : (
          <>
            <Table follow rowKey={(t: any) => t.id} rows={data.items} onRow={(t: any) => setSel(t)} selected={(t: any) => sel?.id === t.id} empty={<Empty title="No tests match">Adjust the search or type filter.</Empty>}
              cols={[{ key: "n", head: "Test", sort: (t: any) => t.name, cell: (t: any) => <>{t.name} {!t.enabled && <Tag>disabled</Tag>}</> }, { key: "t", head: "Type", sort: (t: any) => t.type, cell: (t: any) => <Badge value={t.type} /> },
                { key: "c", head: "Covers", cell: (t: any) => <span className="mono">{t.components.join(", ") || "—"}</span> },
                { key: "h", head: "Recent", cell: (t: any) => <HistoryStrip statuses={t.recent} /> },
                { key: "r", head: "Reliability", sort: (t: any) => t.reliability, cell: (t: any) => (t.reliability == null ? "—" : <span className="row tight"><span className="mono">{t.reliability}</span> <Badge value={t.reliability_class} /></span>) },
                { key: "d", head: "Last", sort: (t: any) => t.last_duration_ms, cell: (t: any) => fmtMs(t.last_duration_ms), cls: "num" },
                ...(can("engineer") ? [{ key: "e", head: "", cell: (t: any) => <Btn size="sm" onClick={(e) => { e.stopPropagation(); void toggle(t); }}>{t.enabled ? "Disable" : "Enable"}</Btn> }] : [])]} />
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
            <p className="muted kbd-hint"><kbd>↑</kbd><kbd>↓</kbd> move selection · click a column header to sort this page</p>
          </>
        )}
      </div>
      <aside className="reg-inspector" aria-label="Test inspector">
        <header className="reg-h"><span>Inspector</span>{sel && <button type="button" className="cmd-btn" onClick={() => setSel(null)}>Close</button>}</header>
        {sel ? <div className="pad"><h2 className="insp-title">{sel.name}</h2><div className="row tight"><Badge value={sel.type} />{!sel.enabled && <Tag>disabled</Tag>}</div><Detail id={sel.id} /></div>
          : <p className="muted pad">Select a test to inspect its verdict, history and declarative steps. Nothing opens over the register.</p>}
      </aside>
    </div>
  );
}

export default function Tests() {
  return (<><PageHeader eyebrow="Testing" title="Test suites" sub="Suites, tests, coverage associations, reliability and execution history. Select a row to inspect steps and history." /><WithProject>{(p) => <Body pid={p.id} />}</WithProject></>);
}
