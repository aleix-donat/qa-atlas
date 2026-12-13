import { useState } from "react";
import { api } from "../api";
import { useApp, WithProject } from "../ctx";
import { useAsync } from "../hooks";
import { Badge, Btn, Drawer, Empty, ErrorBox, Field, KV, Loading, Metric, Notice, PageHeader, Panel, Table, Tabs, Tag, useToast } from "../ui";

function Register({ pid, open, onClose }: { pid: number; open: boolean; onClose: () => void }) {
  const { refresh } = useApp();
  const toast = useToast();
  const [form, setForm] = useState({ name: "", base_url: "" });
  const [err, setErr] = useState("");
  const register = async () => {
    try { await api(`/projects/${pid}/applications`, { method: "POST", body: form }); toast.push(`Application “${form.name}” registered.`); setForm({ name: "", base_url: "" }); setErr(""); await refresh(); onClose(); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <Drawer open={open} onClose={onClose} label="Applications" title="Register application">
      <div className="stack-s">
        <Notice kind="warn">The host must already be on the target allowlist. Add hosts through a change request in Settings (a second admin approves it).</Notice>
        <Field label="Name">{(id) => <input id={id} style={{ width: "100%" }} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
        <Field label="Base URL">{(id) => <input id={id} style={{ width: "100%" }} placeholder="http://127.0.0.1:8100" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />}</Field>
        {err && <p role="alert" style={{ color: "var(--bad)", margin: 0 }}>{err}</p>}
        <div><Btn kind="primary" disabled={!form.name || !form.base_url} onClick={register}>Register</Btn></div>
      </div>
    </Drawer>
  );
}

function Body({ pid }: { pid: number }) {
  const { apps, refresh, can, project } = useApp();
  const toast = useToast();
  const comps = useAsync(() => api<any[]>(`/projects/${pid}/components`), [pid]);
  const [tab, setTab] = useState("apps");
  const [ver, setVer] = useState<Record<number, string>>({});
  const [reg, setReg] = useState(false);
  const routes = apps.reduce((n, a) => n + a.routes.length, 0);
  return (
    <div className="stack">
      <div className="cols c4">
        <Metric rule label="Applications" value={apps.length} />
        <Metric rule label="Routes & endpoints" value={routes} hint={`${apps.reduce((n, a) => n + a.routes.filter((r) => r.critical).length, 0)} marked critical`} />
        <Metric rule label="Components" value={comps.data?.length ?? "—"} hint="drive risk analysis" />
        <Metric rule label="Versions tracked" value={apps.reduce((n, a) => n + a.versions.length, 0)} />
      </div>
      <div className="console">
      <Tabs vertical tabs={[["apps", "Applications"], ["components", "Components"], ["config", "Project configuration"]]} value={tab} onChange={setTab} />
      <div className="tabpanel" key={tab}>
        {tab === "apps" && (
          <div className="stack">
            <div className="row between"><span className="muted">Registered targets for <b>{project?.name}</b></span>{can("engineer") && <Btn kind="primary" onClick={() => setReg(true)}>Register application</Btn>}</div>
            {apps.length === 0 && <Empty title="No applications registered">Register a target. Its host must already be on the allowlist.</Empty>}
            {apps.map((a) => (
              <Panel key={a.id} label={`Application #${a.id}`} title={a.name} className="accent"
                aside={<span className="row tight"><span className="mono">{a.base_url}</span><Badge value="idle" label={a.environment} />{a.is_synthetic && <Badge value="approved" label="synthetic target" />}</span>}>
                <div className="cols c3">
                  <div><h3 style={{ marginBottom: 6 }}>Versions</h3>
                    <Table compact rowKey={(v: any) => v.id} rows={a.versions} empty={<p className="muted">No versions.</p>} cols={[{ key: "l", head: "Label", cell: (v: any) => v.label }, { key: "g", head: "Ref", cell: (v: any) => <span className="mono">{v.git_ref || "—"}</span> }]} />
                    {can("engineer") && <div className="row" style={{ marginTop: 8 }}><input aria-label="New version label" placeholder="v1.2.0" value={ver[a.id] ?? ""} onChange={(e) => setVer({ ...ver, [a.id]: e.target.value })} />
                      <Btn size="sm" disabled={!ver[a.id]} onClick={async () => { await api(`/applications/${a.id}/versions`, { method: "POST", body: { label: ver[a.id] } }); setVer({ ...ver, [a.id]: "" }); await refresh(); toast.push("Version added."); }}>Add version</Btn></div>}
                  </div>
                  <div><h3 style={{ marginBottom: 6 }}>Pages</h3>
                    <Table compact rowKey={(r: any) => r.id} rows={a.routes.filter((r) => r.kind === "page")} empty={<p className="muted">None discovered.</p>}
                      cols={[{ key: "p", head: "Path", cell: (r: any) => <span className="mono">{r.path}</span> }, { key: "c", head: "", cell: (r: any) => r.critical && <Badge value="high" label="critical" /> }, { key: "s", head: "Source", cell: (r: any) => <span className="muted">{r.source}</span> }]} /></div>
                  <div><h3 style={{ marginBottom: 6 }}>API endpoints</h3>
                    <Table compact rowKey={(r: any) => r.id} rows={a.routes.filter((r) => r.kind === "api")} empty={<p className="muted">None registered.</p>}
                      cols={[{ key: "m", head: "Method", cell: (r: any) => <span className="mono">{r.method}</span> }, { key: "p", head: "Path", cell: (r: any) => <span className="mono">{r.path}</span> }, { key: "c", head: "", cell: (r: any) => r.critical && <Badge value="high" label="critical" /> }]} /></div>
                </div>
              </Panel>
            ))}
          </div>
        )}
        {tab === "components" && (
          <Panel label="Map" title="Components & declared criticality" aside={<span className="muted">used by change-impact analysis</span>}>
            {comps.loading ? <Loading /> : comps.error ? <ErrorBox error={comps.error} retry={comps.reload} /> : (
              <Table rowKey={(c: any) => c.id} rows={comps.data ?? []} empty={<Empty title="No components defined">Components map source files to routes and tests.</Empty>}
                cols={[{ key: "n", head: "Component", cell: (c: any) => <b>{c.name}</b> }, { key: "k", head: "Criticality", cell: (c: any) => <span className="row tight"><span className="mono">{c.criticality}/5</span><span className="lane" style={{ width: 50, minWidth: 0 }} aria-hidden><i style={{ width: `${c.criticality * 20}%`, background: c.criticality >= 4 ? "var(--bad-fill)" : "var(--text-3)" }} /></span></span> },
                  { key: "g", head: "File globs", cell: (c: any) => <span className="mono">{c.file_globs.join(", ")}</span> }, { key: "r", head: "Routes", cell: (c: any) => <span className="mono">{c.routes.join(", ")}</span> },
                  { key: "d", head: "Depends on", cell: (c: any) => c.depends_on.join(", ") || "—" }]} />
            )}
          </Panel>
        )}
        {tab === "config" && (
          <Panel label="Project" title={project?.name ?? ""} tone="boxed">
            <KV items={[["Description", project?.description || "—"], ["Project id", <span key="i" className="mono">{project?.id}</span>], ["Risk weights", project?.config?.risk_weights ? <span key="w" className="mono">{JSON.stringify(project.config.risk_weights)}</span> : <Tag>defaults</Tag>], ["Plan threshold", project?.config?.plan_threshold ?? <Tag>default 25</Tag>]]} />
            <p className="muted" style={{ marginTop: 10 }}>Weights are edited under Change Impact; execution limits and the target allowlist under Settings.</p>
          </Panel>
        )}
      </div>
      </div>
      <Register pid={pid} open={reg} onClose={() => setReg(false)} />
    </div>
  );
}

export default function Explorer() {
  return (<><PageHeader eyebrow="Workspace" title="Applications" sub="Registered applications, versions, routes, API endpoints and the component map that drives risk analysis." /><WithProject>{(p) => <Body pid={p.id} />}</WithProject></>);
}
