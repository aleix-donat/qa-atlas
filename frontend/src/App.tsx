import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Mark, SurveyMap, Wordmark } from "./brand";
import { useApp } from "./ctx";
import { Btn, Notice } from "./ui";
import { CommandPalette, StripProvider, useHealth, useStripItems, type Cmd } from "./shell";
import Overview from "./pages/Overview";
import Explorer from "./pages/Explorer";
import Impact from "./pages/Impact";
import Tests from "./pages/Tests";
import Execution from "./pages/Execution";
import Investigation from "./pages/Investigation";
import Exploration from "./pages/Exploration";
import Flaky from "./pages/Flaky";
import Generation from "./pages/Generation";
import Quality from "./pages/Quality";
import Settings from "./pages/Settings";

interface NavItem { to: string; label: string; admin?: boolean }
/** Grouped around the actual workflow. Every entry is a real, working screen (no placeholders). */
export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Workspace", items: [{ to: "/", label: "Overview" }, { to: "/explorer", label: "Applications" }] },
  { group: "Quality Intelligence", items: [{ to: "/impact", label: "Change Impact" }] },
  { group: "Testing", items: [{ to: "/tests", label: "Test Suites" }, { to: "/exploration", label: "Exploratory Testing" }, { to: "/execution", label: "Live Executions" }, { to: "/generation", label: "Test Generation" }] },
  { group: "Investigation", items: [{ to: "/investigation", label: "Failure Analysis" }, { to: "/flaky", label: "Flaky Tests" }] },
  { group: "Quality Assurance", items: [{ to: "/quality?tab=a11y", label: "Accessibility" }, { to: "/quality?tab=visual", label: "Visual Regression" }] },
  { group: "Administration", items: [{ to: "/settings", label: "Settings" }, { to: "/settings?tab=audit", label: "Audit Log", admin: true }] },
];

function isActive(to: string, loc: { pathname: string; search: string }) {
  const [path, qs] = to.split("?");
  if (path === "/") return loc.pathname === "/";
  if (!loc.pathname.startsWith(path)) return false;
  if (qs) return new URLSearchParams(loc.search).get("tab") === new URLSearchParams(qs).get("tab");
  // plain entry is active only when a sibling with an explicit tab is not
  const tab = new URLSearchParams(loc.search).get("tab");
  return !(path === "/quality" || (path === "/settings" && tab === "audit"));
}

function useTheme() {
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    const saved = localStorage.getItem("qa-atlas-theme");
    if (saved === "light" || saved === "dark") return saved;
    return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  return { theme, toggle: () => { const n = theme === "dark" ? "light" : "dark"; localStorage.setItem("qa-atlas-theme", n); setTheme(n); } };
}

function Login() {
  const { login } = useApp();
  const [token, setTok] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="login">
      <div className="login-art">
        <div className="row" style={{ color: "#fff" }}><Mark size={34} /><span className="wm" style={{ font: "600 20px var(--font-display)", letterSpacing: ".03em" }}>QA/ATLAS</span></div>
        <SurveyMap />
        <div>
          <h1>Locate the <i>signal</i> in every change.</h1>
          <p>Risk-aware quality engineering: explain what changed, decide what to test, and separate what is observed from what is only suspected.</p>
        </div>
        <div className="coords"><span>Impact</span><span>Execution</span><span>Evidence</span><span>Review</span></div>
      </div>
      <main className="login-form">
        <h2>Sign in</h2>
        <p className="muted">Use the API token issued by your administrator. It is kept in session storage for this tab only.</p>
        <form className="stack-s" onSubmit={async (e) => { e.preventDefault(); setBusy(true); setErr(""); try { await login(token.trim()); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); } }}>
          <div className="field"><label htmlFor="token">API token</label>
            <input id="token" type="password" autoComplete="off" value={token} onChange={(e) => setTok(e.target.value)} style={{ width: "100%" }} aria-describedby={err ? "tok-err" : undefined} aria-invalid={!!err} /></div>
          {err && <p id="tok-err" role="alert" style={{ color: "var(--bad)", margin: 0 }}>{err}</p>}
          <div><Btn kind="primary" type="submit" busy={busy} disabled={token.length < 8}>Sign in</Btn></div>
        </form>
      </main>
    </div>
  );
}

