import L from "leaflet";
import { useEffect, useRef } from "react";
import type { FireHotspot, StationForecast } from "../types";

interface StationMapProps {
  stations: StationForecast[];
  hotspots: FireHotspot[];
  issuedAtUtc?: string;
  selectedId: number;
  onSelectStation: (locationId: number) => void;
}

export function StationMap({
  stations,
  hotspots,
  issuedAtUtc,
  selectedId,
  onSelectStation,
}: StationMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [29.1, 76.95],
      zoom: 7,
      scrollWheelZoom: false,
    });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layerRef.current;
    if (!group) return;
    group.clearLayers();

    for (const hs of hotspots) {
      const r = Math.min(8, Math.max(2.5, Math.sqrt(Math.max(hs.frp, 1)) * 0.8));
      L.circleMarker([hs.lat, hs.lon], {
        radius: r,
        color: "#ea580c",
        fillColor: "#f97316",
        fillOpacity: 0.65,
        weight: 1,
      })
        .bindTooltip(`FIRMS N20 Fire: ${hs.frp.toFixed(1)} MW (${hs.acq_utc})`)
        .addTo(group);
    }

    for (const st of stations) {
      const isSelected = st.location_id === selectedId;
      const col = st.current_aqi_color ?? "#64748b";
      const marker = L.circleMarker([st.latitude, st.longitude], {
        radius: isSelected ? 11 : 8,
        color: isSelected ? "#0f172a" : "#334155",
        weight: isSelected ? 3 : 1.5,
        fillColor: col,
        fillOpacity: 0.92,
      });
      const valText =
        st.current_pm25_ug_m3 !== null ? `${st.current_pm25_ug_m3.toFixed(1)} ug/m3` : "N/A";
      marker.bindTooltip(`${st.city} (${st.location_id}): ${valText}`);
      marker.on("click", () => onSelectStation(st.location_id));
      marker.addTo(group);
    }
  }, [stations, hotspots, selectedId, onSelectStation]);

  const totalFrp = hotspots.reduce((sum, h) => sum + h.frp, 0);
  const maxFrp = hotspots.reduce((mx, h) => (h.frp > mx ? h.frp : mx), 0);
  const cutoff24Ms = issuedAtUtc ? Date.parse(issuedAtUtc) - 24 * 3600 * 1000 : null;
  const last24hCount =
    cutoff24Ms !== null
      ? hotspots.filter((h) => Date.parse(h.acq_utc) >= cutoff24Ms).length
      : null;

  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm sm:p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-bold tracking-tight text-slate-900">
            Monitoring Stations &amp; NASA FIRMS N20 Fire Hotspots
          </h2>
          <p className="text-xs text-slate-500">
            Click any station marker to switch forecast. Orange circles = last 72h VIIRS_NOAA20
            active-fire detections.
          </p>
        </div>
      </div>

      <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="rounded-xl bg-slate-50 px-3 py-2">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
            72h Hotspots
          </div>
          <div className="text-sm font-bold text-slate-900">{hotspots.length}</div>
        </div>
        <div className="rounded-xl bg-slate-50 px-3 py-2">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
            Last 24h Fires
          </div>
          <div className="text-sm font-bold text-orange-600">
            {last24hCount !== null ? last24hCount : "N/A"}
          </div>
        </div>
        <div className="rounded-xl bg-slate-50 px-3 py-2">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
            Total Fire Power
          </div>
          <div className="text-sm font-bold text-slate-900">{totalFrp.toFixed(0)} MW</div>
        </div>
        <div className="rounded-xl bg-slate-50 px-3 py-2">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
            Peak Fire FRP
          </div>
          <div className="text-sm font-bold text-slate-900">{maxFrp.toFixed(1)} MW</div>
        </div>
      </div>

      <div
        ref={containerRef}
        className="h-72 w-full rounded-xl border border-slate-200 sm:h-80"
        aria-label="Map of CPCB stations and NASA FIRMS fire hotspots"
      />
    </div>
  );
}
