"""
Senaryo Tabanlı Trafik ve Toplu Taşıma Tahmin & Karar Destek Sistemi:
Eğitilmiş Gradient Boosting (GBDT) modellerini (models/trained_models.json) kullanarak;
kullanıcının seçtiği koridor, gün, saat, hava durumu (yağmur, kar, sıcaklık, rüzgâr) ve
takvim durumuna (okul açık/kapalı, resmi tatil, bayram arifesi) göre:
  1) Tahmini Ortalama Trafik Hızı (km/s)
  2) Tahmini Saatlik Araç Geçiş Yoğunluğu (araç/saat)
  3) Tahmini Saatlik Raylı Sistem / Toplu Taşıma Yolcu Yoğunluğu (yolcu/saat)
  4) "Özel Araç mı, Toplu Taşıma mı?" Karar Önerisi
üretir ve örnek senaryoları karşılaştırmalı tablo olarak raporlar.

Kullanım:
  python src/predict_scenario.py
  python src/predict_scenario.py --corridor MECIDIYEKOY_SISLI --hour 18 --dow 4 --rain 6.5 --school 1
"""

import argparse
from collections import defaultdict
import csv
import json
import math
import os


def predict_tree_dict(node: dict, x: list) -> float:
    while not node["leaf"]:
        if x[node["f"]] <= node["th"]:
            node = node["L"]
        else:
            node = node["R"]
    return node["val"]


def predict_gbdt_dict(model_dict: dict, x: list) -> float:
    s = model_dict["init_mean"]
    lr = model_dict["learning_rate"]
    for tree in model_dict["trees"]:
        s += lr * predict_tree_dict(tree, x)
    return s


def load_historical_baselines():
    """
    Her (corridor, is_weekend, hour) kombinasyonu için geçmiş ortalama hız, araç ve yolcu
    değerlerini yükler; senaryo tahmininde lag_1h / lag_24h / lag_168h referansı olarak kullanılır.
    """
    baselines = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
    path = "data/processed/istanbul_traffic_transport_master_2023_2024.csv"
    with open(path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r["corridor"], int(r["is_weekend"]), int(r["hour"]))
            b = baselines[key]
            b[0] += float(r["avg_speed"])
            b[1] += float(r["total_vehicles"])
            b[2] += float(r["estimated_hourly_rail_passengers"])
            b[3] += 1
    out = {}
    for k, (s_spd, s_veh, s_pax, cnt) in baselines.items():
        out[k] = (s_spd / cnt, s_veh / cnt, s_pax / cnt)
    return out


