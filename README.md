# Istanbul Weather & Calendar-Aware Urban Traffic & Public Transit Forecasting Platform

[![Live Interactive Map](https://img.shields.io/badge/Live_App-Interactive_Istanbul_Map-111111?style=for-the-badge)](https://erendogan003.github.io/istanbul-map/)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![ML](https://img.shields.io/badge/Model-Gradient_Boosting_(GBDT)-16a34a?style=for-the-badge)]()

An end-to-end **spatiotemporal machine learning pipeline and interactive Leaflet map service** that forecasts **hourly road traffic speed, vehicle volume, and public rail/BRT passenger demand** across **19 verified Istanbul highway corridors (688 active IBB sensors)** and **14 Metro, Marmaray, Tram, and Metrobüs lines** by fusing municipal sensor archives, live Open-Meteo meteorology, and official holiday/MEB school calendars.

🌐 **Try the Live Interactive Map App:** **[https://erendogan003.github.io/istanbul-map/](https://erendogan003.github.io/istanbul-map/)**

Developed as a **B.Sc. Computer Engineering Senior Capstone Project** by **Eren Doğan**.

---

## Key Highlights & Engineering Scale

- **35M+ Raw Municipal Sensor Records Processed:** Filtered and aggregated 24 full months (`2023-01` to `2024-12`) of **IBB Open Data Portal** traffic telemetry (`52,934` hourly corridor records) and station-level rail transit logs (`731` days across Metro, Marmaray, Tram, and Metrobüs corridors).
- **Multi-Source Spatiotemporal Feature Engineering:** Joined traffic & transit telemetry with **17,544 hourly Open-Meteo meteorological records** (precipitation, rain, snowfall, apparent temperature, wind, WMO weather codes) and **official national/religious holiday & school-term calendars** with cyclical temporal encodings (`sin/cos` hour & day-of-week).
- **Zero Data Leakage Evaluation:** Strict chronological split — **20 months Train** (`Jan 2023 – Aug 2024`, `42,070` corridor-hours) and **4 months Test** (`Sep 2024 – Dec 2024`, `10,864` corridor-hours).
- **High Predictive Accuracy:** **Gradient Boosting (GBDT)** outperformed Ridge, CART, and Random Forest across every target:
  - **Hourly Traffic Speed (`km/h`):** **R² = 0.9523** | **MAE = 1.242 km/h** | **MAPE = 3.99%**
  - **Hourly Vehicle Volume:** **R² = 0.9401** | **MAPE = 14.68%**
  - **Public Rail Passenger Volume:** **R² = 0.9813**
- **Zero-Dependency Production Inference Server (`app.py`):** Lightweight multi-threaded Python REST API & interactive map UI evaluating serialized GBDT trees in real time with automatic Open-Meteo live/historical weather resolution.

---

## Model Benchmark Results (Chronological Test Set)

| Forecasting Target | Model | MAE | RMSE | MAPE (%) | R² Score |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Hourly Traffic Speed (`km/h`)** | Ridge Regression *(Baseline)* | 1.704 | 2.305 | 5.47% | 0.9156 |
| | Decision Tree *(CART)* | 1.519 | 2.083 | 4.86% | 0.9311 |
| | Random Forest | 1.354 | 1.888 | 4.38% | 0.9434 |
| | **Gradient Boosting (GBDT)** | **1.242** | **1.733** | **3.99%** | **0.9523** |
| **Hourly Vehicle Volume** | Ridge Regression *(Baseline)* | 460.42 | 814.87 | 20.67% | 0.8833 |
| | Random Forest | 355.13 | 602.63 | 15.38% | 0.9362 |
| | **Gradient Boosting (GBDT)** | **352.05** | **584.02** | **14.68%** | **0.9401** |
| **Rail Transit Demand** | Ridge Regression *(Baseline)* | 2637.81 | 4201.87 | — | 0.9092 |
| | Random Forest | 1286.22 | 2785.80 | 30.84% | 0.9601 |
| | **Gradient Boosting (GBDT)** | **929.00** | **1909.35** | — | **0.9813** |

---

## Visual Analytics & Evaluation Figures

### 1. Model Benchmark Comparison
![Model Benchmark Comparison](reports/figures/04_model_benchmark_comparison.svg)

### 2. Actual vs. Predicted Hourly Traffic Speed
![Actual vs Predicted Traffic Speed](reports/figures/05_actual_vs_predicted_traffic_speed.svg)

### 3. Weather & Calendar Impact on Urban Mobility
![Weather Impact](reports/figures/02_weather_impact_on_traffic_and_transit.svg)

### 4. Feature Importance Ranking
![Feature Importance](reports/figures/07_feature_importance_ranking.svg)

---

## Empirical Mobility Findings (Istanbul 2023–2024)

- **Strong Modal Shift Under Congestion:** Peak-hour road speed exhibits a strong negative correlation with parallel rail transit ridership (**r = -0.791** on Kadıköy–Göztepe D-100/M4/Marmaray; **r = -0.719** on Mecidiyeköy–Şişli E-5/M2/Metrobüs).
- **School Calendar Effect:** During summer & school breaks, weekday rush-hour road speed increases by **+8.9%** (`27.63 → 30.08 km/h`) while daily rail ridership drops by **-16.0%** citywide (`3.23M → 2.71M` daily trips).
- **Rainfall Bottlenecks:** Heavy evening rush-hour rainfall (`≥ 5 mm`) drops Friday `18:00` speeds on Mecidiyeköy–Şişli down to **16.85 km/h** gridlock thresholds, triggering automated public-transit recommendations in the decision engine.

---

## Repository Structure

```text
├── app.py                          # Multi-threaded REST API & Web UI server (Port 8050)
├── models/
│   ├── service_gbdt_models.json    # Serialized multi-corridor GBDT inference trees
│   └── trained_models.json         # Evaluation & benchmark model artifacts
├── data/processed/
│   ├── network_metadata.json       # Corridor speeds, capacities & hourly ridership shares
│   ├── istanbul_network_geometries.json
│   └── service_model_benchmarks.json
├── src/
│   ├── service/                    # Live inference, calendar & Open-Meteo weather engines
│   ├── merge_and_prepare.py        # Multi-source ETL & spatiotemporal feature pipeline
│   ├── train_models.py             # Chronological model training & evaluation suite
│   ├── train_service_gbdt.py       # Production multi-corridor GBDT trainer
│   └── predict_scenario.py         # Scenario simulation & travel mode advisor
├── web/                            # Interactive frontend map & corridor analytics UI
└── reports/
    ├── dashboard_demo.html         # Standalone interactive report dashboard
    └── figures/                    # Vector SVG evaluation plots
```

---

## Quickstart (Run Locally)

No heavy third-party frameworks are required to run the live inference server—serialized GBDT models and network geometries are bundled in `models/` and `data/processed/`:

```bash
python app.py
```

Then open **`http://localhost:8050`** in your browser (or explore the standalone [Interactive Dashboard Demo](https://erendogan003.github.io/demos/istanbul-ml-dashboard.html)).

### REST API Endpoints
- `GET /api/health` — Service health & inference engine version
- `GET /api/network` — Istanbul road & rail network geometries and benchmark metrics
- `GET /api/predict?date=2026-11-20&hour=18` — Real-time weather + calendar-resolved congestion & ridership forecast across all corridors
