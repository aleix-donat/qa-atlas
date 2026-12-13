import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { useStrip } from "../shell";
import { Badge, Btn, Empty, ErrorBox, Field, KV, Loading, Notice, PageHeader, Table, Tag, useConfirm, useToast } from "../ui";

function Check({ ok, label, children }: { ok: boolean; label: string; children?: React.ReactNode }) {
  return <li style={{ display: "grid", gridTemplateColumns: "130px 1fr", gap: 8, padding: "4px 0", borderBottom: "1px solid var(--line-2)" }}><span><Badge value={ok ? "passed" : "failed"} label={label} /></span><span className="muted" style={{ fontSize: 12 }}>{children}</span></li>;
}

function Proposal({ p, onDone }: { p: any; onDone: () => void }) {
  const { can, app } = useApp();
  const nav = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const [comps, setComps] = useState("");
  const [run, setRun] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  const v = p.validation;
  const decide = async (decision: "approve" | "reject") => {
    if (decision === "reject" && !(await confirm.ask({ title: "Reject this proposal?", body: <p>“{p.title}” will be marked rejected and cannot be approved later. The decision is audited.</p>, confirm: "Reject proposal", danger: true }))) return;
    setBusy(true); setErr(null);
    try {
      const r = await api(`/proposals/${p.id}/review`, { method: "POST", body: { decision, components: comps.split(",").map((s) => s.trim()).filter(Boolean), run_after_approval: run } });
      onDone();
      toast.push(decision === "approve" ? "Approved and added to Test Suites. Nothing has run yet." : "Proposal rejected.");
      if (r.execution_id) nav(`/execution/${r.execution_id}`);
    } catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  return (
    <section className="gw-bench" aria-label={`Proposal ${p.id}`}>
      <header className="reg-h"><span>Proposal #{p.id}</span><span className="row tight"><Badge value={p.type} /><Badge value={p.status} />{p.origin === "ai" ? <Tag kind="ai">AI-proposed</Tag> : <Tag>template-based</Tag>}</span></header>
      <div className="gw-grid">
        <div className="gw-main">
          <h2 className="insp-title" style={{ padding: "var(--s-3) var(--s-4) 0" }}>{p.title}</h2>
          <div className="gw-block">
            <h3 className="insp-h">Specification (declarative, schema-validated)</h3>
            <KV items={[["Preconditions", p.preconditions.join("; ") || "none"], ["Expected", p.expected.join("; ")], ["Test data", <span key="d" className="mono">{JSON.stringify(p.test_data)}</span>]]} />
            <pre className="code" aria-label="test specification" style={{ marginTop: 8 }}>{JSON.stringify(p.spec, null, 2)}</pre>
          </div>
          <div className="gw-block">
            <h3 className="insp-h">Generated code · display only, never executed</h3>
            <pre className="code" aria-label="generated code draft">{p.code_draft || "(no code: spec invalid)"}</pre>
          </div>
        </div>
        <aside className="gw-side">
          <div className="gw-block">
            <h3 className="insp-h">Automatic validation</h3>
            <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
              <Check ok={!!v.spec_valid} label={v.spec_valid ? "schema valid" : "schema invalid"}>{v.schema_errors?.map((e: string) => <div key={e} className="mono" style={{ color: "var(--bad)" }}>{e}</div>)}</Check>
              {v.code && <Check ok={v.code.syntax_ok && v.code.ok} label={v.code.ok ? "code safe" : "code unsafe"}>{v.code.syntax_ok ? "draft parses" : "syntax error"}{v.code.issues.map((i: any, k: number) => <div key={k}>{i.severity}: {i.message}</div>)}</Check>}
              {v.ai_draft && <Check ok={v.ai_draft.ok} label={v.ai_draft.ok ? "AI code ok" : "AI code rejected"}>static check only; never executed{v.ai_draft.issues.map((i: any, k: number) => <div key={k}>{i.message}</div>)}</Check>}
              {v.destructive?.length > 0 && <li style={{ padding: "4px 0" }}><Badge value="warn" label="state-changing" /> <span className="muted" style={{ fontSize: 12 }}>{v.destructive.join("; ")}</span></li>}
              {v.blocked_reason && <li style={{ padding: "4px 0", color: "var(--bad)" }}>Blocked: {v.blocked_reason}</li>}
            </ul>
          </div>
          {p.status === "draft" && can("engineer") && (
            <section className="decision" aria-label="Human review" style={{ margin: 0 }}>
              <div className="stack-s">
                <p style={{ margin: 0 }}><b>Nothing runs until you approve.</b> <span className="muted">Approval creates a declarative test; execution stays a separate action.</span></p>
                <Field label="Components covered (comma separated)">{(id) => <input id={id} style={{ width: "100%" }} value={comps} onChange={(e) => setComps(e.target.value)} placeholder="catalog, cart" />}</Field>
                {app?.is_synthetic && <label className="check"><input type="checkbox" checked={run} onChange={(e) => setRun(e.target.checked)} />Run once after approval</label>}
                <div className="row"><Btn kind="primary" busy={busy} disabled={!v.spec_valid || !!v.blocked_reason} onClick={() => decide("approve")}>Approve and add to tests</Btn><Btn kind="danger" busy={busy} onClick={() => decide("reject")}>Reject</Btn></div>
              </div>
            </section>
          )}
          {p.status === "approved" && <Notice kind="ok"><span>Approved → test #{p.created_test_id}. Nothing runs until an engineer starts an execution. <Link to="/tests">See it in Test Suites →</Link></span></Notice>}
          {err && <ErrorBox error={err} />}
        </aside>
      </div>
      {confirm.node}
    </section>
  );
}

function Body({ pid }: { pid: number }) {
  const { app, can } = useApp();
  const toast = useToast();
  const [req, setReq] = useState("");
  const [useAi, setUseAi] = useState(true);
  const [busy, setBusy] = useState(false);
  const [meta, setMeta] = useState<any>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [pick, setPick] = useState<number | null>(null);
  const list = useAsync(() => api(`/projects/${pid}/proposals?page_size=30`), [pid]);
  const gen = async () => {
    setBusy(true); setErr(null);
    try { const r = await api(`/projects/${pid}/proposals`, { method: "POST", body: { application_id: app!.id, requirement: req, use_ai: useAi } }); setMeta(r.meta); await list.reload(); toast.push("Proposals generated and validated. Review them below."); }
    catch (e) { setErr(e as Error); } finally { setBusy(false); }
  };
  const items: any[] = list.data?.items ?? [];
  const cur = items.find((x) => x.id === pick) ?? items[0];
  useStrip(cur ? [["PROPOSAL", `#${cur.id}`], ["STATUS", cur.status]] : [], `${cur?.id}:${cur?.status}`);
  return (
    <div className="stack-s">
      <section className="ctl gw-req" aria-label="Requirement">
        <span className="ctl-k">01 · REQUIREMENT</span>
        <Field label="Natural language (treated as untrusted input)" className="grow">{(id) => <textarea id={id} rows={2} value={req} onChange={(e) => setReq(e.target.value)} placeholder="Shoppers can search for a product and see matching results." style={{ fontFamily: "var(--font-ui)", fontSize: 14 }} />}</Field>
        <label className="check"><input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />Use AI when available</label>
        <Btn kind="primary" busy={busy} disabled={!can("engineer") || !app || req.length < 10} onClick={gen}>Generate proposals</Btn>
      </section>
      {meta && (meta.degraded ? <Notice kind="warn"><span><b>Degraded mode:</b> {meta.reason}. Showing template-based proposals.</span></Notice> : <Notice><span>Proposals produced by <b>{meta.provider}</b>; schema-validated before display.</span></Notice>)}
      {meta?.notes?.map((n: string) => <Notice key={n} kind="warn">{n}</Notice>)}
      {err && <ErrorBox error={err} />}
      <Notice><span><b>Approval boundary.</b> Proposals are inert. Approval creates a declarative test; execution is always a separate, explicit action (or the one-click run, which is limited to synthetic targets).</span></Notice>
      {list.loading && !list.data ? <Loading what="proposals" /> : list.error ? <ErrorBox error={list.error} /> : items.length === 0 ? <Empty title="No proposals yet">Describe a requirement above.</Empty> : (
        <div className="gw">
          <aside className="reg-plain" aria-label="Review queue">
            <header className="reg-h"><span>02 · Review queue</span><span className="mono">{items.length}</span></header>
            <Table follow compact stackable={false} rowKey={(x: any) => x.id} rows={items} onRow={(x: any) => setPick(x.id)} selected={(x: any) => x.id === cur?.id}
              cols={[{ key: "i", head: "#", sort: (x: any) => x.id, cell: (x: any) => x.id, cls: "num" }, { key: "t", head: "Proposal", cell: (x: any) => <>{x.title}<span className="sub-line">{x.type} · {x.origin === "ai" ? "AI" : "template"}</span></> },
                { key: "s", head: "State", sort: (x: any) => x.status, cell: (x: any) => <span className="col-s"><Badge value={x.status} /><Badge value={x.validation?.spec_valid && !x.validation?.blocked_reason ? "passed" : "failed"} label={x.validation?.spec_valid && !x.validation?.blocked_reason ? "valid" : "blocked"} /></span> }]} />
          </aside>
          {cur && <Proposal key={cur.id} p={cur} onDone={list.reload} />}
        </div>
      )}
    </div>
  );
}

export default function Generation() {
  return (<><PageHeader eyebrow="Testing" title="Test generation" sub="Requirements become structured, validated test proposals. Nothing runs without human approval." /><WithProject>{(p) => <Body pid={p.id} />}</WithProject></>);
}
