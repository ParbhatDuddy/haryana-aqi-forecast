import type { ScorecardPayload, StationForecast } from "../types";

interface ScorecardPanelProps {
  scorecard: ScorecardPayload | null;
  stations: StationForecast[];
  selectedId: number;
}

export function ScorecardPanel({ scorecard, stations, selectedId }: ScorecardPanelProps) {
  const nameMap = new Map(stations.map((s) => [String(s.location_id), `${s.city} (${s.location_id})`]));
  const selectedSeries = (scorecard?.series ?? [])
    .filter((pt) => pt.location_id === selectedId)
    .slice(-6);

  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-bold tracking-tight text-slate-900">
          Yesterday&apos;s Forecast vs Actual Scorecard
        </h2>
        {scorecard?.previous_issued_at_utc && (
          <span className="text-[11px] text-slate-500">
            Prior issue: {scorecard.previous_issued_at_utc}
          </span>
        )}
      </div>
      {!scorecard || !scorecard.available ? (
        <p className="mt-2 text-sm text-slate-600">
          No matched prior-day forecast observations yet. Once the daily workflow runs across
          consecutive days, realized MAE and 80% interval coverage appear here automatically.
        </p>
      ) : (
        <div className="mt-3 space-y-3">
          {scorecard.n_matched < 336 && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
              Early sample ({scorecard.n_matched} matched station-hours). Interpret short-window
              scores cautiously until 14+ days accumulate.
            </div>
          )}

          <div className="grid grid-cols-3 gap-2.5 text-center">
            <div className="rounded-xl bg-slate-50 p-2.5">
              <div className="text-[11px] font-medium text-slate-500">Matched Hours</div>
              <div className="text-lg font-bold text-slate-900">{scorecard.n_matched}</div>
            </div>
            <div className="rounded-xl bg-slate-50 p-2.5">
              <div className="text-[11px] font-medium text-slate-500">Overall MAE</div>
              <div className="text-lg font-bold text-indigo-700">
                {scorecard.overall_mae?.toFixed(1) ?? "N/A"} ug/m3
              </div>
            </div>
            <div className="rounded-xl bg-slate-50 p-2.5">
              <div className="text-[11px] font-medium text-slate-500">80% Coverage</div>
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
                  <th className="py-1.5 pr-3 text-right">Matched Hours</th>
                  <th className="py-1.5 pr-3 text-right">MAE (ug/m3)</th>
                  <th className="py-1.5 text-right">80% Coverage</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(scorecard.stations).map(([lid, st]) => (
                  <tr
                    key={lid}
                    className={`border-b border-slate-100 ${
                      Number(lid) === selectedId ? "bg-indigo-50/50" : ""
                    }`}
                  >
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

          {selectedSeries.length > 0 && (
            <div className="border-t border-slate-100 pt-2.5">
              <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Recent Matched Hours — {nameMap.get(String(selectedId)) ?? selectedId}
              </div>
              <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
                {selectedSeries.map((pt) => {
                  const covered = pt.actual_pm25 >= pt.q10 && pt.actual_pm25 <= pt.q90;
                  return (
                    <div
                      key={pt.target_time_utc}
                      className="rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-1.5 text-[11px]"
                    >
                      <div className="flex items-center justify-between text-slate-500">
                        <span>{pt.target_time_utc.slice(5, 16).replace("T", " ")}Z</span>
                        <span
                          className={`font-semibold ${
                            covered ? "text-emerald-700" : "text-amber-700"
                          }`}
                        >
                          {covered ? "In band" : "Outside"}
                        </span>
                      </div>
                      <div className="mt-0.5 font-semibold text-slate-800">
                        Obs {pt.actual_pm25.toFixed(1)} vs Pred {pt.q50.toFixed(1)}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
