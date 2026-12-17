# Phase 0 OpenAQ v3 Coverage Discovery Report

- **Generated (UTC):** `2026-12-16 15:00 UTC`
- **Generated (IST):** `2026-12-16 20:30 IST`
- **Target Cities Searched:** 18 (25 km radius each)
- **Unique PM2.5 Stations Discovered:** 141
- **Stations Audited Successfully:** 40 (40 with data, 0 zero-observation)
- **Failed Sensor Audits (API / Transport Errors):** 0
- **Stations Meeting Strict 2y + 2-Stubble-Season Target:** 3

## Recommended Stations (4-8 Target)

| ID | Station | Jurisdiction (State) | Subregion | Tier | Span (yrs) | Usable % | Med/Max Outage (h) | Stubble Seasons | Rationale |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :---: | :--- | :--- |
| 8118 | New Delhi | Delhi (Delhi) | delhi_ncr | reference | 3.00 | 89.0% | 1 / 356 | 2024-OctNov: 87%, 2025-OctNov: 89%, 2026-OctNov: 78% | [Tier 1 Ref >=2y] Best in delhi_ncr (Delhi; 3.00y, 89.0% usable). |
| 301389 | HIMUDA Complex Phase-1, Baddi - HPPCB | Baddi (Himachal Pradesh) | chandigarh_tricity | reference | 1.82 | 88.1% | 2 / 242 | 2025-OctNov: 92%, 2026-OctNov: 86% | [Tier 2 Ref <2y, 2 stubble seasons] Best in chandigarh_tricity (Baddi; 1.82y, 88.1% usable). |
| 10910 | Sector-12, Karnal - HSPCB | Karnal (Haryana) | north_haryana | reference | 1.20 | 89.0% | 1 / 242 | 2025-OctNov: 92%, 2026-OctNov: 86% | [Tier 2 Ref <2y, 2 stubble seasons] Best in north_haryana (Karnal; 1.20y, 89.0% usable). |
| 10921 | NISE Gwal Pahari, Gurugram - IMD | Gurugram (Haryana) | haryana_ncr | reference | 1.82 | 85.5% | 2 / 242 | 2025-OctNov: 91%, 2026-OctNov: 87% | [Tier 2 Ref <2y, 2 stubble seasons] Best in haryana_ncr (Gurugram; 1.82y, 85.5% usable). |
| 6963 | Police Lines, Jind - HSPCB | Jind (Haryana) | central_west_haryana | reference | 1.21 | 82.8% | 1 / 242 | 2025-OctNov: 88%, 2026-OctNov: 81% | [Tier 2 Ref <2y, 2 stubble seasons] Best in central_west_haryana (Jind; 1.21y, 82.8% usable). |
| 6986 | Knowledge Park - V, Greater Noida - UPPCB | Noida (Uttar Pradesh) | delhi_ncr | reference | 1.82 | 90.6% | 1 / 242 | 2025-OctNov: 95%, 2026-OctNov: 85% | [Tier 2 Ref <2y, 2 stubble seasons] Adds Noida (Uttar Pradesh) (1.82y, 90.6% usable). |
| 10919 | Sanjay Nagar, Ghaziabad - UPPCB | Ghaziabad (Uttar Pradesh) | delhi_ncr | reference | 1.82 | 89.1% | 1 / 242 | 2025-OctNov: 95%, 2026-OctNov: 88% | [Tier 2 Ref <2y, 2 stubble seasons] Adds Ghaziabad (Uttar Pradesh) (1.82y, 89.1% usable). |
| 233415 | Sector 22, Chandigarh - CPCC | Chandigarh (Chandigarh) | chandigarh_tricity | reference | 1.82 | 87.6% | 2 / 242 | 2025-OctNov: 92%, 2026-OctNov: 77% | [Tier 2 Ref <2y, 2 stubble seasons] Adds Chandigarh (Chandigarh) (1.82y, 87.6% usable). |

## City-Level Discovery Summary

