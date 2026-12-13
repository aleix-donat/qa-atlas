import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useApp } from "../ctx";
import { useAsync } from "../hooks";
import { Badge, Btn, Empty, ErrorBox, Field, fmtTime, KV, Loading, Metric, Notice, PageHeader, Pager, Panel, Search, Table, Tabs, Tag, useConfirm, useToast } from "../ui";

function Configuration() {
  const { can } = useApp();
  const toast = useToast();
  const confirm = useConfirm();
  const s = useAsync(() => api("/settings"), []);
  const u = useAsync(() => api("/ai/usage"), []);
  if (s.loading && !s.data) return <Loading what="settings" />;
  if (s.error) return <ErrorBox error={s.error} retry={s.reload} />;
  const d = s.data;
  const cleanup = async () => {
    if (!(await confirm.ask({ title: "Delete expired evidence now?", body: <p>Evidence older than {d.retention.artifact_days} days (screenshots, traces, logs) is permanently removed. This cannot be undone.</p>, confirm: "Delete expired evidence", danger: true }))) return;
    const r = await api("/maintenance/retention", { method: "POST" });
    toast.push(`Removed ${r.evidence_rows} evidence rows and ${r.files} files.`);
  };
  return (
    <div className="stack">
      {confirm.node}
      <Panel label="System limits" title="Execution limits" aside={<Tag>change via approved request</Tag>}>
        <div className="cols c4">
          {Object.entries(d.limits).map(([k, v]) => <Metric key={k} rule label={k.replace(/_/g, " ")} value={<span className="mono" style={{ fontSize: 24 }}>{String(v)}</span>} />)}
          <Metric rule label="concurrent executions" value={<span className="mono" style={{ fontSize: 24 }}>{d.concurrency.executions}</span>} />
          <Metric rule label="concurrent browsers" value={<span className="mono" style={{ fontSize: 24 }}>{d.concurrency.browsers}</span>} />
        </div>
        <p className="muted" style={{ marginTop: 10 }}>Limits change only through an approved change request (second admin, four-eyes).</p>
      </Panel>
      <div className="cols c2">
        <Panel label="Intelligence" title="AI provider" tone="boxed">
          <KV items={[["Mode", <Badge key="m" value={d.ai.available ? (d.ai.provider.startsWith("mock") ? "warn" : "ok") : "idle"} label={d.ai.mode} />], ["Model", <span key="o" className="mono">{d.ai.configured_model}</span>], ["Timeout / retries", <span key="t" className="mono">{d.ai.timeout_s}s / {d.ai.max_retries}</span>], ["API key", d.ai.api_key_configured ? "configured (never displayed)" : "not configured"]]} />
          {u.data && <><h3 style={{ margin: "16px 0 6px" }}>Usage and estimated cost</h3><Table compact rowKey={(r: any) => r.purpose + r.provider} rows={u.data.by_purpose} empty={<p className="muted">No AI calls recorded.</p>}
            cols={[{ key: "p", head: "Purpose", cell: (r: any) => r.purpose }, { key: "v", head: "Provider", cell: (r: any) => r.provider }, { key: "c", head: "Calls", cell: (r: any) => r.calls, cls: "num" }, { key: "t", head: "Tokens in/out", cell: (r: any) => `${r.input_tokens}/${r.output_tokens}`, cls: "num" }, { key: "$", head: "Est. USD", cell: (r: any) => r.cost_usd, cls: "num" }]} /><p className="muted" style={{ marginTop: 6 }}>{u.data.note}</p></>}
        </Panel>
        <Panel label="Security" title="Posture" tone="boxed">
          <KV items={Object.entries(d.security).map(([k, v]) => [k.replace(/_/g, " "), <span key={k}>{String(v)}</span>] as [string, React.ReactNode])} />
        </Panel>
      </div>
      <Panel label="Security-sensitive" title="Target allowlist" className="accent" aside={<span className="muted">browsers and API runners may contact only these</span>}>
        <Table rowKey={(t: any) => t.id} rows={d.targets} cols={[{ key: "h", head: "Host", cell: (t: any) => <span className="mono">{t.host}</span> }, { key: "p", head: "Port", cell: (t: any) => t.port ?? "any" }, { key: "x", head: "Private addresses", cell: (t: any) => (t.allow_private ? <Badge value="warn" label="allowed (local demo)" /> : <Badge value="passed" label="blocked" />) }, { key: "b", head: "Added by", cell: (t: any) => <span className="mono">{t.created_by}</span> }]} />
        <p className="muted" style={{ marginTop: 8 }}>Cloud metadata endpoints are blocked even if listed. New hosts require a second admin's approval.</p>
      </Panel>
      <Panel label="Retention" title="Evidence retention" tone="soft">
        <div className="row between"><p style={{ margin: 0 }}>Evidence (screenshots, traces, logs) expires after <b>{d.retention.artifact_days} days</b>.</p>{can("admin") && <Btn kind="danger" onClick={cleanup}>Run cleanup now</Btn>}</div>
      </Panel>
    </div>
  );
}

