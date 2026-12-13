import { useState } from "react";

/* Visualisation kit. Every chart draws stored data only, labels its axes, exposes a readout on hover/focus,
   encodes state with shape or pattern as well as colour, and has an explicit empty state. */

const FILL: Record<string, string> = { passed: "p", failed: "f", error: "f", timeout: "f", running: "r" };

/** One cell per result, oldest first. Failures are tall, passes short, so the pattern survives without colour. */
export function HistoryStrip({ statuses, max = 20 }: { statuses: string[]; max?: number }) {
  const s = statuses.slice(-max);
  return (
    <span className="strip" role="img" aria-label={`recent results: ${s.join(", ") || "none"}`}>
      {s.length === 0 && <span className="muted">no runs</span>}
      {s.map((x, i) => <span key={i} className={FILL[x] ?? "i"} title={x} />)}
    </span>
  );
}

/** Instrument-style scale 0–100 with graded zones and a needle. */
export function ScoreDial({ value, label }: { value: number | null; label: string }) {
  const v = value ?? 0;
  return (
    <svg viewBox="0 0 300 54" className="chart gauge" role="img" aria-label={`${label}: ${value ?? "no data"}`}>
      <rect x="0" y="22" width="180" height="8" fill="var(--bad-fill)" opacity=".85" />
      <rect x="180" y="22" width="51" height="8" fill="var(--warn-fill)" opacity=".85" />
      <rect x="231" y="22" width="69" height="8" fill="var(--ok-fill)" opacity=".85" />
      {Array.from({ length: 11 }, (_, i) => (
        <g key={i}><line x1={i * 30} x2={i * 30} y1={i % 5 === 0 ? 14 : 18} y2={34} stroke="var(--rule)" strokeWidth="1" />
          {i % 5 === 0 && <text x={i * 30} y="48" textAnchor={i === 0 ? "start" : i === 10 ? "end" : "middle"}>{i * 10}</text>}</g>
      ))}
      {value != null && <g transform={`translate(${v * 3} 0)`}><path d="M-6 0 L6 0 L0 13 Z" fill="var(--text)" /><line y1="13" y2="38" stroke="var(--text)" strokeWidth="2" /></g>}
    </svg>
  );
}

interface ExecItem { id: number; counts: Record<string, number>; total: number; trigger: string; status?: string; at?: string }

