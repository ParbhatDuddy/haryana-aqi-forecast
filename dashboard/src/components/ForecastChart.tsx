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
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
        No forecast horizon points available.
      </div>
    );
  }

  const width = 820;
  const height = 340;
  const padL = 56;
  const padR = 20;
  const padT = 24;
  const padB = 46;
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
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            72-Hour PM2.5 Forecast — {stationName}
          </h2>
          <p className="text-xs text-slate-500">
            Median (q50) with [q10, q90] uncertainty band (ug/m3, IST). Dashed lines = CPCB 60 /
            120 / 250 breakpoints.
          </p>
        </div>
        {activePoint && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs">
            <span className="font-semibold">+{activePoint.horizon_hours}h</span>{" "}
            <span className="text-slate-600">
              ({activePoint.target_time_ist.slice(5, 16).replace("T", " ")} IST)
            </span>
            : <span className="font-bold text-blue-700">{activePoint.q50.toFixed(1)}</span>{" "}
            <span className="text-slate-500">
              [{activePoint.q10.toFixed(1)} - {activePoint.q90.toFixed(1)}] ug/m3
            </span>{" "}
            <span
              className="ml-1 inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold text-slate-900"
              style={{ backgroundColor: activePoint.aqi_color }}
            >
              {activePoint.aqi_category}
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
        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const val = maxY * frac;
          const y = sy(val);
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={padL + plotW} y2={y} stroke="#e2e8f0" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#64748b">
                {val.toFixed(0)}
              </text>
            </g>
          );
        })}

        {[60, 120, 250].map((bp) =>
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
                {bp}
              </text>
            </g>
          ) : null
        )}

        <polygon
          fill="#93c5fd"
          opacity="0.38"
          points={[...bandUpper, ...bandLower].join(" ")}
        />
        <polyline fill="none" stroke="#1d4ed8" strokeWidth="2.5" points={medianLine} />

        {points.map((p, i) => {
          if (i % 12 !== 0 && i !== points.length - 1) return null;
          const x = sx(i);
          return (
            <text
              key={p.horizon_hours}
              x={x}
              y={padT + plotH + 20}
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
              stroke="#1e40af"
              strokeDasharray="3,3"
            />
            <circle
              cx={sx(hoverIdx)}
              cy={sy(points[hoverIdx].q50)}
              r="4.5"
              fill="#1d4ed8"
              stroke="#ffffff"
              strokeWidth="1.5"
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
              onMouseLeave={() => setHoverIdx(null)}
            />
          );
        })}
      </svg>
    </div>
  );
}