function ChangeRequests() {
  const { can } = useApp();
  const toast = useToast();
  const confirm = useConfirm();
  const list = useAsync(() => api<any[]>("/change-requests"), []);
  const [kind, setKind] = useState("limits");
  const [text, setText] = useState('{"test_timeout_seconds": 30}');
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  let parsedOk = true;
  try { JSON.parse(text); } catch { parsedOk = false; }
  const decide = async (c: any, approve: boolean) => {
    if (!(await confirm.ask({ title: `${approve ? "Approve" : "Reject"} request #${c.id}?`, danger: !approve || c.kind === "allowlist",
      body: <div className="stack-s"><p style={{ margin: 0 }}>{approve ? "This applies the change immediately and is audited." : "The request is closed without applying it."}</p><pre className="code">{JSON.stringify(c.payload, null, 2)}</pre><p className="muted" style={{ margin: 0 }}>Reason given: {c.reason}</p></div>, confirm: approve ? "Approve and apply" : "Reject" }))) return;
    try { await api(`/change-requests/${c.id}/decision`, { method: "POST", body: { approve } }); setErr(""); await list.reload(); toast.push(`Request #${c.id} ${approve ? "approved and applied" : "rejected"}.`); } catch (e) { setErr((e as Error).message); toast.push((e as Error).message, "error"); }
  };
  return (
    <div className="stack">
      {confirm.node}
      <Notice kind="warn"><span><b>Four-eyes control.</b> Changes to the target allowlist or execution limits are proposals until a <b>different admin</b> approves them. Both steps are audited.</span></Notice>
      {can("engineer") && (
        <Panel label="Propose" title="Propose a change" tone="boxed">
          <div className="stack-s">
            <div className="row" style={{ alignItems: "flex-end" }}>
              <Field label="Kind">{(id) => <select id={id} value={kind} onChange={(e) => { setKind(e.target.value); setText(e.target.value === "limits" ? '{"test_timeout_seconds": 30}' : '{"host": "staging.example.com", "port": 443}'); }}><option value="limits">execution limits</option><option value="allowlist">allowlist target</option></select>}</Field>
              <Field label="Payload (JSON)" className="grow">{(id) => <input id={id} style={{ width: "100%" }} className="mono" value={text} onChange={(e) => setText(e.target.value)} aria-invalid={!parsedOk} />}</Field>
            </div>
            {!parsedOk && <p role="alert" style={{ color: "var(--bad)", margin: 0 }}>Payload is not valid JSON.</p>}
            <Field label="Reason (recorded in the audit trail)">{(id) => <input id={id} style={{ width: "100%" }} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
            <div><Btn kind="primary" disabled={reason.length < 5 || !parsedOk} onClick={async () => { try { await api("/change-requests", { method: "POST", body: { kind, payload: JSON.parse(text), reason } }); setErr(""); setReason(""); await list.reload(); toast.push("Submitted. A different admin must approve it."); } catch (e) { setErr((e as Error).message); } }}>Submit for approval</Btn></div>
          </div>
        </Panel>
      )}
      {err && <div className="state error" role="alert">{err}</div>}
      <Panel label="Queue" title="Requests">
        {list.loading && !list.data ? <Loading /> : <Table rowKey={(c: any) => c.id} rows={list.data ?? []} empty={<Empty title="No change requests">Proposed limit and allowlist changes appear here.</Empty>}
          cols={[{ key: "i", head: "#", cell: (c: any) => c.id, cls: "num" }, { key: "k", head: "Kind", cell: (c: any) => <Tag>{c.kind}</Tag> }, { key: "p", head: "Payload", cell: (c: any) => <span className="mono" style={{ overflowWrap: "anywhere" }}>{JSON.stringify(c.payload)}</span> }, { key: "r", head: "Reason", cell: (c: any) => c.reason },
            { key: "s", head: "Status", cell: (c: any) => <Badge value={c.status} /> }, { key: "b", head: "By → decided by", cell: (c: any) => <span className="mono">{c.requested_by} → {c.decided_by ?? "—"}</span> },
            { key: "a", head: "", cell: (c: any) => c.status === "pending" && can("admin") && <span className="row tight"><Btn kind="primary" size="sm" onClick={() => decide(c, true)}>Approve</Btn><Btn kind="danger" size="sm" onClick={() => decide(c, false)}>Reject</Btn></span> }]} />}
      </Panel>
    </div>
  );
}

function Audit() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const a = useAsync(() => api(`/audit?page=${page}&page_size=25${action ? `&action=${encodeURIComponent(action)}` : ""}`), [page, action]);
  if (a.error) return <ErrorBox error={a.error} retry={a.reload} />;
  return (
    <Panel label="Admin only" title="Audit trail" aside={<Search value={action} onChange={(v) => { setAction(v); setPage(1); }} label="Action prefix (e.g. execution.)" />}>
      {!a.data ? <Loading /> : <>
        <Table compact rowKey={(e: any) => e.id} rows={a.data.items} empty={<Empty title="No events">Nothing matches this filter.</Empty>}
          cols={[{ key: "t", head: "Time", cell: (e: any) => <span className="mono">{fmtTime(e.ts)}</span> }, { key: "a", head: "Actor", cell: (e: any) => <span className="mono">{e.actor}</span> }, { key: "x", head: "Action", cell: (e: any) => <b>{e.action}</b> }, { key: "s", head: "Subject", cell: (e: any) => <span className="mono">{e.subject}</span> },
            { key: "d", head: "Detail", cell: (e: any) => <span className="mono muted" style={{ overflowWrap: "anywhere" }}>{JSON.stringify(e.detail)}</span> }, { key: "c", head: "Correlation", cell: (e: any) => <span className="mono">{e.correlation_id}</span> }]} />
        <Pager page={page} pageSize={25} total={a.data.total} onPage={setPage} />
      </>}
    </Panel>
  );
}

