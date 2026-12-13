import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

/* ── contextual strip: pages publish what the operator is looking at ── */
export type StripItem = [label: string, value: ReactNode];
const StripCtx = createContext<{ items: StripItem[]; set: (i: StripItem[]) => void }>({ items: [], set: () => {} });
export function StripProvider({ children }: { children: ReactNode }) {
  const [items, set] = useState<StripItem[]>([]);
  const v = useMemo(() => ({ items, set }), [items]);
  return <StripCtx.Provider value={v}>{children}</StripCtx.Provider>;
}
export const useStripItems = () => useContext(StripCtx).items;
/** Publish context items for the current screen; cleared on unmount. `key` must change when the content does. */
export function useStrip(items: StripItem[], key: string) {
  const { set } = useContext(StripCtx);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { set(items); return () => set([]); }, [key]);
}

/* ── command palette: navigation + operational jumps (not a chat prompt) ── */
export interface Cmd { id: string; group: string; label: string; hint?: string; run: () => void }
export function CommandPalette({ open, onClose, commands }: { open: boolean; onClose: () => void; commands: Cmd[] }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const nav = useNavigate();
  const list = useMemo(() => {
    const t = q.trim().toLowerCase();
    const num = /^#?(\d+)$/.exec(t)?.[1];
    const extra: Cmd[] = num ? [
      { id: "x-ex", group: "Jump", label: `Open execution #${num}`, hint: "Live Executions", run: () => nav(`/execution/${num}`) },
      { id: "x-in", group: "Jump", label: `Open failure analysis for result #${num}`, hint: "Failure Analysis", run: () => nav(`/investigation/${num}`) },
    ] : [];
    const base = t ? commands.filter((c) => `${c.group} ${c.label}`.toLowerCase().includes(t)) : commands;
    return [...extra, ...base].slice(0, 40);
  }, [q, commands, nav]);
  useEffect(() => { if (open) { setQ(""); setI(0); setTimeout(() => input.current?.focus(), 0); } }, [open]);
  useEffect(() => setI(0), [q]);
  if (!open) return null;
  const go = (c?: Cmd) => { if (c) { onClose(); c.run(); } };
  return (
    <div className="palette-wrap" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <div className="pal-in">
          <span className="pal-k" aria-hidden>GO</span>
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Screen, project, #execution, #result…" aria-label="Command"
            role="combobox" aria-expanded="true" aria-controls="pal-list" aria-activedescendant={list[i] ? `pal-${list[i].id}` : undefined}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(x + 1, list.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(x - 1, 0)); }
              else if (e.key === "Enter") { e.preventDefault(); go(list[i]); }
              else if (e.key === "Escape") { e.preventDefault(); onClose(); }
            }} />
          <kbd>Esc</kbd>
        </div>
        <ul id="pal-list" role="listbox" className="pal-list">
          {list.length === 0 && <li className="pal-empty">No match</li>}
          {list.map((c, n) => (
            <li key={c.id} id={`pal-${c.id}`} role="option" aria-selected={n === i} className={n === i ? "on" : ""} onMouseEnter={() => setI(n)} onClick={() => go(c)}>
              <span className="pal-g">{c.group}</span><span>{c.label}</span><span className="pal-h">{c.hint}</span>
            </li>
          ))}
        </ul>
        <div className="pal-foot"><kbd>↑↓</kbd> select <kbd>Enter</kbd> run <kbd>Esc</kbd> close</div>
      </div>
    </div>
  );
}

/** Backend liveness, read from the real /health endpoint. */
export function useHealth(enabled = true) {
  const [s, setS] = useState<"ok" | "down" | "?">("?");
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    const ping = () => fetch("/health").then((r) => live && setS(r.ok ? "ok" : "down")).catch(() => live && setS("down"));
    ping();
    const t = setInterval(ping, 20000);
    return () => { live = false; clearInterval(t); };
  }, [enabled]);
  return s;
}
