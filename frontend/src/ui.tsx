import {
  createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState,
  type ButtonHTMLAttributes, type KeyboardEvent, type ReactNode,
} from "react";
import { blobUrl } from "./api";

/* ── formatting ─────────────────────────────────────── */
/** Server timestamps are naive UTC; without a zone the browser would read them as local time. */
export const parseTs = (iso: string) => new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
export const fmtTime = (iso?: string | null) => (iso ? parseTs(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");
export const fmtMs = (ms?: number | null) => (ms == null ? "—" : ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`);
export const pathOf = (url: string) => url.replace(/^https?:\/\/[^/]+/, "") || "/";

/* ── status language: tone class + glyph (CSS) + word ── */
const STATUS_CLASS: Record<string, string> = {
  passed: "ok", failed: "bad", error: "bad", timeout: "bad", running: "run", queued: "idle", cancelled: "idle", skipped: "idle",
  stable: "ok", flaky: "warn", consistently_failing: "bad", isolated_failure: "warn", insufficient_data: "idle", no_data: "idle",
  critical: "crit", high: "hot", medium: "warn", low: "ok", serious: "hot", moderate: "warn", minor: "idle",
  completed: "ok", approved: "ok", rejected: "bad", pending: "warn", draft: "run", rejected_by_validation: "bad",
  identical: "ok", minor_change: "idle", layout_shift: "hot", significant: "bad",
  application_defect: "bad", test_instability: "warn", infrastructure: "hot", environment: "warn", unknown: "idle",
  confirmed: "ok", probable: "warn", hypothesis: "idle",
};
export function Badge({ value, label }: { value: string; label?: string }) {
  return <span className={`badge ${STATUS_CLASS[value] ?? "idle"}`}>{(label ?? value).replace(/_/g, " ")}</span>;
}
export const Tag = ({ children, kind }: { children: ReactNode; kind?: "ai" | "seed" }) => <span className={`tag ${kind ?? ""}`}>{children}</span>;
export const SeedTag = () => <Tag kind="seed">seeded demo</Tag>;

/* ── structure ──────────────────────────────────────── */
export function PageHeader({ title, sub, eyebrow, children }: { title: string; sub?: string; eyebrow?: string; children?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {children && <div className="head-actions">{children}</div>}
    </header>
  );
}

type PanelTone = "plain" | "soft" | "boxed" | "dark" | "accent";
export function Panel({ title, label, children, aside, tone = "plain", className = "", no }: { title?: string; label?: string; children: ReactNode; aside?: ReactNode; tone?: PanelTone; className?: string; no?: string }) {
  const cls = tone === "plain" ? "" : tone;
  return (
    <section className={`panel ${cls} ${className}`}>
      {(title || aside || label) && (
        <div className="panel-head">
          <div>
            {label && <span className="panel-label">{label}</span>}
            {title && <h2>{no && <span className="sect-no">{no}</span>}{title}</h2>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}
/** Back-compat alias; new code should use Panel. */
export const Card = Panel;

export function Btn({ busy, kind = "default", size, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { busy?: boolean; kind?: "default" | "primary" | "danger" | "solid" | "quiet"; size?: "sm" }) {
  return (
    <button type="button" {...rest} className={`btn ${kind === "default" ? "" : kind} ${size ?? ""} ${rest.className ?? ""}`} disabled={rest.disabled || busy} aria-busy={busy || undefined}>
      {busy ? <>Working…</> : children}
    </button>
  );
}

export const KV = ({ items }: { items: [string, ReactNode][] }) => (
  <dl className="kv">{items.map(([k, v]) => <div key={k} style={{ display: "contents" }}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
);

export function Metric({ label, value, hint, tone, xl, rule }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "ok" | "bad" | "warn"; xl?: boolean; rule?: boolean }) {
  return (
    <div className={`metric ${tone ?? ""} ${rule ? "rule" : ""}`}>
      <div className="m-label">{label}</div>
      <div className={`m-value ${xl ? "xl" : ""}`}>{value}</div>
      {hint && <div className="m-hint">{hint}</div>}
    </div>
  );
}
export const Stat = ({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: string }) =>
  <Metric label={label} value={value} hint={hint} rule tone={tone === "bad" || tone === "ok" || tone === "warn" ? tone : undefined} />;

export function Meter({ value, max = 100, tone, hatch, label }: { value: number; max?: number; tone?: "ok" | "warn" | "bad"; hatch?: boolean; label: string }) {
  return (
    <div className={`meter ${tone ?? ""} ${hatch ? "hatch" : ""}`} role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.round(value)}>
      <i style={{ width: `${Math.max(0, Math.min(100, (value / max) * 100))}%` }} />
    </div>
  );
}

/** Confidence is a relative weight. Below 0.6 it is drawn hatched and labelled so it does not read as authoritative. */
export function Confidence({ value }: { value: number }) {
  const low = value < 0.6;
  return (
    <span className="row tight" title={`confidence ${value.toFixed(2)} (relative weight of evidence, not a probability)`}>
      <span style={{ width: 84 }}><Meter value={value * 100} hatch={low} tone={low ? undefined : "ok"} label={`confidence ${value.toFixed(2)}`} /></span>
      <span className="mono">{value.toFixed(2)}</span>
      {low && <span className="tag">low</span>}
    </span>
  );
}

/* ── states ─────────────────────────────────────────── */
export const Loading = ({ what = "data" }: { what?: string }) => <div className="state loading" role="status">Loading {what}…</div>;
export function ErrorBox({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div className="state error" role="alert">
      <span><strong>Something went wrong.</strong> {error.message}{(error as any).correlationId && <span className="mono"> (ref {(error as any).correlationId})</span>}</span>
      {retry && <Btn size="sm" onClick={retry}>Retry</Btn>}
    </div>
  );
}
export const Empty = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="state empty"><strong>{title}</strong>{children && <p>{children}</p>}</div>
);
export function Notice({ kind = "info", children }: { kind?: "info" | "warn" | "demo" | "ok"; children: ReactNode }) {
  return <div className={`notice ${kind}`} role="note"><div>{children}</div></div>;
}

/* ── inputs ─────────────────────────────────────────── */
export function Field({ label, children, className = "" }: { label: string; children: (id: string) => ReactNode; className?: string }) {
  const id = useId();
  return <div className={`field ${className}`}><label htmlFor={id}>{label}</label>{children(id)}</div>;
}
export function Search({ value, onChange, label = "Search" }: { value: string; onChange: (v: string) => void; label?: string }) {
  return <div className="search"><input type="search" aria-label={label} placeholder={`${label}…`} value={value} onChange={(e) => onChange(e.target.value)} /></div>;
}
export function Segmented<T extends string>({ options, value, onChange, label }: { options: [T, string][]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([k, l]) => <button key={k} type="button" aria-pressed={value === k} onClick={() => onChange(k)}>{l}</button>)}
    </div>
  );
}
export function Tabs({ tabs, value, onChange, vertical }: { tabs: [string, string][]; value: string; onChange: (v: string) => void; vertical?: boolean }) {
  const onKey = (e: KeyboardEvent) => {
    const i = tabs.findIndex(([k]) => k === value);
    const [nx, pv] = vertical ? ["ArrowDown", "ArrowUp"] : ["ArrowRight", "ArrowLeft"];
    const n = e.key === nx ? i + 1 : e.key === pv ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : null;
    if (n == null) return;
    e.preventDefault();
    const next = tabs[(n + tabs.length) % tabs.length][0];
    onChange(next);
    (e.currentTarget.querySelector(`[data-tab="${next}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <div className={`tabs ${vertical ? "v" : ""}`} role="tablist" aria-orientation={vertical ? "vertical" : "horizontal"} onKeyDown={onKey}>
      {tabs.map(([k, label]) => (
        <button key={k} data-tab={k} role="tab" type="button" aria-selected={value === k} tabIndex={value === k ? 0 : -1} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

/* ── overlays ───────────────────────────────────────── */
function useOverlay(open: boolean, onClose: () => void, box: React.RefObject<HTMLElement>) {
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    const el = box.current;
    const focusables = () => Array.from(el?.querySelectorAll<HTMLElement>("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])") ?? []).filter((x) => !x.hasAttribute("disabled"));
    (focusables()[0] ?? el)?.focus();
    const key = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); }
      if (e.key === "Tab") {
        const f = focusables(); if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", key);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", key); document.body.style.overflow = overflow; prev?.focus?.(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
}

export function Dialog({ open, title, children, onClose, danger, actions }: { open: boolean; title: string; children: ReactNode; onClose: () => void; danger?: boolean; actions: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  useOverlay(open, onClose, ref);
  if (!open) return null;
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div ref={ref} className={`dialog ${danger ? "danger" : ""}`} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1}>
        <h2 id={id}>{title}</h2>
        <div>{children}</div>
        <div className="actions">{actions}</div>
      </div>
    </>
  );
}

/** Confirm-before-act pattern. `ask(opts)` resolves to true when the user confirms. */
export function useConfirm() {
  const [state, setState] = useState<{ title: string; body: ReactNode; confirm: string; danger?: boolean; resolve: (v: boolean) => void } | null>(null);
  const ask = useCallback((o: { title: string; body: ReactNode; confirm: string; danger?: boolean }) => new Promise<boolean>((resolve) => setState({ ...o, resolve })), []);
  const close = (v: boolean) => { state?.resolve(v); setState(null); };
  const node = (
    <Dialog open={!!state} title={state?.title ?? ""} danger={state?.danger} onClose={() => close(false)}
      actions={<><Btn onClick={() => close(false)}>Cancel</Btn><Btn kind={state?.danger ? "danger" : "primary"} onClick={() => close(true)}>{state?.confirm}</Btn></>}>
      {state?.body}
    </Dialog>
  );
  return { ask, node };
}

export function Drawer({ open, title, label, onClose, children }: { open: boolean; title: string; label?: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const id = useId();
  useOverlay(open, onClose, ref);
  if (!open) return null;
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside ref={ref} className="drawer" role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1}>
        <div className="drawer-head">
          <div>{label && <span className="panel-label">{label}</span>}<h2 id={id}>{title}</h2></div>
          <Btn size="sm" onClick={onClose} aria-label="Close panel">Close ✕</Btn>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

/* ── toasts: success feedback for every state-changing action ── */
interface Toast { id: number; text: string; kind: "ok" | "error" }
const ToastCtx = createContext<{ push: (text: string, kind?: "ok" | "error") => void }>({ push: () => undefined });
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const seq = useRef(0);
  const push = useCallback((text: string, kind: "ok" | "error" = "ok") => {
    const id = ++seq.current;
    setItems((x) => [...x, { id, text, kind }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "error" ? 9000 : 4500);
  }, []);
  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => <div key={t.id} className={`toast ${t.kind}`}><span>{t.text}</span><button aria-label="Dismiss" onClick={() => setItems((x) => x.filter((i) => i.id !== t.id))}>✕</button></div>)}
      </div>
    </ToastCtx.Provider>
  );
}

/* ── evidence ───────────────────────────────────────── */
/** Image behind the authenticated API: fetched with the bearer token, shown as an object URL. */
export function AuthImage({ path, alt }: { path: string; alt: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [err, setErr] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    let live = true;
    setSrc(null); setErr(false);
    blobUrl(path).then((u) => { url = u; if (live) setSrc(u); }).catch(() => live && setErr(true));
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [path]);
  if (err) return <div className="img-missing">Image unavailable (expired or removed)</div>;
  if (!src) return <div className="skeleton" style={{ height: 160 }} role="status" aria-label="Loading image" />;
  return <img className="shot" src={src} alt={alt} />;
}

export function Term({ lines, label }: { lines: { ts?: string; text: string; level?: string }[]; label: string }) {
  return (
    <div className="term" role="log" aria-label={label} tabIndex={0}>
      {lines.map((l, i) => <div key={i} className="l">{l.ts !== undefined && <span className="ts">{l.ts}</span>}<span className={l.level ?? ""}>{l.text}</span></div>)}
    </div>
  );
}

/* ── table: dense on desktop, record list on phones ─── */
export function Table<T>({ cols, rows, empty, onRow, rowKey, selected, stackable = true, compact, follow }: {
  cols: { key: string; head: string; cell: (r: T) => ReactNode; cls?: string; sort?: (r: T) => string | number | null }[];
  rows: T[]; empty?: ReactNode; onRow?: (r: T) => void; rowKey: (r: T, i: number) => string | number; selected?: (r: T) => boolean; stackable?: boolean; compact?: boolean;
  /** Arrow keys move the selection (and call onRow) instead of only moving focus. */
  follow?: boolean;
}) {
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const body = useRef<HTMLTableSectionElement>(null);
  const view = useMemo(() => {
    const c = sort && cols.find((x) => x.key === sort.key);
    if (!c?.sort || !sort) return rows;
    const f = c.sort;
    return [...rows].sort((x, y) => {
      const a = f(x), b = f(y);
      if (a == null) return 1;
      if (b == null) return -1;
      return (a < b ? -1 : a > b ? 1 : 0) * sort.dir;
    });
  }, [rows, sort, cols]);
  if (!rows.length) return <>{empty ?? <Empty title="Nothing here yet" />}</>;
  const keys = (e: KeyboardEvent<HTMLTableRowElement>, r: T) => {
    if (!onRow) return;
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRow(r); return; }
    const d = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const trs = Array.from(body.current?.querySelectorAll<HTMLTableRowElement>("tr") ?? []);
    const i = trs.indexOf(e.currentTarget) + d;
    if (i >= 0 && i < trs.length) { trs[i].focus(); if (follow) onRow(view[i]); }
  };
  return (
    <div className="table-wrap">
      <table className={`tbl ${stackable ? "stackable" : ""} ${compact ? "compact" : ""}`}>
        <thead><tr>{cols.map((c) => (
          <th key={c.key} className={c.cls} scope="col" aria-sort={sort?.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : c.sort ? "none" : undefined}>
            {c.sort ? <button type="button" className="th-sort" onClick={() => setSort(sort?.key === c.key ? (sort.dir === 1 ? { key: c.key, dir: -1 } : null) : { key: c.key, dir: 1 })}>{c.head}<span aria-hidden>{sort?.key === c.key ? (sort.dir === 1 ? " ▲" : " ▼") : " ↕"}</span></button> : c.head}
          </th>))}</tr></thead>
        <tbody ref={body}>
          {view.map((r, i) => (
            <tr key={rowKey(r, i)} className={onRow ? "clickable" : ""} onClick={onRow ? () => onRow(r) : undefined} aria-selected={selected ? selected(r) : undefined}
              onKeyDown={(e) => keys(e, r)} tabIndex={onRow ? 0 : undefined}>
              {cols.map((c) => <td key={c.key} className={c.cls} data-label={c.head}>{c.cell(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="pager">
      <Btn size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>← Prev</Btn>
      <span className="mono">PAGE {page}/{pages} · {total} TOTAL</span>
      <Btn size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next →</Btn>
    </div>
  );
}