function DemoLab() {
  const { can, refresh } = useApp();
  const toast = useToast();
  const confirm = useConfirm();
  const defects = useAsync(() => api("/demo/defects").catch(() => ({ reachable: false, defects: {}, error: "demo project not seeded" })), []);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<any>, ok: string) => { setBusy(true); try { await fn(); await refresh(); await defects.reload(); toast.push(ok); } catch (e) { toast.push((e as Error).message, "error"); } finally { setBusy(false); } };
  const reset = async () => {
    if (!(await confirm.ask({ title: "Reset the demo?", body: <p>Deletes the demo project’s Atlas data (executions, investigations, proposals) and switches every ShopLite defect off. Seed history is regenerated when you load the demo again.</p>, confirm: "Reset demo", danger: true }))) return;
    await run(() => api("/demo/reset", { method: "POST" }), "Demo data and application reset.");
  };
  return (
    <div className="stack">
      {confirm.node}
      <Notice kind="demo"><span><b>Demo lab.</b> Everything here targets the synthetic ShopLite app (fake data, fake payments, no external services). Seeded history is labelled “seed”.</span></Notice>
      {can("admin") && <Panel label="Data" title="Demo data" tone="boxed"><div className="row"><Btn kind="primary" busy={busy} onClick={() => run(() => api("/demo/seed", { method: "POST" }), "Demo project ready.")}>Load demo project</Btn><Btn kind="danger" busy={busy} onClick={reset}>Reset demo (Atlas data + app)</Btn></div></Panel>}
      <Panel label="Defects" title="ShopLite defect switches" aside={defects.data && !defects.data.reachable ? <Badge value="failed" label="demo app unreachable" /> : <Badge value="passed" label="reachable" />}>
        {!defects.data?.reachable ? <Empty title="Demo app not reachable">{defects.data?.error} Start it with <span className="mono">uvicorn main:app --port 8100</span> in demo_app/.</Empty> : (
          <Table rowKey={(r: any) => r[0]} rows={Object.entries(defects.data.defects) as [string, any][]}
            cols={[{ key: "n", head: "Defect", cell: (r: any) => <span className="mono">{r[0]}</span> }, { key: "d", head: "Effect", cell: (r: any) => r[1].desc }, { key: "s", head: "State", cell: (r: any) => <Badge value={r[1].on ? "failed" : "passed"} label={r[1].on ? "ON" : "off"} /> },
              { key: "t", head: "", cell: (r: any) => can("engineer") && <Btn size="sm" onClick={() => run(() => api(`/demo/defects/${r[0]}`, { method: "POST", body: { on: !r[1].on } }), `${r[0]} ${r[1].on ? "disabled" : "enabled"}.`)}>{r[1].on ? "Turn off" : "Turn on"}</Btn> }]} />
        )}
      </Panel>
    </div>
  );
}

export default function Settings() {
  const { can } = useApp();
  const [params, setParams] = useSearchParams();
  const wanted = params.get("tab") ?? "overview";
  const tabs: [string, string][] = [["overview", "Configuration"], ["requests", "Change requests"], ...(can("admin") ? [["audit", "Audit trail"] as [string, string]] : []), ["demo", "Demo lab"]];
  const tab = tabs.some(([k]) => k === wanted) ? wanted : "overview";
  return (
    <>
      <PageHeader eyebrow="Administration" title={tab === "audit" ? "Audit log" : "Settings"} sub="Limits, allowlist, AI configuration, retention, approvals and the audit trail." />
      <div className="console">
        <Tabs vertical tabs={tabs} value={tab} onChange={(t) => setParams({ tab: t })} />
        <div className="tabpanel" key={tab}>
          {tab === "overview" && <Configuration />}{tab === "requests" && <ChangeRequests />}{tab === "audit" && <Audit />}{tab === "demo" && <DemoLab />}
        </div>
      </div>
    </>
  );
}
