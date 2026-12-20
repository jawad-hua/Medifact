"use client";

export function LineChart({
  points,
  unit,
  height = 220,
}: {
  points: { label: string; value: number | null; flag?: string | null }[];
  unit?: string | null;
  height?: number;
}) {
  const numeric = points.filter((p): p is { label: string; value: number; flag?: string | null } => p.value !== null);
  if (numeric.length === 0) {
    return <p className="py-6 text-center text-xs text-slate-500">No numeric values to plot.</p>;
  }
  const W = 640;
  const H = height;
  const pad = { top: 18, right: 24, bottom: 42, left: 48 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;
  const values = numeric.map((p) => p.value);
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) {
    min = min - Math.max(Math.abs(min) * 0.1, 1);
    max = max + Math.max(Math.abs(max) * 0.1, 1);
  }
  const span = max - min;
  min -= span * 0.12;
  max += span * 0.12;
  const xFor = (i: number) => pad.left + (numeric.length === 1 ? innerW / 2 : (innerW * i) / (numeric.length - 1));
  const yFor = (v: number) => pad.top + innerH - ((v - min) / (max - min)) * innerH;
  const line = numeric.map((p, i) => `${i === 0 ? "M" : "L"} ${xFor(i).toFixed(1)} ${yFor(p.value).toFixed(1)}`).join(" ");
  const area = `${line} L ${xFor(numeric.length - 1).toFixed(1)} ${(pad.top + innerH).toFixed(1)} L ${xFor(0).toFixed(1)} ${
    pad.top + innerH
  } Z`;
  const gridLines = [0, 0.25, 0.5, 0.75, 1];
  const flagColor = (flag?: string | null) => {
    const f = (flag || "").toLowerCase();
    if (["high", "low", "abnormal", "positive", "reactive"].includes(f)) return "#e11d48";
    if (["normal", "negative", "non-reactive"].includes(f)) return "#059669";
    return "#0F766E";
  };
  return (
    <div className="w-full overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable chart">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[420px]" role="img"
        aria-label={`Trend chart: ${numeric.length} value${numeric.length === 1 ? "" : "s"}${unit ? ` in ${unit}` : ""}, from ${numeric[0].value} (${numeric[0].label}) to ${numeric[numeric.length - 1].value} (${numeric[numeric.length - 1].label}).`}
      >
        {gridLines.map((g) => {
          const y = pad.top + innerH - innerH * g;
          const v = min + (max - min) * g;
          return (
            <g key={g}>
              <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#e2e8f0" strokeDasharray="3 3" />
              <text x={pad.left - 8} y={y + 3} textAnchor="end" fontSize="10" fill="#64748b">
                {Number(v.toFixed(2))}
              </text>
            </g>
          );
        })}
        <path d={area} fill="#0F766E" opacity="0.08" />
        <path d={line} fill="none" stroke="#0F766E" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {numeric.map((p, i) => (
          <g key={`${p.label}-${i}`}>
            <circle cx={xFor(i)} cy={yFor(p.value)} r="4" fill={flagColor(p.flag)} stroke="#fff" strokeWidth="1.5" />
            <text x={xFor(i)} y={yFor(p.value) - 9} textAnchor="middle" fontSize="10" fill="#0B2545" fontWeight="600">
              {p.value}
            </text>
            {(numeric.length <= 6 || i === 0 || i === numeric.length - 1) && (
              <text
                x={xFor(i)}
                y={H - 14}
                textAnchor={numeric.length > 1 && i === 0 ? "start" : numeric.length > 1 && i === numeric.length - 1 ? "end" : "middle"}
                fontSize="10"
                fill="#64748b"
              >
                {p.label}
              </text>
            )}
          </g>
        ))}
        {unit && (
          <text x={pad.left} y={12} fontSize="10" fill="#64748b">
            Unit: {unit}
          </text>
        )}
      </svg>
    </div>
  );
}

export function BarChart({
  bars,
  unit,
  height = 220,
  color = "#0F766E",
}: {
  bars: { label: string; value: number | null; secondary?: string }[];
  unit?: string | null;
  height?: number;
  color?: string;
}) {
  const W = 640;
  const H = height;
  const pad = { top: 18, right: 16, bottom: 46, left: 44 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;
  const maxVal = Math.max(1, ...bars.map((b) => b.value ?? 0));
  const slot = innerW / Math.max(bars.length, 1);
  const barW = Math.max(6, Math.min(34, slot * 0.62));
  const gridLines = [0, 0.25, 0.5, 0.75, 1];
  const labelEvery = bars.length > 16 ? Math.ceil(bars.length / 8) : bars.length > 10 ? 2 : 1;
  return (
    <div className="w-full overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable chart">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[420px]" role="img"
        aria-label={`Bar chart: ${bars.filter((b) => b.value !== null).map((b) => `${b.label} ${b.value}${unit ? ` ${unit}` : ""}`).slice(0, 12).join(", ")}.`}
      >
        {gridLines.map((g) => {
          const y = pad.top + innerH - innerH * g;
          return (
            <g key={g}>
              <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#e2e8f0" strokeDasharray="3 3" />
              <text x={pad.left - 6} y={y + 3} textAnchor="end" fontSize="10" fill="#64748b">
                {Number((maxVal * g).toFixed(1))}
              </text>
            </g>
          );
        })}
        {bars.map((b, i) => {
          const v = b.value ?? 0;
          const h = (v / maxVal) * innerH;
          const x = pad.left + slot * i + (slot - barW) / 2;
          const y = pad.top + innerH - h;
          return (
            <g key={`${b.label}-${i}`}>
              {v > 0 && <rect x={x} y={y} width={barW} height={Math.max(h, 1)} rx="3" fill={color} opacity="0.85" />}
              {v > 0 && (
                <text x={x + barW / 2} y={y - 4} textAnchor="middle" fontSize="9" fill="#0B2545">
                  {b.secondary ?? v}
                </text>
              )}
              {(i % labelEvery === 0 || i === bars.length - 1) && (
                <text
                  x={pad.left + slot * i + slot / 2}
                  y={H - 24}
                  textAnchor="middle"
                  fontSize="9"
                  fill="#64748b"
                  transform={bars.length > 10 ? `rotate(-35 ${pad.left + slot * i + slot / 2} ${H - 24})` : undefined}
                >
                  {b.label}
                </text>
              )}
            </g>
          );
        })}
        {unit && (
          <text x={pad.left} y={12} fontSize="10" fill="#64748b">
            Unit: {unit}
          </text>
        )}
      </svg>
    </div>
  );
}