| City | State | Subregion | Radius (m) | PM2.5 Stations Found | Audited IDs | Failed IDs |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| Ambala | Haryana | north_haryana | 25000 | 1 | 6964 | - |
| Panchkula | Haryana | chandigarh_tricity | 25000 | 4 | 2583, 10914, 233415, 278418 | - |
| Chandigarh | Chandigarh | chandigarh_tricity | 25000 | 5 | 2583, 10914, 233415, 278418, 301389 | - |
| Yamunanagar | Haryana | north_haryana | 25000 | 1 | 6930 | - |
| Kurukshetra | Haryana | north_haryana | 25000 | 1 | 7282 | - |
| Kaithal | Haryana | north_haryana | 25000 | 2 | 6971 | - |
| Karnal | Haryana | north_haryana | 25000 | 1 | 10910 | - |
| Jind | Haryana | central_west_haryana | 25000 | 1 | 6963 | - |
| Hisar | Haryana | central_west_haryana | 25000 | 1 | 6935 | - |
| Sirsa | Haryana | central_west_haryana | 25000 | 1 | 6952 | - |
| Panipat | Haryana | central_west_haryana | 25000 | 1 | 6958 | - |
| Sonipat | Haryana | haryana_ncr | 25000 | 7 | 6951, 10485 | - |
| Rohtak | Haryana | central_west_haryana | 25000 | 3 | 7283 | - |
| Gurugram | Haryana | haryana_ncr | 25000 | 45 | 301, 6931, 6934, 10825, 10921, 2860223, 3024966, 3410004 | - |
| Faridabad | Haryana | haryana_ncr | 25000 | 55 | 5598, 6934, 6972, 6978, 6980, 6986, 6988, 10820, 10825, 10908, 10920, 10921, 2860223 | - |
| Delhi | Delhi | delhi_ncr | 25000 | 99 | 5598, 5665, 6358, 6924, 6931, 6934, 6980, 6986, 6988, 7005, 8118, 10820, 10921, 2860223 | - |
| Noida | Uttar Pradesh | delhi_ncr | 25000 | 75 | 5598, 5665, 6358, 6924, 6934, 6972, 6978, 6980, 6986, 6988, 8118, 10820, 10908, 10919, 10920, 2860223 | - |
| Ghaziabad | Uttar Pradesh | delhi_ncr | 25000 | 55 | 5598, 5665, 6358, 6924, 6978, 6980, 6986, 6988, 7005, 8118, 10919, 2860223 | - |

## Audited Station Metrics