function Shell() {
  const { me, logout, projects, project, setProjectId, can, app } = useApp();
  const loc = useLocation();
  const navigate = useNavigate();
  const { theme, toggle } = useTheme();
  const health = useHealth(!!me);
  const strip = useStripItems();
  const [pal, setPal] = useState(false);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = /INPUT|TEXTAREA|SELECT/.test(t?.tagName) || t?.isContentEditable;
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) { e.preventDefault(); setPal(true); }
    };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, []);
  const cmds: Cmd[] = useMemo(() => [
    ...NAV.flatMap((g) => g.items.filter((i) => !i.admin || can("admin")).map((i) => ({ id: i.to, group: g.group, label: i.label, hint: i.to, run: () => navigate(i.to) }))),
    ...projects.map((p) => ({ id: `p${p.id}`, group: "Project", label: `Switch to ${p.name}`, run: () => setProjectId(p.id) })),
    { id: "theme", group: "System", label: theme === "dark" ? "Switch to light theme" : "Switch to dark theme", run: toggle },
    { id: "out", group: "System", label: "Sign out", run: logout },
  ], [projects, can, navigate, setProjectId, theme, toggle, logout]);
  if (!me) return <Login />;
  let n = 0;
  const latest = app?.versions?.[app.versions.length - 1];
  return (
    <div className="app">
      <a className="skip" href="#content">Skip to content</a>
      <header className="cmdbar">
        <Link to="/" className="cmd-brand" aria-label="QA Atlas overview"><Mark /><Wordmark /></Link>
        <label className="cmd-cell cmd-proj"><span>PROJECT</span>
          <select aria-label="Project" value={project?.id ?? ""} onChange={(e) => setProjectId(Number(e.target.value))}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <div className="cmd-cell cmd-env"><span>TARGET</span><b className="mono">{app ? `${app.environment}` : "—"}</b></div>
        <div className="cmd-spacer" />
        <button type="button" className="cmd-search" onClick={() => setPal(true)} aria-label="Open command palette"><span>Jump to screen, project, #id</span><kbd>Ctrl K</kbd></button>
        <div className="cmd-cell cmd-sys" role="status"><span>SYSTEM</span><b className={`sys ${health}`}>{health === "ok" ? "■ NOMINAL" : health === "down" ? "✕ API DOWN" : "○ …"}</b></div>
        <div className="cmd-cell cmd-user"><span>{me.role}</span>
          <span className="row tight"><button type="button" className="cmd-btn" onClick={toggle} aria-pressed={theme === "dark"}>{theme === "dark" ? "Light" : "Dark"}</button><button type="button" className="cmd-btn" onClick={logout}>Sign out</button></span></div>
      </header>
      <nav className="secbar" aria-label="Primary">
        {NAV.map((g) => (
          <div className="sec-group" key={g.group} role="group" aria-label={g.group}>
            <span className="sec-label" aria-hidden>{g.group}</span>
            <div className="sec-items">
              {g.items.filter((i) => !i.admin || can("admin")).map((i) => {
                n += 1;
                return <Link key={i.to} to={i.to} className="sec-link" aria-current={isActive(i.to, loc) ? "page" : undefined}><span className="ix" aria-hidden="true">{String(n).padStart(2, "0")}</span>{i.label}</Link>;
              })}
            </div>
          </div>
        ))}
      </nav>
      <div className="ctxstrip" aria-label="Context">
        <span><i>PRJ</i><b>{project?.name ?? "—"}</b></span>
        {app && <span><i>URL</i><b className="mono">{app.base_url}</b></span>}
        {latest && <span><i>VER</i><b className="mono">{latest.label}</b></span>}
        {strip.map(([l, v]) => <span key={l} className="hot"><i>{l}</i><b className="mono">{v}</b></span>)}
      </div>
      <main className="page" id="content" tabIndex={-1}>
        {!project ? (
          <Notice kind="demo">No projects yet. An admin can load the labelled demo project under <Link to="/settings?tab=demo">Settings → Demo lab</Link>.</Notice>
        ) : null}
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/explorer" element={<Explorer />} />
          <Route path="/impact" element={<Impact />} />
          <Route path="/tests" element={<Tests />} />
          <Route path="/execution" element={<Execution />} />
          <Route path="/execution/:id" element={<Execution />} />
          <Route path="/investigation" element={<Investigation />} />
          <Route path="/investigation/:resultId" element={<Investigation />} />
          <Route path="/exploration" element={<Exploration />} />
          <Route path="/flaky" element={<Flaky />} />
          <Route path="/generation" element={<Generation />} />
          <Route path="/quality" element={<Quality />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
      <CommandPalette open={pal} onClose={() => setPal(false)} commands={cmds} />
    </div>
  );
}

export default function App() {
  return <StripProvider><Shell /></StripProvider>;
}
