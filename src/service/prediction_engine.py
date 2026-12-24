"""
Canlı GBDT Tahmin Çıkarım (Inference) Motoru.

Sadece tarih (YYYY-MM-DD) ve saat (0-23) alarak:
  1. Otomatik Takvim/Okul/Tatil bağlamını çözer (calendar_engine)
  2. Otomatik İstanbul Hava Durumunu çeker (weather_engine)
  3. Eğitilmiş Servis GBDT modelleri (models/service_gbdt_models.json) üzerinden
     12 ana karayolu koridoru ve 13 metro/marmaray/tramvay/metrobüs hattı için
     tahminleri, Kırmızı/Sarı/Yeşil yoğunluk seviyelerini ve ulaşım önerilerini üretir.
"""

from datetime import datetime
import json
import os

from .calendar_engine import resolve_calendar_context
from .weather_engine import IstanbulWeatherEngine


def _eval_tree(node: dict, x: list) -> float:
    while not node["leaf"]:
        if x[node["f"]] <= node["th"]:
            node = node["L"]
        else:
            node = node["R"]
    return node["val"]


def _eval_gbdt(model_dict: dict, x: list, base_prior: float) -> float:
    val = base_prior
    lr = model_dict["learning_rate"]
    for tree in model_dict["trees"]:
        val += lr * _eval_tree(tree, x)
    return val


def classify_road_status(pred_speed: float, free_flow_speed: float) -> dict:
    ratio = pred_speed / max(15.0, free_flow_speed)
    congestion_pct = int(round(max(5.0, min(98.0, (1.0 - ratio) * 142.0))))
    if congestion_pct >= 60 or pred_speed < 23.0:
        return {
            "level": "red",
            "color": "#dc2626",
            "label_tr": "Çok Yoğun / Sıkışık",
            "congestion_pct": max(62, congestion_pct),
        }
    if congestion_pct >= 35 or pred_speed < 33.0:
        return {
            "level": "yellow",
            "color": "#f59e0b",
            "label_tr": "Yoğun Akıcı",
            "congestion_pct": congestion_pct,
        }
    return {
        "level": "green",
        "color": "#16a34a",
        "label_tr": "Açık / Akıcı",
        "congestion_pct": congestion_pct,
    }


def classify_transit_status(hourly_pax: int, peak_ref: int) -> dict:
    load_pct = int(round(max(4.0, min(98.0, (hourly_pax / max(500, peak_ref)) * 90.0))))
    if load_pct >= 68:
        return {
            "level": "red",
            "color": "#dc2626",
            "label_tr": "Çok Yoğun / Kalabalık",
            "load_pct": load_pct,
        }
    if load_pct >= 38:
        return {
            "level": "yellow",
            "color": "#f59e0b",
            "label_tr": "Orta Yoğun",
            "load_pct": load_pct,
        }
    return {
        "level": "green",
        "color": "#16a34a",
        "label_tr": "Rahat / Boşluk Var",
        "load_pct": load_pct,
    }