/** Pass / not-run / fail composition per execution, 0–100% axis. Seeded demo runs are hatched. */
export function ExecutionBars({ items }: { items: ExecItem[] }) {
  const [active, setActive] = useState<number | null>(null);
  const data = items.slice(-40);
  if (!data.length) return null;
  const step = 22, w = 16, h = 120, left = 30;
  const slots = Math.max(data.length, 24);
  const pct = (n: number, t: number) => (t ? (n / t) * h : 0);
  const cur = active != null ? data[active] : null;
  const stats = (it: ExecItem) => {
    const pass = it.counts.passed ?? 0;
    const bad = (it.counts.failed ?? 0) + (it.counts.error ?? 0) + (it.counts.timeout ?? 0);
    return { pass, bad, other: Math.max(0, it.total - pass - bad) };
  };
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${left + slots * step} ${h + 22}`} className="chart" preserveAspectRatio="xMinYMid meet" role="img" aria-label="Pass and fail composition per execution">
        <defs>
          <pattern id="seedhatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="2" height="5" fill="var(--bg)" opacity=".55" /></pattern>
        </defs>
        {[0, 50, 100].map((p) => <g key={p}><line className={`grid ${p === 0 ? "zero" : ""}`} x1={left - 4} x2={left + slots * step} y1={h - (p / 100) * h} y2={h - (p / 100) * h} /><text x={left - 8} y={h - (p / 100) * h + 3} textAnchor="end">{p}%</text></g>)}
        {data.map((it, i) => {
          const { pass, bad, other } = stats(it);
          const x = left + i * step + (step - w) / 2;
          const hp = pct(pass, it.total), ho = pct(other, it.total), hb = pct(bad, it.total);
          const seed = it.trigger === "seed";
          return (
            <g key={it.id} className={`bar ${active === i ? "active" : ""}`} tabIndex={0} role="img" aria-label={`execution ${it.id}${seed ? " (seeded demo)" : ""}: ${pass} passed, ${bad} failed`}
              onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}>
              <rect className="hit" x={x - 3} y={0} width={w + 6} height={h + 20} fill="transparent" />
              <rect x={x} y={h - hp} width={w} height={hp} fill="var(--ok-fill)" />
              <rect x={x} y={h - hp - ho} width={w} height={ho} fill="var(--idle-fill)" />
              <rect x={x} y={h - hp - ho - hb} width={w} height={hb} fill="var(--bad-fill)" />
              {seed && <rect x={x} y={h - hp - ho - hb} width={w} height={hp + ho + hb} fill="url(#seedhatch)" />}
              <text x={x + w / 2} y={h + 14} textAnchor="middle">{seed ? "s" : "#" + it.id}</text>
            </g>
          );
        })}
      </svg>
      <figcaption className="readout" aria-live="off">
        {cur ? (() => { const s = stats(cur); return `${cur.trigger === "seed" ? "SEEDED DEMO" : "#" + cur.id + " " + cur.trigger.toUpperCase()} · ${s.pass} passed · ${s.bad} failed${s.other ? ` · ${s.other} other` : ""}${cur.at ? " · " + new Date(cur.at).toLocaleDateString() : ""}`; })()
          : <span className="muted">Hover or focus a bar · hatched = seeded demo history</span>}
      </figcaption>
    </figure>
  );
}

const LEVELS = ["critical", "high", "medium", "low"] as const;
const LEVEL_COLOR: Record<string, string> = { critical: "var(--risk-critical)", high: "var(--risk-high)", medium: "var(--risk-medium)", low: "var(--risk-low)" };
export function RiskDistribution({ dist }: { dist: Record<string, number> }) {
  const total = Object.values(dist).reduce((a, b) => a + b, 0);
  if (!total) return <p className="muted">No change analysed yet.</p>;
  const ordered = LEVELS.map((k) => [k, dist[k] ?? 0] as const);
  return (
    <div className="stack-s">
      <div className="stackbar" role="img" aria-label={ordered.map(([k, v]) => `${v} ${k}`).join(", ")}>
        {ordered.filter(([, v]) => v).map(([k, v]) => <span key={k} style={{ flex: v, background: LEVEL_COLOR[k] }} title={`${k}: ${v}`} />)}
      </div>
      <ul className="legend">{ordered.map(([k, v]) => <li key={k}><i style={{ background: LEVEL_COLOR[k] }} />{k} <b className="mono">{v}</b></li>)}</ul>
    </div>
  );
}

/** Each factor: filled part = points awarded, track = the most it could contribute (weight × 100). */
export function FactorBars({ factors }: { factors: { factor: string; points: number; weight: number; value: number; explanation: string }[] }) {
  return (
    <table className="tbl compact stackable" style={{ marginTop: 8 }}>
      <thead><tr><th scope="col">Factor</th><th scope="col">Contribution</th><th scope="col" className="num">Points</th><th scope="col">Why</th></tr></thead>
      <tbody>
        {factors.map((f) => (
          <tr key={f.factor}>
            <td data-label="Factor"><b>{f.factor.replace(/_/g, " ")}</b><span className="sub-line mono">w {f.weight} × {f.value}</span></td>
            <td data-label="Contribution" style={{ width: "32%" }}>
              <div className="lane" role="img" aria-label={`${f.points} of a possible ${(f.weight * 100).toFixed(1)} points`} style={{ width: `${Math.max(8, f.weight * 100 * 3)}px`, maxWidth: "100%" }}><i style={{ width: `${f.weight ? Math.min(100, (f.points / (f.weight * 100)) * 100) : 0}%`, background: "var(--accent)" }} /></div>
            </td>
            <td className="num" data-label="Points">+{f.points}</td>
            <td data-label="Why">{f.explanation}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Components ranked by score with the plan threshold drawn as a rule. */
export function RiskRanking({ items, threshold, onPick, picked }: { items: { component: string; score: number; level: string; direct: boolean }[]; threshold: number; onPick?: (c: string) => void; picked?: string | null }) {
  if (!items.length) return null;
  const sorted = [...items].sort((a, b) => b.score - a.score);
  const rowH = 30, left = 112, width = 520;
  return (
    <svg viewBox={`0 0 ${left + width + 60} ${sorted.length * rowH + 28}`} className="chart" role="img" aria-label={`Risk score by component: ${sorted.map((i) => `${i.component} ${i.score}`).join(", ")}; plan threshold ${threshold}`}>
      <defs><pattern id="indirecthatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="2" height="5" fill="var(--bg)" opacity=".55" /></pattern></defs>
      {[0, 25, 50, 75, 100].map((p) => <g key={p}><line className={`grid ${p === 0 ? "zero" : ""}`} x1={left + (p / 100) * width} x2={left + (p / 100) * width} y1="0" y2={sorted.length * rowH} /><text x={left + (p / 100) * width} y={sorted.length * rowH + 14} textAnchor="middle">{p}</text></g>)}
      {sorted.map((it, i) => (
        <g key={it.component} className={`bar ${picked === it.component ? "active" : ""}`} tabIndex={onPick ? 0 : undefined} onClick={() => onPick?.(it.component)} onKeyDown={(e) => e.key === "Enter" && onPick?.(it.component)}>
          <rect className="hit" x="0" y={i * rowH} width={left + width + 60} height={rowH} fill="transparent" />
          <text x={left - 8} y={i * rowH + 18} textAnchor="end" style={{ fill: "var(--text)", fontSize: 11 }}>{it.component}</text>
          <rect x={left} y={i * rowH + 7} width={(Math.min(100, it.score) / 100) * width} height="15" fill={LEVEL_COLOR[it.level] ?? "var(--idle-fill)"} />
          {!it.direct && <rect x={left} y={i * rowH + 7} width={(Math.min(100, it.score) / 100) * width} height="15" fill="url(#indirecthatch)" />}
          <text x={left + (Math.min(100, it.score) / 100) * width + 6} y={i * rowH + 19} style={{ fill: "var(--text)", fontSize: 10.5 }}>{it.score} · {it.level}{it.direct ? "" : " · indirect"}</text>
        </g>
      ))}
      <line x1={left + (threshold / 100) * width} x2={left + (threshold / 100) * width} y1="-4" y2={sorted.length * rowH} stroke="var(--accent)" strokeWidth="1.5" strokeDasharray="4 3" />
      <text x={left + (threshold / 100) * width + 4} y="6" style={{ fill: "var(--accent-ink)" }}>plan threshold {threshold}</text>
    </svg>
  );
}

/** Fail rate (x) against alternation rate (y). Persistent failures sit right/low; flaky tests sit high. */
export function ReliabilityMap({ items, selected, onPick }: { items: { test_id: number; test_name: string; fail_rate: number; flip_rate: number; runs: number; classification: string }[]; selected: number | null; onPick: (id: number) => void }) {
  if (!items.length) return null;
  const W = 520, H = 280, L = 40, B = 26;
  const px = (v: number) => L + v * (W - L - 10);
  const py = (v: number) => H - B - v * (H - B - 12);
  const shape = (c: string, x: number, y: number, r: number, on: boolean) => {
    const stroke = on ? "var(--accent)" : "var(--text)";
    const props = { fill: c === "stable" ? "var(--ok-fill)" : c === "flaky" ? "var(--warn-fill)" : c === "consistently_failing" ? "var(--bad-fill)" : "var(--idle-fill)", stroke, strokeWidth: on ? 2.5 : 1 };
    if (c === "flaky") return <path d={`M${x} ${y - r} L${x + r} ${y} L${x} ${y + r} L${x - r} ${y} Z`} {...props} />;
    if (c === "consistently_failing") return <rect x={x - r * .8} y={y - r * .8} width={r * 1.6} height={r * 1.6} {...props} />;
    if (c === "isolated_failure") return <path d={`M${x} ${y - r} L${x + r} ${y + r * .8} L${x - r} ${y + r * .8} Z`} {...props} />;
    return <circle cx={x} cy={y} r={r * .85} {...props} />;
  };
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="group" aria-label="Reliability map: failure rate against alternation rate, one marker per test">
        {[0, .25, .5, .75, 1].map((t) => <g key={t}>
          <line className="grid" x1={px(t)} x2={px(t)} y1={py(1)} y2={py(0)} /><text x={px(t)} y={H - 8} textAnchor="middle">{Math.round(t * 100)}%</text>
          <line className="grid" x1={px(0)} x2={px(1)} y1={py(t)} y2={py(t)} /><text x={L - 6} y={py(t) + 3} textAnchor="end">{t.toFixed(2)}</text></g>)}
        <text x={px(1)} y={py(0) - 6} textAnchor="end">failure rate →</text>
        <text x={L + 4} y={py(1) + 10}>↑ alternation</text>
        <text x={px(.5)} y={py(.9)} textAnchor="middle" style={{ fill: "var(--warn)" }}>unstable</text>
        <text x={px(.88)} y={py(.12)} textAnchor="middle" style={{ fill: "var(--bad)" }}>persistent</text>
        {items.map((i) => (
          <g key={i.test_id} className="bar" tabIndex={0} role="button" aria-label={`${i.test_name}: ${i.classification.replace(/_/g, " ")}, failure rate ${Math.round(i.fail_rate * 100)}%, alternation ${i.flip_rate.toFixed(2)}`}
            onClick={() => onPick(i.test_id)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onPick(i.test_id)}>
            <title>{`${i.test_name} · ${i.runs} runs`}</title>
            {shape(i.classification, px(i.fail_rate), py(i.flip_rate), 5 + Math.min(5, i.runs / 8), selected === i.test_id)}
          </g>
        ))}
      </svg>
      <figcaption className="legend" style={{ marginTop: 6 }}>
        <span>● stable</span><span>◆ flaky</span><span>■ failing</span><span>▲ isolated failure</span><span className="muted">marker size = run count</span>
      </figcaption>
    </figure>
  );
}

/** Real relationships only: changed file → component (component.files) → selected test (plan reason names the component). */
export function ImpactGraph({ files, comps, tests, picked, onPick }: { files: any[]; comps: any[]; tests: any[]; picked: string | null; onPick: (c: string | null) => void }) {
  const cs = [...comps].sort((a, b) => b.score - a.score);
  const ts = tests.slice(0, 16).map((t) => ({ ...t, comp: /component '([^']+)'/.exec((t.reasons ?? []).join(" "))?.[1] ?? null }));
  const rows = Math.max(files.length, cs.length, ts.length, 1);
  const H = rows * 34 + 36, W = 920, fx = 0, fw = 280, cx = 350, cw = 220, tx = 640, tw = 280;
  const y = (i: number, n: number) => 30 + (n <= 1 ? (rows * 34) / 2 - 14 : i * ((rows * 34 - 28) / (n - 1))) ;
  const fy: Record<string, number> = {}, cy: Record<string, number> = {};
  files.forEach((f, i) => { fy[f.path] = y(i, files.length); });
  cs.forEach((c, i) => { cy[c.component] = y(i, cs.length); });
  const lvl = (l: string) => `var(--risk-${l === "critical" ? "critical" : l})`;
  const edges: { a: string; b: string; x1: number; y1: number; x2: number; y2: number; comp: string }[] = [];
  cs.forEach((c) => (c.files ?? []).forEach((p: string) => { if (fy[p] != null) edges.push({ a: p, b: c.component, x1: fx + fw, y1: fy[p], x2: cx, y2: cy[c.component], comp: c.component }); }));
  ts.forEach((t, i) => { if (t.comp && cy[t.comp] != null) edges.push({ a: t.comp, b: String(t.test_id), x1: cx + cw, y1: cy[t.comp], x2: tx, y2: y(i, ts.length), comp: t.comp }); });
  const cut = (s: string, n: number, tail = false) => (s.length > n ? (tail ? "…" + s.slice(-n + 1) : s.slice(0, n - 1) + "…") : s);
  return (
    <div className="graph-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="graph" role="group" aria-label={`Impact graph: ${files.length} changed files, ${cs.length} components, ${ts.length} selected tests. Same data as the tables below.`}>
        {[["CHANGED FILES", fx], ["COMPONENTS · RISK", cx], ["SELECTED TESTS", tx]].map(([l, x]) => <text key={l as string} x={x as number} y={12} className="g-col">{l}</text>)}
        {edges.map((e, i) => {
          const on = picked === e.comp;
          const mx = (e.x1 + e.x2) / 2;
          return <path key={i} d={`M${e.x1},${e.y1} C${mx},${e.y1} ${mx},${e.y2} ${e.x2},${e.y2}`} className={`g-edge ${on ? "on" : picked ? "dim" : ""}`} />;
        })}
        {files.map((f) => <g key={f.path}><rect x={fx} y={fy[f.path] - 11} width={fw} height={22} className="g-node" /><text x={fx + 8} y={fy[f.path] + 4} className="g-t mono">{cut(f.path, 38, true)}</text><title>{f.path}</title></g>)}
        {cs.map((c) => (
          <g key={c.component} className={`g-comp ${picked === c.component ? "sel" : ""}`} role="button" tabIndex={0} aria-pressed={picked === c.component} aria-label={`${c.component}, ${c.level} risk ${c.score}${c.direct ? "" : ", indirect"}`}
            onClick={() => onPick(picked === c.component ? null : c.component)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(picked === c.component ? null : c.component); } }}>
            <rect x={cx} y={cy[c.component] - 14} width={cw} height={28} className="g-cbox" strokeDasharray={c.direct ? undefined : "4 3"} />
            <rect x={cx} y={cy[c.component] - 14} width={7} height={28} fill={lvl(c.level)} />
            <text x={cx + 16} y={cy[c.component] + 4} className="g-t g-b">{cut(c.component, 14)}</text>
            <text x={cx + cw - 8} y={cy[c.component] + 4} textAnchor="end" className="g-t mono">{c.level.toUpperCase().slice(0, 4)} {c.score}</text>
          </g>
        ))}
        {ts.map((t, i) => <g key={t.test_id}><rect x={tx} y={y(i, ts.length) - 11} width={tw} height={22} className={`g-node ${t.comp && picked === t.comp ? "hl" : ""}`} /><text x={tx + 8} y={y(i, ts.length) + 4} className="g-t">{cut(t.name, 38)}</text><title>{t.name}</title></g>)}
      </svg>
      <p className="muted graph-note">Edges come from component file globs and the plan's stated reason. {tests.length > ts.length ? `Showing ${ts.length} of ${tests.length} selected tests; the register below lists all.` : ""} Select a component to trace it.</p>
    </div>
  );
}