def evaluate_scenario(
    models: dict,
    baselines: dict,
    corridor: str,
    hour: int,
    day_of_week: int,
    month: int,
    temp_c: float,
    rain_mm: float,
    snow_cm: float,
    wind_kmh: float,
    is_holiday: int,
    is_holiday_eve: int,
    is_school_open: int,
):
    is_weekend = 1 if day_of_week >= 5 else 0
    is_rush_hour = 1 if (7 <= hour <= 10 or 17 <= hour <= 20) else 0
    is_rainy = 1 if rain_mm >= 0.1 else 0
    is_heavy_rain = 1 if rain_mm >= 2.5 else 0
    is_snowy = 1 if snow_cm > 0.0 else 0

    prev_hour = (hour - 1) % 24
    lag24_spd, lag24_veh, lag24_pax = baselines.get((corridor, is_weekend, hour), (30.0, 2000.0, 15000.0))
    lag1_spd, lag1_veh, lag1_pax = baselines.get((corridor, is_weekend, prev_hour), (lag24_spd, lag24_veh, lag24_pax))

    # Yağmur, tatil ve okul durumunun bir önceki saat (lag_1h) üzerindeki gerçekçi zincirleme etkisi
    if is_heavy_rain or is_snowy:
        lag1_spd *= 0.87
        lag1_pax *= 1.08
    elif is_rainy:
        lag1_spd *= 0.93
        lag1_pax *= 1.04

    if is_holiday:
        lag1_spd *= 1.24
        lag24_spd *= 1.18
        lag1_pax *= 0.72
        lag24_pax *= 0.72
    elif is_holiday_eve:
        lag1_spd *= 0.92
        lag1_veh *= 1.12
    elif not is_weekend and not is_school_open:
        lag1_spd *= 1.09
        lag24_spd *= 1.08
        lag1_pax *= 0.85
        lag24_pax *= 0.85

    hour_sin = round(math.sin(2 * math.pi * hour / 24.0), 4)
    hour_cos = round(math.cos(2 * math.pi * hour / 24.0), 4)
    dow_sin = round(math.sin(2 * math.pi * day_of_week / 7.0), 4)
    dow_cos = round(math.cos(2 * math.pi * day_of_week / 7.0), 4)
    humidity = 85.0 if is_rainy or is_snowy else 62.0

    x = [
        lag1_spd,
        lag24_spd,
        lag24_spd,
        lag1_veh,
        lag24_veh,
        lag1_pax,
        lag24_pax,
        float(hour),
        hour_sin,
        hour_cos,
        float(day_of_week),
        dow_sin,
        dow_cos,
        float(month),
        float(is_rush_hour),
        float(is_weekend),
        float(is_holiday),
        float(is_holiday_eve),
        float(is_school_open),
        float(temp_c),
        humidity,
        float(rain_mm),
        float(rain_mm),
        float(snow_cm),
        float(wind_kmh),
        float(is_rainy),
        float(is_heavy_rain),
        float(is_snowy),
        1.0 if corridor == "MECIDIYEKOY_SISLI" else 0.0,
        1.0 if corridor == "BESIKTAS_KOPRU" else 0.0,
        1.0 if corridor == "KADIKOY_GOZTEPE" else 0.0,
        1.0 if corridor == "BAKIRKOY_CEVIZLIBAG" else 0.0,
    ]

    pred_speed = max(5.0, predict_gbdt_dict(models["targets"]["avg_speed"]["gbdt"], x))
    pred_vehicles = max(100, int(round(predict_gbdt_dict(models["targets"]["total_vehicles"]["gbdt"], x))))
    pred_passengers = max(200, int(round(predict_gbdt_dict(models["targets"]["estimated_hourly_rail_passengers"]["gbdt"], x))))

    # Karar Önerisi ("Özel Araç mı, Toplu Taşıma mı?")
    if pred_speed < 23.0:
        congestion_level = "ÇOK YÜKSEK (Kilitlenme Riski)"
        recommendation = "KESİNLİKLE TOPLU TAŞIMA (Metro / Metrobüs / Marmaray)"
    elif pred_speed < 30.0:
        congestion_level = "YÜKSEK (Yoğun Akıcı)"
        recommendation = "TOPLU TAŞIMA ÖNERİLİR (Raylı Sistem Avantajlı)"
    elif pred_speed < 38.0:
        congestion_level = "ORTA (Normal Akış)"
        recommendation = "HER İKİSİ DE UYGUN (Konfora Göre Seçim)"
    else:
        congestion_level = "DÜŞÜK (Açık Trafik)"
        recommendation = "ÖZEL ARAÇ AVANTAJLI (Hızlı Karayolu Akışı)"

    return {
        "corridor": corridor,
        "hour": f"{hour:02d}:00",
        "pred_speed_kmh": round(pred_speed, 2),
        "pred_vehicles_per_hour": pred_vehicles,
        "pred_rail_passengers_per_hour": pred_passengers,
        "congestion_level": congestion_level,
        "recommendation": recommendation,
    }