class IstanbulPredictionService:
    def __init__(
        self,
        model_path: str = "models/service_gbdt_models.json",
        metadata_path: str = "data/processed/network_metadata.json",
        geometries_path: str = "data/processed/istanbul_network_geometries.json",
    ):
        with open(model_path, "r", encoding="utf-8") as f:
            self.bundle = json.load(f)
        with open(metadata_path, "r", encoding="utf-8") as f:
            self.meta = json.load(f)
        with open(geometries_path, "r", encoding="utf-8") as f:
            self.geometries = json.load(f)

        self.weather_engine = IstanbulWeatherEngine()
        self.line_weekday_share = {
            lid: {int(h): float(v) for h, v in hmap.items()}
            for lid, hmap in self.meta["line_weekday_hourly_share"].items()
        }
        self.line_weekend_share = {
            lid: {int(h): float(v) for h, v in hmap.items()}
            for lid, hmap in self.meta["line_weekend_hourly_share"].items()
        }

    def _predict_roads_for_hour(self, cal: dict, wth: dict) -> dict:
        dow = cal["day_of_week"]
        hr = cal["hour"]
        is_rush = float(cal["is_rush_hour"])
        is_sch = float(cal["is_school_open"])
        p3h = float(wth["precipitation_3h_sum"])

        gbdt_spd = self.bundle["models"]["road_speed_gbdt"]
        gbdt_veh = self.bundle["models"]["road_vehicles_gbdt"]

        roads_out = {}
        for cid, cmeta in self.meta["road_corridors"].items():
            ff = float(cmeta["free_flow_speed_kmh"])
            prior_spd, prior_veh = self.bundle["road_priors"][f"{cid}|{dow}|{hr}"]
            cong_ratio = max(0.0, min(1.0, 1.0 - (prior_spd / max(10.0, ff))))

            x = [
                prior_spd,
                prior_veh,
                ff,
                round(cong_ratio, 4),
                float(hr),
                float(cal["hour_sin"]),
                float(cal["hour_cos"]),
                float(dow),
                float(cal["dow_sin"]),
                float(cal["dow_cos"]),
                float(cal["month"]),
                float(cal["is_weekend"]),
                float(cal["is_holiday"]),
                float(cal["is_holiday_eve"]),
                is_sch,
                is_rush,
                is_sch * is_rush,
                float(wth["temperature_2m"]),
                float(wth["relative_humidity_2m"]),
                float(wth["precipitation"]),
                p3h,
                p3h * is_rush,
                float(wth["snowfall"]),
                float(wth["wind_speed_10m"]),
                float(wth["is_rainy"]),
                float(wth["is_heavy_rain"]),
                float(wth["is_snowy"]),
            ]

            pred_spd = round(max(6.0, min(ff * 1.12, _eval_gbdt(gbdt_spd, x, prior_spd))), 1)
            pred_veh = max(80, int(round(_eval_gbdt(gbdt_veh, x, prior_veh))))
            status = classify_road_status(pred_spd, ff)

            roads_out[cid] = {
                "id": cid,
                "name": cmeta["name"],
                "side": cmeta["side"],
                "road_code": cmeta["road_code"],
                "parallel_transit": cmeta["parallel_transit"],
                "active_sensor_count": cmeta.get("active_sensor_count", 0),
                "free_flow_speed_kmh": ff,
                "pred_speed_kmh": pred_spd,
                "pred_vehicles_per_hour": pred_veh,
                **status,
            }
        return roads_out

    def _predict_transit_daily(self, cal_noon: dict, day_weather: dict) -> dict:
        dow = cal_noon["day_of_week"]
        is_wknd = float(cal_noon["is_weekend"])
        is_sch = float(cal_noon["is_school_open"])

        mean_temp = round(sum(day_weather[h]["temperature_2m"] for h in range(7, 22)) / 15.0, 1)
        day_precip = round(sum(day_weather[h]["precipitation"] for h in range(6, 22)), 2)
        day_snow = round(sum(day_weather[h]["snowfall"] for h in range(6, 22)), 2)
        max_wind = round(max(day_weather[h]["wind_speed_10m"] for h in range(6, 22)), 1)
        is_rainy_day = 1.0 if day_precip >= 1.0 else 0.0

        gbdt_tr = self.bundle["models"]["transit_daily_pax_gbdt"]
        daily_preds = {}

        for lid, lmeta in self.meta["transit_lines"].items():
            prior_pax = self.bundle["transit_priors"][f"{lid}|{dow}"]
            peak_ref = float(lmeta["peak_hourly_capacity_ref"])
            x = [
                prior_pax,
                peak_ref,
                float(cal_noon["month"]),
                float(dow),
                float(cal_noon["dow_sin"]),
                float(cal_noon["dow_cos"]),
                is_wknd,
                float(cal_noon["is_holiday"]),
                float(cal_noon["is_holiday_eve"]),
                is_sch,
                is_sch * (1.0 - is_wknd),
                mean_temp,
                day_precip,
                day_snow,
                max_wind,
                is_rainy_day,
            ]
            daily_preds[lid] = max(1500, int(round(_eval_gbdt(gbdt_tr, x, prior_pax))))
        return daily_preds

    def _build_transit_for_hour(self, daily_preds: dict, cal: dict, wth: dict) -> dict:
        hr = cal["hour"]
        use_weekend_curve = (cal["is_weekend"] == 1 or cal["is_holiday"] == 1)

        transit_out = {}
        for lid, lmeta in self.meta["transit_lines"].items():
            daily_pax = daily_preds[lid]
            share_map = self.line_weekend_share[lid] if use_weekend_curve else self.line_weekday_share[lid]
            share = share_map[hr]
            hourly_pax = max(30, int(round(daily_pax * share)))
            peak_ref = int(lmeta["peak_hourly_capacity_ref"])
            status = classify_transit_status(hourly_pax, peak_ref)

            transit_out[lid] = {
                "id": lid,
                "code": lmeta["code"],
                "name": lmeta["name"],
                "mode": lmeta["mode"],
                "brand_color": lmeta["brand_color"],
                "pred_hourly_passengers": hourly_pax,
                "pred_daily_passengers": daily_pax,
                "peak_hourly_capacity_ref": peak_ref,
                **status,
            }
        return transit_out

    def _attach_recommendations(self, roads: dict, transit: dict):
        for cid, r in roads.items():
            sc = r.get("active_sensor_count", 0)
            r["recommendation"] = (
                f"Veri Kaynağı: Bu güzergâh üzerindeki {sc} aktif İBB trafik sensörü "
                f"(Gece serbest akış hızı: {r['free_flow_speed_kmh']} km/s)"
            )
        for lid, t in transit.items():
            src_txt = (
                "İBB Saatlik Toplu Ulaşım İstanbulkart geçiş ölçümleri"
                if lid == "METROBUS"
                else "İBB Raylı Sistemler istasyon bazlı turnike ve saatlik İstanbulkart verileri"
            )
            t["recommendation"] = f"Veri Kaynağı: {src_txt}"

    def predict_snapshot(self, date_str: str | None = None, hour: int | None = None) -> dict:
        now = datetime.now()
        if not date_str:
            date_str = now.strftime("%Y-%m-%d")
        if hour is None:
            hour = now.hour
        hour = max(0, min(23, int(hour)))

        cal = resolve_calendar_context(date_str, hour)
        cal_noon = resolve_calendar_context(date_str, 12)
        day_weather = self.weather_engine.get_day_weather(date_str)
        wth = self.weather_engine.get_hour_weather(date_str, hour)

        roads = self._predict_roads_for_hour(cal, wth)
        daily_transit = self._predict_transit_daily(cal_noon, day_weather)
        transit = self._build_transit_for_hour(daily_transit, cal, wth)
        self._attach_recommendations(roads, transit)

        # Şehir geneli özet göstergeler (İstanbul Trafik Yoğunluk İndeksi %)
        city_congestion_pct = int(round(sum(r["congestion_pct"] for r in roads.values()) / len(roads)))
        city_avg_speed = round(sum(r["pred_speed_kmh"] for r in roads.values()) / len(roads), 1)
        city_hourly_transit_pax = sum(t["pred_hourly_passengers"] for t in transit.values())
        city_transit_load_pct = int(round(sum(t["load_pct"] for t in transit.values()) / len(transit)))

        # 24 saatlik şehir geneli yoğunluk eğrisi (alt zaman çubuğu önizlemesi için)
        hourly_curve = []
        for h_i in range(24):
            c_i = resolve_calendar_context(date_str, h_i)
            rain_3h_i = sum(day_weather[max(0, h_i - k)]["precipitation"] for k in range(3))
            w_i = {**day_weather[h_i], "precipitation_3h_sum": round(rain_3h_i, 2)}
            r_i = self._predict_roads_for_hour(c_i, w_i)
            avg_c = int(round(sum(v["congestion_pct"] for v in r_i.values()) / len(r_i)))
            hourly_curve.append({
                "hour": h_i,
                "hour_str": f"{h_i:02d}:00",
                "traffic_congestion_pct": avg_c,
                "is_rainy": w_i["is_rainy"],
                "temp_c": w_i["temperature_2m"],
            })

        return {
            "requested": {"date": date_str, "hour": hour, "hour_str": f"{hour:02d}:00"},
            "calendar": cal,
            "weather": wth,
            "city_summary": {
                "traffic_index_pct": city_congestion_pct,
                "avg_road_speed_kmh": city_avg_speed,
                "total_hourly_transit_passengers": city_hourly_transit_pax,
                "avg_transit_load_pct": city_transit_load_pct,
                "red_roads_count": sum(1 for r in roads.values() if r["level"] == "red"),
                "yellow_roads_count": sum(1 for r in roads.values() if r["level"] == "yellow"),
                "green_roads_count": sum(1 for r in roads.values() if r["level"] == "green"),
            },
            "roads": list(roads.values()),
            "transit_lines": list(transit.values()),
            "hourly_curve": hourly_curve,
            "model_info": {
                "engine": "Gradient Boosting Decision Trees (GBDT)",
                "version": self.bundle["version"],
                "metrics": self.bundle["metrics"],
            },
        }
