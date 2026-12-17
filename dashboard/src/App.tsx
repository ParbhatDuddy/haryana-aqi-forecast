import { useEffect, useState } from "react";
import { ForecastChart } from "./components/ForecastChart";
import { MethodologyView } from "./components/MethodologyView";
import { ScorecardPanel } from "./components/ScorecardPanel";
import { StationMap } from "./components/StationMap";
import type { ForecastPayload, HotspotsPayload, ScorecardPayload } from "./types";

const DATA_BASE = (import.meta.env.VITE_DATA_BASE_URL as string | undefined) ?? "./data";

export function App() {
  const [forecast, setForecast] = useState<ForecastPayload | null>(null);
  const [scorecard, setScorecard] = useState<ScorecardPayload | null>(null);
  const [hotspots, setHotspots] = useState<HotspotsPayload | null>(null);
  const [selectedId, setSelectedId] = useState<number>(10921);
  const [tab, setTab] = useState<"dashboard" | "methodology">("dashboard");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const base = DATA_BASE.replace(/\/+$/, "");
    Promise.all([
      fetch(`${base}/forecast_latest.json`).then((r) => {
        if (!r.ok) throw new Error(`Failed to load forecast (${r.status})`);
        return r.json() as Promise<ForecastPayload>;
      }),
      fetch(`${base}/scorecard.json`)
        .then((r) => (r.ok ? (r.json() as Promise<ScorecardPayload>) : null))
        .catch(() => null),
      fetch(`${base}/fire_hotspots.json`)
        .then((r) => (r.ok ? (r.json() as Promise<HotspotsPayload>) : null))
        .catch(() => null),
    ])
      .then(([fc, sc, hs]) => {
        setForecast(fc);
        setScorecard(sc);
        setHotspots(hs);
        if (fc.stations.length > 0 && !fc.stations.some((s) => s.location_id === selectedId)) {
          setSelectedId(fc.stations[0].location_id);
        }
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Failed to load forecast data");
      });
  }, []);

  const selectedStation =
    forecast?.stations.find((s) => s.location_id === selectedId) ?? forecast?.stations[0] ?? null;

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="border-b border-amber-300 bg-amber-100 px-4 py-2 text-center text-xs font-medium text-amber-950">
        {forecast?.disclaimer ??
          "Informational portfolio forecast only — NOT an official AQI source or health advisory."}
      </div>

      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4">
          <div>
            <h1 className="text-xl font-bold text-slate-900">
              Haryana &amp; Delhi-NCR Hourly PM2.5 Forecast
            </h1>
            <p className="text-xs text-slate-500">
              {forecast
                ? `Issued: ${forecast.issued_at_ist} (${forecast.issued_at_utc}) | Model: ${forecast.model_candidate}`
                : "Loading latest forecast metadata..."}
            </p>
          </div>
          <nav className="flex gap-2" aria-label="Dashboard sections">
            <button
              type="button"
              onClick={() => setTab("dashboard")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                tab === "dashboard"
                  ? "bg-blue-700 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Forecast &amp; Map
            </button>
            <button
              type="button"
              onClick={() => setTab("methodology")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                tab === "methodology"
                  ? "bg-blue-700 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Methodology &amp; Limits
            </button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-4 px-4 py-5">
        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
            Error loading published forecast: {error}
          </div>
        )}

        {tab === "methodology" ? (
          <MethodologyView />
        ) : (
          forecast &&
          selectedStation && (
            <>
              <section className="grid gap-4 sm:grid-cols-3">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:col-span-2">
                  <label
                    htmlFor="station-select"
                    className="block text-xs font-semibold uppercase tracking-wide text-slate-500"
                  >
                    Select Monitoring Station
                  </label>
                  <select
                    id="station-select"
                    value={selectedStation.location_id}
                    onChange={(e) => setSelectedId(Number(e.target.value))}
                    className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-900 focus:border-blue-600 focus:outline-none"
                  >
                    {forecast.stations.map((st) => (
                      <option key={st.location_id} value={st.location_id}>
                        {st.city} — {st.name} ({st.location_id})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Latest Observed PM2.5
                  </div>
                  <div className="mt-1 flex items-baseline justify-between gap-2">
                    <span className="text-2xl font-bold text-slate-900">
                      {selectedStation.current_pm25_ug_m3 !== null
                        ? `${selectedStation.current_pm25_ug_m3.toFixed(1)}`
                        : "N/A"}
                      <span className="ml-1 text-xs font-normal text-slate-500">ug/m3</span>
                    </span>
                    {selectedStation.current_aqi_category && (
                      <span
                        className="rounded-md px-2 py-0.5 text-xs font-semibold text-slate-900"
                        style={{
                          backgroundColor: selectedStation.current_aqi_color ?? "#e2e8f0",
                        }}
                      >
                        {selectedStation.current_aqi_category}
                      </span>
                    )}
                  </div>
                </div>
              </section>

              <ForecastChart
                points={selectedStation.forecast_72h}
                stationName={`${selectedStation.city} (${selectedStation.location_id})`}
              />

              <section className="grid gap-4 lg:grid-cols-2">
                <StationMap
                  stations={forecast.stations}
                  hotspots={hotspots?.hotspots ?? []}
                  selectedId={selectedStation.location_id}
                  onSelectStation={setSelectedId}
                />
                <ScorecardPanel scorecard={scorecard} stations={forecast.stations} />
              </section>
            </>
          )
        )}
      </main>
    </div>
  );
}
export default App;
