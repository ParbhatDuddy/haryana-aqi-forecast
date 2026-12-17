import L from "leaflet";
import { useEffect, useRef } from "react";
import type { FireHotspot, StationForecast } from "../types";

interface StationMapProps {
  stations: StationForecast[];
  hotspots: FireHotspot[];
  selectedId: number;
  onSelectStation: (locationId: number) => void;
}

export function StationMap({
  stations,
  hotspots,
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

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Stations &amp; Recent NASA FIRMS N20 Hotspots
          </h2>
          <p className="text-xs text-slate-500">
            Click a station marker to switch forecast. Orange dots = last 72h VIIRS_NOAA20 fire
            detections ({hotspots.length}).
          </p>
        </div>
      </div>
      <div
        ref={containerRef}
        className="h-72 w-full rounded-lg border border-slate-200 sm:h-80"
        aria-label="Map of CPCB stations and NASA FIRMS fire hotspots"
      />
    </div>
  );
}
