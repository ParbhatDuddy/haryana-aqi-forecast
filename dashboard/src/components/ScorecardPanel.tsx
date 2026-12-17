import type { ScorecardPayload, StationForecast } from "../types";

interface ScorecardPanelProps {
  scorecard: ScorecardPayload | null;
  stations: StationForecast[];
}

export function ScorecardPanel({ scorecard, stations }: ScorecardPanelProps) {
  const nameMap = new Map(stations.map((s) => [String(s.location_id), `${s.city} (${s.location_id})`]));

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-base font-semibold text-slate-900">
        Yesterday&apos;s Forecast vs Actual Scorecard
      </h2>
      {!scorecard || !scorecard.available ? (
        <p className="mt-2 text-sm text-slate-600">
          No matched prior-day forecast observations yet. Once the daily workflow runs across
          consecutive days, realized MAE and 80% interval coverage appear here automatically.
        </p>
      ) : (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-3 gap-3 text-center">
            <div className="rounded-lg bg-slate-50 p-2.5">
              <div className="text-xs text-slate-500">Matched Hours</div>
              <div className="text-lg font-bold text-slate-900">{scorecard.n_matched}</div>
            </div>
            <div className="rounded-lg bg-slate-50 p-2.5">
              <div className="text-xs text-slate-500">Overall MAE</div>
              <div className="text-lg font-bold text-blue-700">
                {scorecard.overall_mae?.toFixed(1) ?? "N/A"} ug/m3
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 p-2.5">
              <div className="text-xs text-slate-500">80% Coverage</div>
              <div className="text-lg font-bold text-emerald-700">
                {scorecard.overall_coverage_80 !== undefined
                  ? `${(scorecard.overall_coverage_80 * 100).toFixed(1)}%`
                  : "N/A"}
              </div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-1.5 pr-3">Station</th>
                  <th className="py-1.5 pr-3 text-right">Matched h</th>
                  <th className="py-1.5 pr-3 text-right">MAE (ug/m3)</th>
                  <th className="py-1.5 text-right">80% Cov</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(scorecard.stations).map(([lid, st]) => (
                  <tr key={lid} className="border-b border-slate-100">
                    <td className="py-1.5 pr-3 font-medium text-slate-800">
                      {nameMap.get(lid) ?? lid}
                    </td>
                    <td className="py-1.5 pr-3 text-right">{st.n_matched}</td>
                    <td className="py-1.5 pr-3 text-right">{st.mae.toFixed(1)}</td>
                    <td className="py-1.5 text-right">{(st.coverage_80 * 100).toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
