export function MethodologyView() {
  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-700 shadow-sm">
      <div>
        <h2 className="text-lg font-bold text-slate-900">Methodology &amp; Data Attribution</h2>
        <p className="mt-1">
          This dashboard is an informational portfolio project forecasting hourly PM2.5 (1h to 72h)
          with quantile uncertainty intervals ([q10, q90]) across 7 CPCB monitors in Haryana,
          Chandigarh, and Delhi-NCR.
        </p>
      </div>

      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
        <strong>Disclaimer:</strong> NOT an official AQI source or health advisory. Hourly PM2.5
        categories use Indian CPCB National AQI 24-hour breakpoints strictly as indicative labels.
        Consult CPCB or SAFAR for official guidance.
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <h3 className="font-semibold text-slate-900">Model &amp; Validation</h3>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-xs">
            <li>Shared multi-station, multi-horizon LightGBM quantile regressors (q10, q50, q90).</li>
            <li>
              Features (`exp_a_core_research`): PM2.5 lags (0h-168h), rolling stats, IST calendar,
              spatial neighbor stations (including supporting AirNow 8118), and NASA FIRMS
              VIIRS_NOAA20 radial/upwind fire counts &amp; FRP.
            </li>
            <li>
              Evaluated with expanding-window chronological CV + 72h purge/embargo and an untouched
              Oct-Dec 2026 holdout (MAE 36.70 vs Persistence 43.66 ug/m3; +15.9% overall skill).
            </li>
          </ul>
        </div>
        <div>
          <h3 className="font-semibold text-slate-900">Known Limitations</h3>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-xs">
            <li>Persistence beats the shared model at h=1h (17.03 vs 19.02 ug/m3).</li>
            <li>
              Raw quantile intervals achieve ~67% coverage on severe post-monsoon spikes instead of
              80% during sudden nocturnal Diwali/stubble plumes.
            </li>
            <li>
              Karnal (10910), Jind (6963), and Ballabgarh (6972) have ~1.2 years of history;
              telemetry delays of 1h-2h reduce skill from +15.9% to +7.5% / +5.8%.
            </li>
          </ul>
        </div>
      </div>

      <div>
        <h3 className="font-semibold text-slate-900">Data Sources &amp; Attribution</h3>
        <ul className="mt-1 list-disc space-y-1 pl-5 text-xs">
          <li>Ground PM2.5: OpenAQ v3 API (underlying providers: CPCB, IMD, DPCC, HSPCB, CPCC, AirNow).</li>
          <li>Satellite Fire Detections: NASA FIRMS VIIRS_NOAA20 (SP archive &amp; NRT).</li>
          <li>Meteorology &amp; External Baseline: Open-Meteo (ERA5 Archive &amp; CAMS Air Quality).</li>
          <li>Map Tiles: OpenStreetMap contributors via Leaflet.</li>
        </ul>
      </div>
    </div>
  );
}