| ID | Station | Jurisdiction | Tier | Grid | First (IST) | Last (IST) | Missing % | Med/Max Mo Miss % | Stuck % | Collisions/Dups | Strict |
| ---: | :--- | :--- | :--- | :---: | :--- | :--- | ---: | :---: | ---: | :---: | :---: |
| 10485 | Narela, Delhi - DPCC | Delhi (Delhi) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 8.5% | 5.7% / 34.1% | 0.00% | 0/0 | No |
| 6986 | Knowledge Park - V, Greater Noida - UPPCB | Noida (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 9.4% | 6.2% / 35.1% | 0.00% | 0/0 | No |
| 6931 | Dwarka-Sector 8, Delhi - DPCC | Delhi (Delhi) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 9.6% | 7.3% / 34.3% | 0.00% | 0/0 | No |
| 10919 | Sanjay Nagar, Ghaziabad - UPPCB | Ghaziabad (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 10.2% | 7.8% / 35.4% | 0.81% | 0/0 | No |
| 6934 | Dr. Karni Singh Shooting Range, Delhi - DPCC | Delhi (Delhi) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 10.8% | 7.8% / 36.6% | 0.19% | 0/0 | No |
| 6924 | Indirapuram, Ghaziabad - UPPCB | Ghaziabad (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-15 14:00 IST | 11.4% | 11.1% / 35.5% | 0.04% | 0/0 | No |
| 301389 | HIMUDA Complex Phase-1, Baddi - HPPCB | Baddi (Himachal Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 11.7% | 9.6% / 38.7% | 0.30% | 0/0 | No |
| 10910 | Sector-12, Karnal - HSPCB | Karnal (Haryana) | reference | :30Z | 2025-10-03 14:00 IST | 2026-12-16 19:00 IST | 10.7% | 9.2% / 33.3% | 0.40% | 0/0 | No |
| 6978 | Knowledge Park - III, Greater Noida - UPPCB | Noida (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 12.8% | 11.4% / 39.2% | 0.09% | 0/0 | No |
| 233415 | Sector 22, Chandigarh - CPCC | Chandigarh (Chandigarh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 12.4% | 9.7% / 35.0% | 0.00% | 0/0 | No |
| 7282 | Sector-7, Kurukshetra - HSPCB | Kurukshetra (Haryana) | reference | :30Z | 2025-09-28 17:00 IST | 2026-12-16 19:00 IST | 11.6% | 8.3% / 33.1% | 0.25% | 0/0 | No |
| 5598 | Sector - 125, Noida, UP - UPPCB | Noida (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 12.9% | 11.1% / 35.6% | 0.00% | 0/0 | No |
| 6980 | Sector-1, Noida - UPPCB | Noida (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 13.1% | 12.6% / 33.2% | 0.00% | 0/0 | No |
| 6358 | Mandir Marg, New Delhi - DPCC | Delhi (Delhi) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 13.6% | 12.2% / 34.7% | 0.09% | 0/0 | No |
| 6988 | Sector-116, Noida - UPPCB | Noida (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 13.5% | 9.7% / 56.0% | 0.00% | 0/0 | No |
| 10921 | NISE Gwal Pahari, Gurugram - IMD | Gurugram (Haryana) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 13.4% | 12.4% / 34.7% | 1.33% | 0/0 | No |
| 5665 | Vasundhara, Ghaziabad - UPPCB | Ghaziabad (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 14.6% | 13.6% / 38.6% | 0.00% | 0/0 | No |
| 3410004 | Amity University, Panchgaon - IITM | Gurugram (Haryana) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 14.5% | 11.8% / 33.6% | 0.20% | 0/0 | No |
| 6964 | Patti Mehar, Ambala - HSPCB | Ambala (Haryana) | reference | :30Z | 2025-10-01 12:00 IST | 2026-12-16 19:00 IST | 12.6% | 7.5% / 35.2% | 1.78% | 0/0 | No |
| 8118 | New Delhi | Delhi (Delhi) | reference | :30Z | 2023-12-18 06:00 IST | 2026-12-16 19:00 IST | 11.0% | 5.8% / 67.2% | 0.00% | 6819/0 | Yes |
| 6972 | Nathu Colony, Ballabgarh - HSPCB | Faridabad (Haryana) | reference | :30Z | 2025-10-04 11:00 IST | 2026-12-16 19:00 IST | 14.2% | 13.6% / 34.8% | 0.96% | 0/0 | No |
| 10914 | Sector-25, Chandigarh - CPCC | Chandigarh (Chandigarh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 16.0% | 13.5% / 53.9% | 0.29% | 0/0 | No |
| 6963 | Police Lines, Jind - HSPCB | Jind (Haryana) | reference | :30Z | 2025-10-01 12:00 IST | 2026-12-16 19:00 IST | 15.8% | 12.8% / 45.4% | 1.67% | 0/0 | No |
| 7005 | Loni, Ghaziabad - UPPCB | Ghaziabad (Uttar Pradesh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 18.3% | 16.7% / 42.7% | 0.00% | 0/0 | No |
| 3024966 | NASA GSFC Rutgers Calib. N8 | Gurugram (Haryana) | low_cost_research | :30Z | 2024-08-20 13:00 IST | 2026-12-16 21:00 IST | 19.7% | 17.2% / 40.0% | 0.00% | 895/0 | Yes |
| 301 | Vikas Sadan, Gurugram - HSPCB | Gurugram (Haryana) | reference | :30Z | 2025-10-01 13:00 IST | 2026-12-16 18:00 IST | 18.9% | 16.8% / 33.7% | 4.62% | 0/0 | No |
| 6951 | Murthal, Sonipat - HSPCB | Sonipat (Haryana) | reference | :30Z | 2025-10-01 11:00 IST | 2026-12-16 19:00 IST | 19.0% | 16.0% / 52.7% | 4.30% | 0/0 | No |
| 6958 | Sector-18, Panipat - HSPCB | Panipat (Haryana) | reference | :30Z | 2025-09-30 09:00 IST | 2026-12-16 18:00 IST | 24.0% | 21.9% / 90.5% | 0.48% | 0/0 | No |
| 2860223 | GK1 (Oberoi Terrace) | Delhi (Delhi) | low_cost_research | :30Z | 2024-05-22 17:00 IST | 2026-12-16 20:00 IST | 17.7% | 4.2% / 94.8% | 0.00% | 3043/0 | Yes |
| 6952 | F-Block, Sirsa - HSPCB | Sirsa (Haryana) | reference | :30Z | 2025-07-15 10:00 IST | 2026-12-16 19:00 IST | 28.0% | 16.1% / 100.0% | 1.54% | 0/0 | No |
| 278418 | Sector-53, Chandigarh - CPCC | Chandigarh (Chandigarh) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 30.2% | 28.3% / 73.7% | 0.00% | 0/0 | No |
| 6935 | Urban Estate-II, Hisar - HSPCB | Hisar (Haryana) | reference | :30Z | 2025-10-19 12:00 IST | 2026-12-16 19:00 IST | 28.2% | 28.6% / 75.5% | 4.03% | 0/0 | No |
| 10920 | New Industrial Town, Faridabad - HSPCB | Faridabad (Haryana) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 36.8% | 15.6% / 100.0% | 1.69% | 0/0 | No |
| 10825 | Sector-51, Gurugram - HSPCB | Gurugram (Haryana) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 18:00 IST | 36.1% | 15.2% / 100.0% | 3.22% | 0/0 | No |
| 10908 | Sector 11, Faridabad - HSPCB | Faridabad (Haryana) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 38.9% | 19.1% / 100.0% | 2.14% | 0/0 | No |
| 7283 | MD University, Rohtak - HSPCB | Rohtak (Haryana) | reference | :30Z | 2025-03-27 11:00 IST | 2026-12-16 19:00 IST | 40.8% | 19.8% / 100.0% | 0.60% | 0/0 | No |
| 6930 | Gobind Pura, Yamuna Nagar - HSPCB | Yamunanagar (Haryana) | reference | :30Z | 2025-05-06 14:00 IST | 2026-12-16 18:00 IST | 43.3% | 24.9% / 100.0% | 2.92% | 0/0 | No |
| 2583 | Sector-6, Panchkula - HSPCB | Panchkula (Haryana) | reference | :30Z | 2025-02-28 01:00 IST | 2026-12-16 15:00 IST | 43.7% | 26.0% / 100.0% | 3.97% | 0/0 | No |
| 6971 | Rishi Nagar, Kaithal - HSPCB | Kaithal (Haryana) | reference | :30Z | 2025-03-02 15:00 IST | 2026-12-16 19:00 IST | 44.5% | 21.2% / 100.0% | 5.98% | 0/0 | No |
| 10820 | Sector 30, Faridabad - HSPCB | Faridabad (Haryana) | reference | :30Z | 2025-02-19 02:00 IST | 2026-12-16 19:00 IST | 62.1% | 63.3% / 100.0% | 2.92% | 0/0 | No |

## Failed Sensor Audits

_None - all attempted 90-day chunks completed without request exhaustion._

## Inactive, Zero-Observation & Unreliable Sensors

- **Inactive / Mobile / Stale Metadata (43 of 141 discovered, excluded from audit budget):** 5509 (Anand Vihar, Delhi - DPCC, last=2022-10-31), 5617 (Sector- 16A, Faridabad - HSPCB, last=2022-10-31), 7044 (R K Puram, Delhi - DPCC, last=2022-10-31), 6357 (Punjabi Bagh, Delhi - DPCC, last=2022-10-16), 6979 (New Collectorate, Baghpat - UPPCB, last=2022-01-31), 10905 (Rishi Nagar, Kaithal - HSPCB, last=2022-10-31), 10487 (Anand Vihar, Delhi - DPCC, last=2021-09-20), 10906 (Murthal, Sonipat - HSPCB, last=2022-10-16), 10489 (ITO, Delhi - CPCB, last=2022-10-31), 236 (Mandir Marg, Delhi - DPCC, last=2018-02-21), 2587 (Sector16A, Faridabad - HSPCB, last=2018-02-22), 346 (MD University, Rohtak - HSPCB, last=2018-02-22), 2503 (Shadipur, Delhi - CPCB, last=2018-02-22), 431 (IHBAS, Delhi - CPCB, last=2018-02-22), 5552 (MD University, Rohtak - HSPCB, last=2020-01-01), 103 (Income Tax Office, Delhi - CPCB, last=2018-02-22), 13 (Delhi Technological University, Delhi - CPCB, last=2018-02-22), 2597 (US Diplomatic Post: New Delhi, last=2016-11-09), 6119272 (Sector - 5, Vasundhara, Ghaziabad, Uttar Pradesh , last=2026-03-26), 3409496 (New Moti Bagh, Delhi - MHUA, last=2026-06-13) ...
- **Audited with Zero Hourly Observations (HTTP 200 Empty, 0):** none
- **10485 (Narela, Delhi - DPCC, Delhi):** long outage (246h)
- **6986 (Knowledge Park - V, Greater Noida - UPPCB, Noida):** long outage (242h)
- **6931 (Dwarka-Sector 8, Delhi - DPCC, Delhi):** long outage (242h)
- **10919 (Sanjay Nagar, Ghaziabad - UPPCB, Ghaziabad):** long outage (242h)
- **6934 (Dr. Karni Singh Shooting Range, Delhi - DPCC, Delhi):** long outage (242h)
- **6924 (Indirapuram, Ghaziabad - UPPCB, Ghaziabad):** long outage (242h)
- **301389 (HIMUDA Complex Phase-1, Baddi - HPPCB, Baddi):** long outage (242h)
- **10910 (Sector-12, Karnal - HSPCB, Karnal):** long outage (242h)
- **6978 (Knowledge Park - III, Greater Noida - UPPCB, Noida):** long outage (242h)
- **233415 (Sector 22, Chandigarh - CPCC, Chandigarh):** long outage (242h)
- **7282 (Sector-7, Kurukshetra - HSPCB, Kurukshetra):** long outage (242h)
- **5598 (Sector - 125, Noida, UP - UPPCB, Noida):** long outage (242h)
- **6980 (Sector-1, Noida - UPPCB, Noida):** long outage (242h)
- **6358 (Mandir Marg, New Delhi - DPCC, Delhi):** long outage (242h)
- **6988 (Sector-116, Noida - UPPCB, Noida):** long outage (425h)
- **10921 (NISE Gwal Pahari, Gurugram - IMD, Gurugram):** long outage (242h)
- **5665 (Vasundhara, Ghaziabad - UPPCB, Ghaziabad):** long outage (242h)
- **3410004 (Amity University, Panchgaon - IITM, Gurugram):** long outage (242h)
- **6964 (Patti Mehar, Ambala - HSPCB, Ambala):** long outage (242h)
- **8118 (New Delhi, Delhi):** long outage (356h)
- **6972 (Nathu Colony, Ballabgarh - HSPCB, Faridabad):** long outage (242h)
- **10914 (Sector-25, Chandigarh - CPCC, Chandigarh):** long outage (390h)
- **6963 (Police Lines, Jind - HSPCB, Jind):** long outage (242h)
- **7005 (Loni, Ghaziabad - UPPCB, Ghaziabad):** long outage (243h)
- **301 (Vikas Sadan, Gurugram - HSPCB, Gurugram):** long outage (242h)
- **6951 (Murthal, Sonipat - HSPCB, Sonipat):** long outage (281h)
- **6958 (Sector-18, Panipat - HSPCB, Panipat):** long outage (242h)
- **2860223 (GK1 (Oberoi Terrace), Delhi):** long outage (934h)
- **6952 (F-Block, Sirsa - HSPCB, Sirsa):** low usable (70.9%), long outage (1730h)
- **278418 (Sector-53, Chandigarh - CPCC, Chandigarh):** low usable (69.8%), long outage (358h)
- **6935 (Urban Estate-II, Hisar - HSPCB, Hisar):** low usable (69.0%), long outage (525h)
- **10920 (New Industrial Town, Faridabad - HSPCB, Faridabad):** low usable (62.1%), long outage (4247h)
- **10825 (Sector-51, Gurugram - HSPCB, Gurugram):** low usable (61.8%), long outage (3812h)
- **10908 (Sector 11, Faridabad - HSPCB, Faridabad):** low usable (59.8%), long outage (4348h)
- **7283 (MD University, Rohtak - HSPCB, Rohtak):** low usable (58.9%), long outage (4489h)
- **6930 (Gobind Pura, Yamuna Nagar - HSPCB, Yamunanagar):** low usable (55.0%), long outage (1726h)
- **2583 (Sector-6, Panchkula - HSPCB, Panchkula):** low usable (54.1%), long outage (3647h)
- **6971 (Rishi Nagar, Kaithal - HSPCB, Kaithal):** low usable (52.1%), long outage (3281h), stuck (6.0%)
- **10820 (Sector 30, Faridabad - HSPCB, Faridabad):** low usable (36.8%), long outage (4420h)

## Notes & Caveats

- OpenAQ v3 hourly timestamps follow exclusive period-ending UTC convention. CPCB stations in India aggregate on IST clock hours (:30Z UTC, e.g. 20:30Z = 02:00 IST); original :30Z vs :00Z minutes are preserved without blind truncation.
- Pre-2024-10-23 non-CPCB dual-grid windows (:00Z and :30Z) are resolved by selecting one canonical grid per sensor without silent overwrites; collision counts are reported.
- Leakage-safe weather alignment rule: CPCB :30Z IST-hour observations join to UTC-hourly weather at floor_utc_hour (weather_ts <= obs_end_utc, midpoint of the 1h PM2.5 window).
- Hourly queries use 90-day windows to prevent OpenAQ 408 timeouts.
- Stuck sensor rule: >= 6 consecutive identical finite PM2.5 readings.
- Range check: flags values < 0.0 or > 1000.0 ug/m3.

## Phase 0 Final Data-Quality Verification & Station Recommendation

### 1. AirNow `8118` (`sensor_id=23534`) `:00Z` vs `:30Z` Verification
- **Raw finite counts:** `:00Z = 6,081`, `:30Z = 23,378`.
- **Same-interval comparison (`:00Z(h)` vs `:30Z(h-1)`, i.e. `-30 min`):** `n = 5,641`, **exact matches = `5,641 (100.00%)`**, `mismatch = 0`, `median |diff| = 0.0000`, `P95 |diff| = 0.0000`.
- **Same-UTC-hour comparison (`:00Z(h)` vs `:30Z(h)`):** `n = 5,035`, exact matches = `337 (6.69%)`, `mismatch = 4,698`, `median |diff| = 7.0000`, `P95 |diff| = 41.0000`.
- **Backward 30-min shift check:** Shifting `:00Z` backward by 30 minutes produces `5,641` collisions (`5,641` identical, `0` conflicting) and `440` newly filled hours.
- **Conclusion:** Pre-`2024-10-23` `:00Z(h)` records on `8118` are the exact same IST-hour measurements as `:30Z(h-1)` labeled `+30 min` forward in OpenAQ's legacy roll-up. No automatic timestamp shifting is applied in code without formal provider documentation; original `:00Z` and `:30Z` values are preserved raw, and `:30Z` remains the canonical Phase 0 grid.
- **Actual yearly completeness (`:30Z` canonical grid, `coverage_summary.json`):** `8118` is **not** a uniform 3-year series — `2023-12` (partial from Dec 18): `4.17%` missing; `2024`: monthly missingness peaks at `67.22%` (`2024-04`) and `40.59%` (`2024-05`), with a `356h` max outage; `2025`: `0.0–15.56%` monthly missingness (`0.0%` Mar/Apr/Jun/Jul/Aug); `2026` (through Dec 16): `0.15–35.35%` monthly missingness (`0.67%` in `2026-01`, unaffected by the CPCB feed outage).

### 2. Out-of-Range Readings Classification (`23` Total Rows `< 0` or `> 1000`)
All `23` out-of-range rows are preserved in raw data and flagged rather than silently clipped or deleted:
- **Karnal (`10910`) — `50,100.0` (`2026-05-13 23:00 IST`) & `66,800.0` (`2026-05-14 00:00 IST`):** **Confirmed malformed / sensor fault** (physically impossible `>50,000 ug/m3`, preceded by `221.0` and followed by `None` then `30.0`).
- **Panipat (`6958`) — `1,650.0` (`2026-04-30 13:00 IST`), `5,820.0` (`2026-05-06 15:00 IST`), `1,490.0` (`2026-05-06 16:00 IST`):** **Probable sensor fault** (isolated afternoon spikes jumped from `4.8 -> 1650 -> 6.67` and `0.0 -> 5820 -> 1490 -> 11.5`).
- **Kaithal (`6971`) — six consecutive `-100.0` (`2026-05-11 02:00–07:00 IST`) & `-75.0` (`08:00 IST`):** **Confirmed sentinel / negative fault** (bounded by `65.0` before and `41.8` after).
- **Chandigarh (`10914`) — `1,230.0` (`2026-05-15 16:00 IST`):** **Probable sensor fault** (`33.7 -> 342.0 -> 1230.0 -> 0.0 -> 0.0 -> 13.8` collapse).
- **Jind (`6963`) — `1,230.0` (`2026-05-03 00:00 IST`):** **Unresolved** (occurs after a `>=3h` `None` outage and decays smoothly `1230 -> 809 -> 563 -> 234`; flag `> 1000` in QC and exclude from clean training target by default).
- **AirNow (`8118`) — `9` negative values (`-1.0` to `-6.0` on `2024-07-07`, `2024-09-12/13`, `2024-09-27` `:00Z` timestamps):** **Confirmed invalid negative values** (low-concentration BAM zero-drift noise during clean monsoon hours `0..17 ug/m3`; excluded from `:30Z` canonical grid and must be flagged `OUT_OF_RANGE_NEGATIVE` if `:00Z` is ever recovered).

### 3. Final Station Recommendation (Haryana-Prioritized, In-Scope Only)
*Note: `301389` (`Baddi - HPPCB`, Himachal Pradesh) appeared in the automated subregion table above due to `chandigarh_tricity` grouping, and is **explicitly excluded** as out of project scope.*

- **Recommended Core Stations (7 + 1 Supporting Historical Anchor):**
  1. `10921` — **NISE Gwal Pahari, Gurugram** (`IMD/CPCB`, Haryana-NCR): `1.82y`, `85.49%` usable, `1.33%` stuck, `0` out-of-range.
  2. `3410004` — **Amity University, Panchgaon, Gurugram** (`IITM/CPCB`, Haryana-NCR): `1.82y`, `85.34%` usable, `0.20%` stuck, `0` out-of-range.
  3. `10910` — **Sector-12, Karnal** (`HSPCB/CPCB`, North Haryana): `1.20y`, `88.95%` usable, `0.40%` stuck, `2h` confirmed malformed spikes (`>50k`) to mask.
  4. `6963` — **Police Lines, Jind** (`HSPCB/CPCB`, Central-West Haryana): `1.21y`, `82.78%` usable, `1.67%` stuck, `1h` unresolved `1230` spike to mask.
  5. `6972` — **Nathu Colony, Ballabgarh, Faridabad** (`HSPCB/CPCB`, Haryana-NCR): `1.20y`, `84.97%` usable, `0.96%` stuck, `0` out-of-range.
  6. `233415` — **Sector 22, Chandigarh** (`CPCC/CPCB`, Chandigarh Tricity): `1.82y`, `87.56%` usable, `0.00%` stuck, `0` out-of-range (replaces out-of-scope Baddi `301389`).
  7. `10485` — **Narela, Delhi** (`DPCC/CPCB`, Delhi-NCR / Sonipat border): `1.82y`, `91.49%` usable (highest overall), `0.00%` stuck, `0` out-of-range.
  8. `8118` — **New Delhi** (`AirNow`, Delhi-NCR — **supporting historical source**): `3.00y` span, `88.99%` usable (`2024` has `67.22%` Apr missingness & `356h` outage; `2025–2026` >90% complete), `0.00%` stuck. **Include strictly as a supporting 3-year multi-season Delhi-NCR anchor** (valuable because it spans 3 stubble seasons and bypassed the Jan 2026 CPCB outage), while keeping `2024` gaps masked and noting `pm25`-only coverage.
- **Backup Stations:** `7282` (Sector-7, Kurukshetra - HSPCB, `1.22y`, `88.15%` usable, `0` out-of-range — drop-in North Haryana backup), `6964` (Ambala, `85.89%`), `6931` (Dwarka-Sector 8, Delhi, `90.41%`), `6986` (Greater Noida, `90.58%`), `301` (Vikas Sadan, Gurugram, `77.37%`, high `4.62%` stuck).
- **Rejected Stations:** `301389` (Baddi — out of scope: Himachal Pradesh), `10825` (Sector-51 Gurugram — `61.81%` usable, `3,812h` outage), `10920`/`10908`/`10820` (Faridabad — `36.8–62.2%` usable, `4,247–4,420h` outages), `7283` (Rohtak — `58.9%`), `6930` (Yamunanagar — `55.1%`), `2583` (Panchkula — `54.1%`), `6971` (Kaithal — `52.1%`, `-100/-75` sentinels, `5.98%` stuck), `6935` (Hisar — `69.0%`), `6952` (Sirsa — `70.9%`, `1,730h` outage), `3024966` & `2860223` (Clarity / AirGradient low-cost sensors).

