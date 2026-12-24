"""
2. Aşama - Verilerin Birleştirilmesi ve Hazırlanması:
1) İBB Saatlik Trafik Yoğunluk Verisi (data/raw/ibb_traffic_corridors_2023_2024.csv - 24 Ay Tam)
2) İBB Raylı Sistemler İstasyon Bazlı Yolcu ve Yolculuk Verisi (data/raw/ibb_rail_corridors_daily_2023_2024.csv - 24 Ay Tam)
3) Open-Meteo Saatlik Hava Durumu Verisi (data/raw/weather_istanbul_hourly_2023_2024.csv - 24 Ay Tam)
4) Resmi Tatil, Bayram ve MEB Okul Takvimi (data/raw/calendar_daily_2023_2024.csv - 24 Ay Tam)

kaynaklarını birleştirerek:
- Saatlik Ana Tablo: data/processed/istanbul_traffic_transport_master_2023_2024.csv
- Günlük Ana Tablo: data/processed/istanbul_traffic_transport_daily_2023_2024.csv
dosyalarını üretir.
"""

from collections import defaultdict
import csv
import math
import os

# İstanbul toplu taşıma saatlik yoğunluk profili (00:00 - 23:00 ağırlıkları, toplam = 1.0)
HOURLY_TRANSIT_WEIGHTS = {
    0: 0.008, 1: 0.003, 2: 0.001, 3: 0.001, 4: 0.002, 5: 0.008,
    6: 0.032, 7: 0.078, 8: 0.098, 9: 0.068, 10: 0.048, 11: 0.045,
    12: 0.048, 13: 0.050, 14: 0.052, 15: 0.058, 16: 0.068, 17: 0.088,
    18: 0.095, 19: 0.065, 20: 0.036, 21: 0.024, 22: 0.015, 23: 0.009,
}


def load_csv_by_key(path: str, key_fn):
    data = {}
    if not os.path.exists(path):
        print(f"[WARN] Dosya bulunamadi: {path}")
        return data
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            data[key_fn(row)] = row
    return data


