/** QA Atlas mark: a survey square, a triangulated network, one orange node = the signal being located. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" role="img" aria-label="QA Atlas" fill="none">
      <rect x="1.5" y="1.5" width="29" height="29" stroke="currentColor" strokeWidth="1.5" />
      <path d="M7 24 L16 8 L25 22 M7 24 L25 22" stroke="currentColor" strokeWidth="1.25" />
      <path d="M16 8 V24" stroke="currentColor" strokeWidth="1" strokeDasharray="2 2" opacity=".6" />
      <circle cx="7" cy="24" r="2" fill="currentColor" />
      <circle cx="25" cy="22" r="2" fill="currentColor" />
      <circle cx="16" cy="8" r="3.2" fill="var(--accent)" />
      <circle cx="16" cy="8" r="6" stroke="var(--accent)" strokeWidth="1" opacity=".55" />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span>
      <span className="wm">QA<i>/</i>ATLAS</span>
      <small>Quality instrument</small>
    </span>
  );
}

/** Decorative contour + node map for the sign-in screen. */
export function SurveyMap() {
  return (
    <svg className="map" viewBox="0 0 400 400" fill="none" aria-hidden="true">
      {[190, 150, 112, 76, 44].map((r, i) => (
        <ellipse key={r} cx="210" cy="200" rx={r * 1.15} ry={r * 0.82} stroke="#fff" strokeOpacity={0.1 + i * 0.03} transform={`rotate(${-14 + i * 5} 210 200)`} />
      ))}
      <path d="M96 292 L210 112 L318 256 L96 292 M210 112 L210 290" stroke="#fff" strokeOpacity=".5" strokeWidth="1" />
      <circle cx="96" cy="292" r="4" fill="#fff" /><circle cx="318" cy="256" r="4" fill="#fff" />
      <circle cx="210" cy="112" r="7" fill="var(--accent)" /><circle cx="210" cy="112" r="16" stroke="var(--accent)" strokeOpacity=".6" />
      <text x="224" y="108" fill="#fff" fillOpacity=".7" fontFamily="Schibsted Grotesk" fontSize="9" letterSpacing="1.5">SIGNAL</text>
    </svg>
  );
}
