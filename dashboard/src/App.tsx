import { useEffect, useState } from "react";
import { ForecastChart } from "./components/ForecastChart";
import { MethodologyView } from "./components/MethodologyView";
import { ScorecardPanel } from "./components/ScorecardPanel";
import { StationMap } from "./components/StationMap";
import type { ForecastPayload, HotspotsPayload, ScorecardPayload } from "./types";

const DATA_BASE = (import.meta.env.VITE_DATA_BASE_URL as string | undefined) ?? "./data";

async function fetchJsonWithFallback<T>(primaryUrl: string, fallbackUrl: string): Promise<{ data: T; usedFallback: boolean }> {
  try {
    const res = await fetch(primaryUrl);
    if (res.ok) {
      return { data: (await res.json()) as T, usedFallback: false };
    }
  } catch {
    // Fallback to bundled snapshot below
  }
  const fb = await fetch(fallbackUrl);
  if (!fb.ok) {
    throw new Error(`Failed to load ${primaryUrl} and fallback (${fb.status})`);
  }
  return { data: (await fb.json()) as T, usedFallback: true };
}

export function App() {
  const [forecast, setForecast] = useState<ForecastPayload | null>(null);
  const [scorecard, setScorecard] = useState<ScorecardPayload | null>(null);
  const [hotspots, setHotspots] = useState<HotspotsPayload | null>(null);
  const [selectedId, setSelectedId] = useState<number>(10921);
  const [tab, setTab] = useState<"dashboard" | "methodology">("dashboard");
  const [usedFallback, setUsedFallback] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const base = DATA_BASE.replace(/\/+$/, "");
    Promise.all([
      fetchJsonWithFallback<ForecastPayload>(
        `${base}/forecast_latest.json`,
        "./data/forecast_latest.json"
      ),
      fetchJsonWithFallback<ScorecardPayload>(`${base}/scorecard.json`, "./data/scorecard.json").catch(
        () => null
      ),
      fetchJsonWithFallback<HotspotsPayload>(
        `${base}/fire_hotspots.json`,
        "./data/fire_hotspots.json"
      ).catch(() => null),
    ])
      .then(([fcRes, scRes, hsRes]) => {
        setForecast(fcRes.data);
        setUsedFallback(fcRes.usedFallback);
        setScorecard(scRes?.data ?? null);
        setHotspots(hsRes?.data ?? null);
        if (
          fcRes.data.stations.length > 0 &&
          !fcRes.data.stations.some((s) => s.location_id === selectedId)
        ) {
          setSelectedId(fcRes.data.stations[0].location_id);
        }
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Failed to load forecast data");
      });
  }, []);

  const selectedStation =
    forecast?.stations.find((s) => s.location_id === selectedId) ?? forecast?.stations[0] ?? null;

  const fc24 = selectedStation?.forecast_72h.find((p) => p.horizon_hours === 24);
  const fc72 = selectedStation?.forecast_72h.find((p) => p.horizon_hours === 72);
  const peak72 =
    selectedStation && selectedStation.forecast_72h.length > 0
      ? selectedStation.forecast_72h.reduce((a, b) => (b.q50 > a.q50 ? b : a))
      : null;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <div className="border-b border-amber-300/80 bg-amber-50 px-4 py-2 text-center text-xs font-medium text-amber-950">
        {forecast?.disclaimer ??
          "Informational portfolio forecast only — NOT an official AQI source or health advisory."}
      </div>

      <header className="bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white shadow-md">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-5">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Haryana · Chandigarh · Delhi-NCR
            </div>
            <h1 className="mt-1.5 text-xl font-bold tracking-tight sm:text-2xl">
              Hourly PM2.5 Air Quality Forecast
            </h1>
            <p className="mt-0.5 text-xs text-slate-300">
              {forecast
                ? `Issued: ${forecast.issued_at_ist} (${forecast.issued_at_utc}) · Model: ${forecast.model_candidate}`
                : "Loading latest forecast metadata..."}
            </p>
          </div>
          <nav className="flex gap-2" aria-label="Dashboard sections">
            <button
              type="button"
              onClick={() => setTab("dashboard")}
              className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                tab === "dashboard"
                  ? "bg-indigo-500 text-white shadow-sm"
                  : "bg-white/10 text-slate-200 hover:bg-white/20"
              }`}
            >
              Forecast &amp; Map
            </button>
            <button
              type="button"
              onClick={() => setTab("methodology")}
              className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                tab === "methodology"
                  ? "bg-indigo-500 text-white shadow-sm"
                  : "bg-white/10 text-slate-200 hover:bg-white/20"
              }`}
            >
              Methodology &amp; Limits
            </button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-5 px-4 py-6">
        {usedFallback && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-900">
            Showing bundled baseline snapshot (`data/published`) because the live `data` branch is
            still syncing its first run.
          </div>
        )}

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
              <section className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Monitoring Stations ({forecast.stations.length} CPCB Core Targets)
                  </div>
                  <select
                    id="station-select"
                    aria-label="Select Monitoring Station"
                    value={selectedStation.location_id}
                    onChange={(e) => setSelectedId(Number(e.target.value))}
                    className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none sm:hidden"
                  >
                    {forecast.stations.map((st) => (
                      <option key={st.location_id} value={st.location_id}>
                        {st.city} — {st.name} ({st.location_id})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="mt-2.5 hidden flex-wrap gap-2 sm:flex">
                  {forecast.stations.map((st) => {
                    const active = st.location_id === selectedStation.location_id;
                    return (
                      <button
                        key={st.location_id}
                        type="button"
                        onClick={() => setSelectedId(st.location_id)}
                        className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                          active
                            ? "border-indigo-600 bg-indigo-50 text-indigo-950 shadow-xs"
                            : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                        }`}
                      >
                        <span
                          className="h-2.5 w-2.5 rounded-full border border-slate-400/50"
                          style={{ backgroundColor: st.current_aqi_color ?? "#94a3b8" }}
                        />
                        <span>{st.city}</span>
                        <span className="text-[10px] font-normal text-slate-500">
                          {st.current_pm25_ug_m3 !== null
                            ? `${st.current_pm25_ug_m3.toFixed(0)} ug/m3`
                            : "N/A"}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Current Observed
                  </div>
                  <div className="mt-1.5 flex items-baseline justify-between gap-2">
                    <span className="text-2xl font-bold text-slate-900">
                      {selectedStation.current_pm25_ug_m3 !== null
                        ? selectedStation.current_pm25_ug_m3.toFixed(1)
                        : "N/A"}
                      <span className="ml-1 text-xs font-normal text-slate-500">ug/m3</span>
                    </span>
                    {selectedStation.current_aqi_category && (
                      <span
                        className="rounded-lg px-2 py-0.5 text-[11px] font-bold text-slate-900"
                        style={{
                          backgroundColor: selectedStation.current_aqi_color ?? "#e2e8f0",
                        }}
                      >
                        {selectedStation.current_aqi_category}
                      </span>
                    )}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    +24h Forecast (q50)
                  </div>
                  <div className="mt-1.5 flex items-baseline justify-between gap-2">
                    <span className="text-2xl font-bold text-indigo-700">
                      {fc24 ? fc24.q50.toFixed(1) : "N/A"}
                      <span className="ml-1 text-xs font-normal text-slate-500">ug/m3</span>
                    </span>
                    {fc24 && (
                      <span className="text-[11px] text-slate-500">
                        [{fc24.q10.toFixed(0)}–{fc24.q90.toFixed(0)}]
                      </span>
                    )}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    +72h Forecast (q50)
                  </div>
                  <div className="mt-1.5 flex items-baseline justify-between gap-2">
                    <span className="text-2xl font-bold text-indigo-700">
                      {fc72 ? fc72.q50.toFixed(1) : "N/A"}
                      <span className="ml-1 text-xs font-normal text-slate-500">ug/m3</span>
                    </span>
                    {fc72 && (
                      <span className="text-[11px] text-slate-500">
                        [{fc72.q10.toFixed(0)}–{fc72.q90.toFixed(0)}]
                      </span>
                    )}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    72h Peak Median
                  </div>
                  <div className="mt-1.5 flex items-baseline justify-between gap-2">
                    <span className="text-2xl font-bold text-slate-900">
                      {peak72 ? peak72.q50.toFixed(1) : "N/A"}
                      <span className="ml-1 text-xs font-normal text-slate-500">ug/m3</span>
                    </span>
                    {peak72 && (
                      <span className="text-[11px] text-slate-500">at +{peak72.horizon_hours}h</span>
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