def build_datasets(
    hourly_output: str = "data/processed/istanbul_traffic_transport_master_2023_2024.csv",
    daily_output: str = "data/processed/istanbul_traffic_transport_daily_2023_2024.csv",
):
    os.makedirs(os.path.dirname(hourly_output), exist_ok=True)

    calendar_map = load_csv_by_key("data/raw/calendar_daily_2023_2024.csv", lambda r: r["date"])
    weather_map = load_csv_by_key("data/raw/weather_istanbul_hourly_2023_2024.csv", lambda r: r["timestamp"])
    traffic_map = load_csv_by_key(
        "data/raw/ibb_traffic_corridors_2023_2024.csv",
        lambda r: (r["timestamp"], r["corridor"]),
    )
    rail_daily_map = load_csv_by_key(
        "data/raw/ibb_rail_corridors_daily_2023_2024.csv",
        lambda r: (r["date"], r["corridor"]),
    )

    corridors = ["MECIDIYEKOY_SISLI", "BESIKTAS_KOPRU", "KADIKOY_GOZTEPE", "BAKIRKOY_CEVIZLIBAG"]
    all_timestamps = sorted(weather_map.keys())

    hourly_rows = []
    # Günlük özet için: (date, corridor) -> list of hourly dicts
    daily_buckets = defaultdict(list)

    for corridor in corridors:
        speed_history = []
        veh_history = []
        pass_history = []

        for ts in all_timestamps:
            t_row = traffic_map.get((ts, corridor))
            if not t_row:
                continue

            date_str = ts[:10]
            cal_row = calendar_map.get(date_str)
            w_row = weather_map.get(ts)
            rail_row = rail_daily_map.get((date_str, corridor), {})

            if not cal_row or not w_row:
                continue

            hour = int(w_row["hour"])
            dow = int(cal_row["day_of_week"])
            month = int(cal_row["month"])

            avg_speed = float(t_row["avg_speed"])
            total_vehicles = int(t_row["total_vehicles"])

            daily_corridor_pax = int(rail_row.get("corridor_rail_passengers", 0))
            daily_corridor_psg = int(rail_row.get("corridor_rail_passages", 0))
            daily_city_pax = int(rail_row.get("istanbul_total_rail_passengers", 0))

            # Saatlik tahmini raylı sistem yolcu dağılımı (günlük gerçek İBB verisinden ağırlıklandırılmış)
            w_hour = HOURLY_TRANSIT_WEIGHTS.get(hour, 1.0 / 24.0)
            est_hourly_passengers = int(round(daily_corridor_pax * w_hour))

            hour_sin = round(math.sin(2 * math.pi * hour / 24.0), 4)
            hour_cos = round(math.cos(2 * math.pi * hour / 24.0), 4)
            dow_sin = round(math.sin(2 * math.pi * dow / 7.0), 4)
            dow_cos = round(math.cos(2 * math.pi * dow / 7.0), 4)

            is_rush_hour = 1 if (7 <= hour <= 10 or 17 <= hour <= 20) else 0

            lag_1h_speed = speed_history[-1] if len(speed_history) >= 1 else avg_speed
            lag_24h_speed = speed_history[-24] if len(speed_history) >= 24 else avg_speed
            lag_168h_speed = speed_history[-168] if len(speed_history) >= 168 else avg_speed

            lag_1h_veh = veh_history[-1] if len(veh_history) >= 1 else total_vehicles
            lag_24h_veh = veh_history[-24] if len(veh_history) >= 24 else total_vehicles

            lag_1h_pass = pass_history[-1] if len(pass_history) >= 1 else est_hourly_passengers
            lag_24h_pass = pass_history[-24] if len(pass_history) >= 24 else est_hourly_passengers

            speed_history.append(avg_speed)
            veh_history.append(total_vehicles)
            pass_history.append(est_hourly_passengers)

            row_dict = {
                "timestamp": ts,
                "date": date_str,
                "year": cal_row["year"],
                "month": month,
                "day": cal_row["day"],
                "hour": hour,
                "day_of_week": dow,
                "day_name": cal_row["day_name"],
                "corridor": corridor,
                "is_weekend": cal_row["is_weekend"],
                "is_holiday": cal_row["is_holiday"],
                "is_holiday_eve": cal_row["is_holiday_eve"],
                "holiday_type": cal_row["holiday_type"],
                "is_school_open": cal_row["is_school_open"],
                "is_rush_hour": is_rush_hour,
                "hour_sin": hour_sin,
                "hour_cos": hour_cos,
                "dow_sin": dow_sin,
                "dow_cos": dow_cos,
                "temperature_2m": w_row["temperature_2m"],
                "apparent_temperature": w_row["apparent_temperature"],
                "relative_humidity_2m": w_row["relative_humidity_2m"],
                "precipitation": w_row["precipitation"],
                "rain": w_row["rain"],
                "snowfall": w_row["snowfall"],
                "weather_code": w_row["weather_code"],
                "wind_speed_10m": w_row["wind_speed_10m"],
                "is_rainy": w_row["is_rainy"],
                "is_heavy_rain": w_row["is_heavy_rain"],
                "is_snowy": w_row["is_snowy"],
                "lag_1h_speed": lag_1h_speed,
                "lag_24h_speed": lag_24h_speed,
                "lag_168h_speed": lag_168h_speed,
                "lag_1h_vehicles": lag_1h_veh,
                "lag_24h_vehicles": lag_24h_veh,
                "lag_1h_passengers": lag_1h_pass,
                "lag_24h_passengers": lag_24h_pass,
                "avg_speed": avg_speed,
                "min_speed": t_row["min_speed"],
                "max_speed": t_row["max_speed"],
                "total_vehicles": total_vehicles,
                "sensor_count": t_row["sensor_count"],
                "estimated_hourly_rail_passengers": est_hourly_passengers,
                "daily_corridor_rail_passengers": daily_corridor_pax,
                "daily_corridor_rail_passages": daily_corridor_psg,
                "daily_istanbul_rail_passengers": daily_city_pax,
            }
            hourly_rows.append(row_dict)
            daily_buckets[(date_str, corridor)].append(row_dict)

    with open(hourly_output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(hourly_rows[0].keys()))
        writer.writeheader()
        writer.writerows(hourly_rows)
    print(f"[OK] Saatlik ana veri seti olusturuldu: {hourly_output} ({len(hourly_rows):,} satir)")

    # Günlük özet tablosu oluşturma
    daily_rows = []
    for (date_str, corridor), hrs in sorted(daily_buckets.items()):
        first = hrs[0]
        rush_hrs = [h for h in hrs if h["is_rush_hour"] == 1]
        avg_spd_all = sum(h["avg_speed"] for h in hrs) / len(hrs)
        avg_spd_rush = sum(h["avg_speed"] for h in rush_hrs) / len(rush_hrs) if rush_hrs else avg_spd_all
        tot_veh = sum(h["total_vehicles"] for h in hrs)
        mean_temp = sum(float(h["temperature_2m"]) for h in hrs) / len(hrs)
        tot_precip = sum(float(h["precipitation"]) for h in hrs)
        tot_snow = sum(float(h["snowfall"]) for h in hrs)
        max_wind = max(float(h["wind_speed_10m"]) for h in hrs)

        daily_rows.append({
            "date": date_str,
            "year": first["year"],
            "month": first["month"],
            "day": first["day"],
            "day_of_week": first["day_of_week"],
            "day_name": first["day_name"],
            "corridor": corridor,
            "is_weekend": first["is_weekend"],
            "is_holiday": first["is_holiday"],
            "is_holiday_eve": first["is_holiday_eve"],
            "holiday_type": first["holiday_type"],
            "is_school_open": first["is_school_open"],
            "mean_temperature_2m": round(mean_temp, 2),
            "total_precipitation_mm": round(tot_precip, 2),
            "total_snowfall_cm": round(tot_snow, 2),
            "max_wind_speed_10m": round(max_wind, 2),
            "is_rainy_day": 1 if tot_precip >= 1.0 else 0,
            "is_snowy_day": 1 if tot_snow > 0.0 else 0,
            "daily_avg_speed": round(avg_spd_all, 2),
            "rush_hour_avg_speed": round(avg_spd_rush, 2),
            "daily_total_vehicles": tot_veh,
            "corridor_rail_passengers": first["daily_corridor_rail_passengers"],
            "corridor_rail_passages": first["daily_corridor_rail_passages"],
            "istanbul_total_rail_passengers": first["daily_istanbul_rail_passengers"],
        })

    with open(daily_output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(daily_rows[0].keys()))
        writer.writeheader()
        writer.writerows(daily_rows)
    print(f"[OK] Gunluk ana veri seti olusturuldu: {daily_output} ({len(daily_rows):,} satir)")


if __name__ == "__main__":
    build_datasets()
