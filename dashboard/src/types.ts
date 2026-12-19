export interface ForecastPoint {
  horizon_hours: number;
  target_time_utc: string;
  target_time_ist: string;
  q10: number;
  q50: number;
  q90: number;
  aqi_category: string;
  aqi_color: string;
}

export interface StationForecast {
  location_id: number;
  name: string;
  city: string;
  state: string;
  latitude: number;
  longitude: number;
  current_pm25_ug_m3: number | null;
  current_aqi_category: string | null;
  current_aqi_color: string | null;
  forecast_72h: ForecastPoint[];
}

export interface ForecastPayload {
  disclaimer: string;
  generated_at_utc: string;
  issued_at_utc: string;
  issued_at_ist: string;
  model_candidate: string;
  staleness_check: {
    is_fresh: boolean;
    age_hours: number | null;
    max_staleness_hours: number;
  };
  stations: StationForecast[];
}

export interface ScorecardStationStat {
  n_matched: number;
  mae: number;
  coverage_80: number;
}

export interface ScorecardSeriesPoint {
  location_id: number;
  target_time_utc: string;
  actual_pm25: number;
  q10: number;
  q50: number;
  q90: number;
}

export interface ScorecardPayload {
  available: boolean;
  previous_issued_at_utc?: string;
  n_matched: number;
  overall_mae?: number;
  overall_coverage_80?: number;
  stations: Record<string, ScorecardStationStat>;
  series?: ScorecardSeriesPoint[];
}

export interface FireHotspot {
  lat: number;
  lon: number;
  frp: number;
  acq_utc: string;
}

export interface HotspotsPayload {
  issued_at_utc: string;
  satellite: string;
  lookback_hours: number;
  count: number;
  hotspots: FireHotspot[];
}
