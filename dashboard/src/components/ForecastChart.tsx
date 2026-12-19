import { useState } from "react";
import type { ForecastPoint } from "../types";

interface ForecastChartProps {
  points: ForecastPoint[];
  stationName: string;
}

export function ForecastChart({ points, stationName }: ForecastChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (points.length === 0) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-500 shadow-sm">
        No forecast horizon points available.
      </div>
    );
  }

  const width = 860;
  const height = 360;
  const padL = 54;
  const padR = 24;
  const padT = 26;
  const padB = 44;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const maxY = Math.max(...points.map((p) => p.q90), 120) * 1.12;
  const n = Math.max(points.length - 1, 1);

  const sx = (i: number) => padL + (i / n) * plotW;
  const sy = (v: number) => padT + plotH - (Math.max(0, v) / maxY) * plotH;

  const bandUpper = points.map((p, i) => `${sx(i).toFixed(1)},${sy(p.q90).toFixed(1)}`);
  const bandLower = [...points]
    .reverse()
    .map((p, revI) => `${sx(points.length - 1 - revI).toFixed(1)},${sy(p.q10).toFixed(1)}`);
  const medianLine = points
    .map((p, i) => `${sx(i).toFixed(1)},${sy(p.q50).toFixed(1)}`)
    .join(" ");

  const activePoint = hoverIdx !== null ? points[hoverIdx] : null;

  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold tracking-tight text-slate-900">
            72-Hour PM2.5 Forecast — {stationName}
          </h2>
          <p className="text-xs text-slate-500">
            Median (q50) with [q10, q90] uncertainty band (ug/m3, IST). Dashed lines = CPCB
            breakpoints (60 Moderate, 120 Poor, 250 Severe).
          </p>
        </div>
        {activePoint ? (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-indigo-100 bg-indigo-50/70 px-3 py-1.5 text-xs">
            <span className="font-bold text-indigo-900">+{activePoint.horizon_hours}h</span>
            <span className="text-slate-600">
              {activePoint.target_time_ist.slice(5, 16).replace("T", " ")} IST
            </span>
            <span className="font-bold text-indigo-700">{activePoint.q50.toFixed(1)} ug/m3</span>
            <span className="text-slate-500">
              [{activePoint.q10.toFixed(1)} – {activePoint.q90.toFixed(1)}]
            </span>
            <span
              className="rounded-md px-2 py-0.5 text-[10px] font-bold text-slate-900 shadow-xs"
              style={{ backgroundColor: activePoint.aqi_color }}
            >
              {activePoint.aqi_category}
            </span>
          </div>
        ) : (
          <div className="flex items-center gap-3 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" />
              Median (q50)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-4 rounded-xs bg-indigo-200" />
              [q10, q90] Band
            </span>
          </div>
        )}
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full select-none"
        role="img"
        aria-label={`72-hour PM2.5 forecast chart for ${stationName}`}
      >
        <defs>
          <linearGradient id="bandGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#6366f1" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#6366f1" stopOpacity="0.08" />
          </linearGradient>
        </defs>

        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const val = maxY * frac;
          const y = sy(val);
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={padL + plotW} y2={y} stroke="#f1f5f9" strokeWidth="1.2" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#64748b">
                {val.toFixed(0)}
              </text>
            </g>
          );
        })}

        {[
          { bp: 60, lbl: "60 Moderate" },
          { bp: 120, lbl: "120 Poor" },
          { bp: 250, lbl: "250 Severe" },
        ].map(({ bp, lbl }) =>
          bp <= maxY ? (
            <g key={bp}>
              <line
                x1={padL}
                y1={sy(bp)}
                x2={padL + plotW}
                y2={sy(bp)}
                stroke="#cbd5e1"
                strokeDasharray="5,4"
              />
              <text x={padL + plotW - 4} y={sy(bp) - 4} textAnchor="end" fontSize="10" fill="#64748b">
                {lbl}
              </text>
            </g>
          ) : null
        )}

        <polygon fill="url(#bandGrad)" points={[...bandUpper, ...bandLower].join(" ")} />
        <polyline
          fill="none"
          stroke="#4f46e5"
          strokeWidth="2.6"
          strokeLinejoin="round"
          strokeLinecap="round"
          points={medianLine}
        />

        {points.map((p, i) => {
          if (i % 12 !== 0 && i !== points.length - 1) return null;
          const x = sx(i);
          return (
            <text
              key={p.horizon_hours}
              x={x}
              y={padT + plotH + 22}
              textAnchor="middle"
              fontSize="11"
              fill="#475569"
            >
              +{p.horizon_hours}h
            </text>
          );
        })}

        {hoverIdx !== null && (
          <g>
            <line
              x1={sx(hoverIdx)}
              y1={padT}
              x2={sx(hoverIdx)}
              y2={padT + plotH}
              stroke="#4338ca"
              strokeDasharray="3,3"
            />
            <circle
              cx={sx(hoverIdx)}
              cy={sy(points[hoverIdx].q50)}
              r="5"
              fill="#4f46e5"
              stroke="#ffffff"
              strokeWidth="2"
            />
          </g>
        )}

        {points.map((p, i) => {
          const bw = plotW / points.length;
          return (
            <rect
              key={p.horizon_hours}
              x={sx(i) - bw / 2}
              y={padT}
              width={bw}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
              onTouchStart={() => setHoverIdx(i)}
              onMouseLeave={() => setHoverIdx(null)}
            />
          );
        })}
      </svg>

      <div className="mt-4 border-t border-slate-100 pt-3">
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Key Horizon Milestones (IST)
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          {[1, 6, 12, 24, 48, 72]
            .map((h) => points.find((p) => p.horizon_hours === h))
            .filter((p): p is ForecastPoint => Boolean(p))
            .map((pt) => (
              <div
                key={pt.horizon_hours}
                className="rounded-xl border border-slate-100 bg-slate-50/70 p-2.5 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800">+{pt.horizon_hours}h</span>
                  <span className="text-[10px] text-slate-500">
                    {pt.target_time_ist.slice(11, 16)} IST
                  </span>
                </div>
                <div className="mt-1 text-sm font-bold text-indigo-700">
                  {pt.q50.toFixed(1)}{" "}
                  <span className="text-[10px] font-normal text-slate-500">ug/m3</span>
                </div>
                <div className="text-[10px] text-slate-500">
                  [{pt.q10.toFixed(0)}–{pt.q90.toFixed(0)}]
                </div>
                <div className="mt-1.5">
                  <span
                    className="inline-block rounded-md px-1.5 py-0.5 text-[10px] font-semibold text-slate-900"
                    style={{ backgroundColor: pt.aqi_color }}
                  >
                    {pt.aqi_category}
                  </span>
                </div>
              </div>
            ))}
        </div>
      </div>
    </div>
  );
}