def run_benchmark_scenarios():
    with open("models/trained_models.json", "r", encoding="utf-8") as f:
        models = json.load(f)
    baselines = load_historical_baselines()

    scenarios = [
        {
            "name": "1. Açık Hava - Cuma Akşamı İş Çıkışı (Okul Açık)",
            "corridor": "MECIDIYEKOY_SISLI",
            "hour": 18, "day_of_week": 4, "month": 10,
            "temp_c": 19.0, "rain_mm": 0.0, "snow_cm": 0.0, "wind_kmh": 14.0,
            "is_holiday": 0, "is_holiday_eve": 0, "is_school_open": 1,
        },
        {
            "name": "2. Sağanak Yağmurlu Cuma Akşamı İş Çıkışı (Okul Açık)",
            "corridor": "MECIDIYEKOY_SISLI",
            "hour": 18, "day_of_week": 4, "month": 11,
            "temp_c": 11.0, "rain_mm": 6.5, "snow_cm": 0.0, "wind_kmh": 32.0,
            "is_holiday": 0, "is_holiday_eve": 0, "is_school_open": 1,
        },
        {
            "name": "3. Yaz Tatili (Okullar Kapalı) Cuma Akşamı İş Çıkışı",
            "corridor": "MECIDIYEKOY_SISLI",
            "hour": 18, "day_of_week": 4, "month": 7,
            "temp_c": 29.0, "rain_mm": 0.0, "snow_cm": 0.0, "wind_kmh": 15.0,
            "is_holiday": 0, "is_holiday_eve": 0, "is_school_open": 0,
        },
        {
            "name": "4. Resmi Tatil / Bayram Günü Öğleden Sonra",
            "corridor": "MECIDIYEKOY_SISLI",
            "hour": 18, "day_of_week": 4, "month": 4,
            "temp_c": 18.0, "rain_mm": 0.0, "snow_cm": 0.0, "wind_kmh": 12.0,
            "is_holiday": 1, "is_holiday_eve": 0, "is_school_open": 0,
        },
        {
            "name": "5. Kadıköy-Göztepe Yağmurlu Pazartesi Sabah Zirve Saat (08:00)",
            "corridor": "KADIKOY_GOZTEPE",
            "hour": 8, "day_of_week": 0, "month": 11,
            "temp_c": 10.0, "rain_mm": 4.2, "snow_cm": 0.0, "wind_kmh": 28.0,
            "is_holiday": 0, "is_holiday_eve": 0, "is_school_open": 1,
        },
        {
            "name": "6. Beşiktaş-Köprü Bağlantısı Bayram Arifesi Akşamüstü (17:00)",
            "corridor": "BESIKTAS_KOPRU",
            "hour": 17, "day_of_week": 1, "month": 4,
            "temp_c": 17.0, "rain_mm": 0.0, "snow_cm": 0.0, "wind_kmh": 16.0,
            "is_holiday": 0, "is_holiday_eve": 1, "is_school_open": 0,
        },
    ]

    results = []
    print("=" * 105)
    print("İSTANBUL ŞEHİR İÇİ TRAFİK VE TOPLU TAŞIMA YOĞUNLUĞU SENARYO TAHMİN SİSTEMİ")
    print("=" * 105)
    for sc in scenarios:
        s_copy = dict(sc)
        s_name = s_copy.pop("name")
        res = evaluate_scenario(models, baselines, **s_copy)
        res["scenario_name"] = s_name
        results.append(res)
        print(f"\n▶ {s_name} [{res['corridor']} | Saat {res['hour']}]")
        print(f"   • Tahmini Trafik Hızı        : {res['pred_speed_kmh']:.2f} km/s  ({res['congestion_level']})")
        print(f"   • Tahmini Araç Yoğunluğu     : {res['pred_vehicles_per_hour']:,} araç/saat")
        print(f"   • Tahmini Raylı Sistem Yolcu : {res['pred_rail_passengers_per_hour']:,} yolcu/saat")
        print(f"   • Ulaşım Tercih Önerisi      : {res['recommendation']}")

    os.makedirs("reports", exist_ok=True)
    with open("reports/scenario_predictions.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    with open("reports/scenario_predictions.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "scenario_name",
                "corridor",
                "hour",
                "pred_speed_kmh",
                "pred_vehicles_per_hour",
                "pred_rail_passengers_per_hour",
                "congestion_level",
                "recommendation",
            ],
        )
        writer.writeheader()
        writer.writerows(results)
    print("\n[OK] Senaryo tahminleri reports/scenario_predictions.csv dosyasina kaydedildi.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--corridor", type=str, default="")
    parser.add_argument("--hour", type=int, default=18)
    parser.add_argument("--dow", type=int, default=4)
    parser.add_argument("--month", type=int, default=11)
    parser.add_argument("--temp", type=float, default=12.0)
    parser.add_argument("--rain", type=float, default=5.0)
    parser.add_argument("--snow", type=float, default=0.0)
    parser.add_argument("--wind", type=float, default=25.0)
    parser.add_argument("--holiday", type=int, default=0)
    parser.add_argument("--eve", type=int, default=0)
    parser.add_argument("--school", type=int, default=1)
    args = parser.parse_args()

    if args.corridor:
        with open("models/trained_models.json", "r", encoding="utf-8") as f:
            models = json.load(f)
        baselines = load_historical_baselines()
        r = evaluate_scenario(
            models, baselines,
            corridor=args.corridor, hour=args.hour, day_of_week=args.dow,
            month=args.month, temp_c=args.temp, rain_mm=args.rain,
            snow_cm=args.snow, wind_kmh=args.wind, is_holiday=args.holiday,
            is_holiday_eve=args.eve, is_school_open=args.school,
        )
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        run_benchmark_scenarios()
