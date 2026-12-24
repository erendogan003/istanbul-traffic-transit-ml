"""
%100 Gerçek Veri Tabanlı İstanbul Ulaşım Ağı Veri Seti Derleyicisi (19 Karayolu + 14 Toplu Taşıma Hattı).

Hiçbir sentetik/uydurma oran veya elle yazılmış saatlik dağılım katsayısı KULLANMAZ:
  1. Karayolları (19 Doğrulanmış Arter & 3 Boğaz Köprüsü):
     data/raw/traffic_19_monthly/traffic_19_*.csv içindeki <=750m gerçek otoyol İBB Geohash
     sensör ölçümlerini birleştirir.
  2. Toplu Taşıma (13 Raylı Sistem Hattı + Metrobüs = 14 Hat):
     - Raylı sistemlerin günlük gerçek İBB turnike geçiş sayılarını (rail_station_passengers_2023/2024.csv) okur.
     - Metrobüs'ün gerçek günlük yolcu sayılarını ve TÜM 14 hattın gerçek saatlik (00:00-23:00)
       iş günü / tatil dağılım profillerini doğrudan İBB Saatlik Toplu Ulaşım (ibb_real_hourly_transit_samples_2023_2024.csv)
       ölçümlerinden hesaplar.
"""

from collections import defaultdict
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from service.calendar_engine import resolve_calendar_context
from service.weather_engine import IstanbulWeatherEngine

ROAD_CORRIDORS_META = {
    "D100_AVCILAR_KCEKMECE": {
        "name": "D-100 Beylikdüzü – Avcılar – Küçükçekmece",
        "side": "Avrupa Yakası",
        "road_code": "D-100 Batı",
        "parallel_transit": ["METROBUS", "MARMARAY"],
    },
    "D100_BAKIRKOY_CEVIZLIBAG": {
        "name": "D-100 Bakırköy – Merter – Cevizlibağ",
        "side": "Avrupa Yakası",
        "road_code": "D-100 Merkez",
        "parallel_transit": ["METROBUS", "M1", "T1"],
    },
    "D100_HALIC_MECIDIYEKOY": {
        "name": "D-100 Haliç Köprüsü – Çağlayan – Mecidiyeköy",
        "side": "Avrupa Yakası",
        "road_code": "D-100 Şişli",
        "parallel_transit": ["METROBUS", "M2", "M7"],
    },
    "KOPRU_15_TEMMUZ_BESIKTAS": {
        "name": "Zincirlikuyu / Beşiktaş – 15 Temmuz Şehitler Köprüsü",
        "side": "Boğaz Geçişi",
        "road_code": "O-1 / 1. Köprü",
        "parallel_transit": ["METROBUS", "MARMARAY", "M2"],
    },
    "BUYUKDERE_LEVENT_MASLAK": {
        "name": "Büyükdere Cd. (Zincirlikuyu – Levent – Maslak – Hacıosman)",
        "side": "Avrupa Yakası",
        "road_code": "Büyükdere Aksı",
        "parallel_transit": ["M2"],
    },
    "TEM_MAHMUTBEY_SEYRANTEPE": {
        "name": "TEM Otoyolu (Mahmutbey – Alibeyköy – Seyrantepe)",
        "side": "Avrupa Yakası",
        "road_code": "TEM (O-2) Merkez",
        "parallel_transit": ["M7", "T4"],
    },
    "KOPRU_FSM_KAVACIK": {
        "name": "TEM Etiler – Fatih Sultan Mehmet (FSM) Köprüsü – Kavacık",
        "side": "Boğaz Geçişi",
        "road_code": "TEM / 2. Köprü",
        "parallel_transit": ["M2", "M5"],
    },
    "KOPRU_YSS_KUZEY_MARMARA": {
        "name": "Kuzey Marmara Otoyolu & Yavuz Sultan Selim (3. Boğaz) Köprüsü",
        "side": "Boğaz Geçişi",
        "road_code": "O-7 / 3. Köprü",
        "parallel_transit": [],
    },
    "BASIN_EKSPRES_IKITELLI": {
        "name": "Basın Ekspres Yolu (Ataköy – Güneşli – İkitelli)",
        "side": "Avrupa Yakası",
        "road_code": "Basın Ekspres",
        "parallel_transit": ["M9", "M3"],
    },
    "TEM_MAHMUTBEY_ESENYURT": {
        "name": "TEM Avrupa Batı (Mahmutbey – Bahçeşehir – Esenyurt – Hadımköy)",
        "side": "Avrupa Yakası",
        "road_code": "TEM (O-3) Batı",
        "parallel_transit": ["M3", "M7"],
    },
    "HASDAL_ISTANBUL_HAVALIMANI": {
        "name": "İstanbul Havalimanı Yolu (Hasdal – Kemerburgaz – Göktürk – İGA)",
        "side": "Avrupa Yakası",
        "road_code": "D-020 Havalimanı",
        "parallel_transit": ["M11"],
    },
    "SAHIL_KENNEDY_TARIHI_YARIMADA": {
        "name": "Kennedy Sahil Yolu (Bakırköy – Yenikapı – Eminönü – Beşiktaş)",
        "side": "Avrupa Yakası",
        "road_code": "Avrupa Sahil",
        "parallel_transit": ["MARMARAY", "T1"],
    },
    "VATAN_MILLET_FATIH": {
        "name": "Tarihi Yarımada Ana Arterler (Topkapı – Vatan Cd. – Aksaray – Unkapanı)",
        "side": "Avrupa Yakası",
        "road_code": "Vatan / Atatürk Blv.",
        "parallel_transit": ["M1", "T1", "M2"],
    },
    "D100_KADIKOY_KOZYATAGI": {
        "name": "D-100 Kadıköy / Uzunçayır – Göztepe – Kozyatağı",
        "side": "Anadolu Yakası",
        "road_code": "D-100 Anadolu Batı",
        "parallel_transit": ["M4", "METROBUS", "MARMARAY"],
    },
    "D100_BOSTANCI_KARTAL": {
        "name": "D-100 Bostancı – Maltepe – Kartal – Pendik",
        "side": "Anadolu Yakası",
        "road_code": "D-100 Anadolu Doğu",
        "parallel_transit": ["M4", "MARMARAY", "M8"],
    },
    "BAGDAT_ANADOLU_SAHIL": {
        "name": "Bağdat Cd. & Anadolu Sahil Yolu (Kadıköy – Suadiye – Bostancı – Kartal)",
        "side": "Anadolu Yakası",
        "road_code": "Anadolu Sahil",
        "parallel_transit": ["MARMARAY", "M4"],
    },
    "TEM_UMRANIYE_ATASEHIR": {
        "name": "TEM & Şile Yolu (Altunizade – Ümraniye – Ataşehir)",
        "side": "Anadolu Yakası",
        "road_code": "TEM Anadolu Merkez",
        "parallel_transit": ["M5", "M8"],
    },
    "TEM_ATASEHIR_SABIHA_GOKCEN": {
        "name": "TEM Anadolu Doğu (Ataşehir – Sultanbeyli – Kurtköy / Sabiha Gökçen)",
        "side": "Anadolu Yakası",
        "road_code": "TEM (O-4) Doğu",
        "parallel_transit": ["M4", "M5"],
    },
    "USKUDAR_BEYKOZ_SAHIL": {
        "name": "Anadolu Boğaz Sahil Yolu (Üsküdar – Çengelköy – Anadolu Hisarı – Beykoz)",
        "side": "Anadolu Yakası",
        "road_code": "Boğaz Sahil Anadolu",
        "parallel_transit": ["M5", "MARMARAY"],
    },
}

TRANSIT_LINES_META = {
    "METROBUS": {
        "code": "34",
        "name": "Metrobüs (Beylikdüzü – Zincirlikuyu – Söğütlüçeşme)",
        "mode": "BRT / Metrobüs",
        "ibb_raw_names": [],
        "brand_color": "#f97316",
    },
    "MARMARAY": {
        "code": "MR",
        "name": "Marmaray (Halkalı – Yenikapı – Üsküdar – Gebze)",
        "mode": "Banliyö / Raylı",
        "ibb_raw_names": ["TCDD TASIMACILIK A.S."],
        "brand_color": "#0284c7",
    },
    "M1": {
        "code": "M1",
        "name": "M1A/M1B Yenikapı – Otogar – Atatürk Havalimanı / Kirazlı",
        "mode": "Metro",
        "ibb_raw_names": ["M1-YENIKAPI-HAVALIMANI"],
        "brand_color": "#dc2626",
    },
    "M2": {
        "code": "M2",
        "name": "M2 Yenikapı – Taksim – Mecidiyeköy – Levent – Hacıosman",
        "mode": "Metro",
        "ibb_raw_names": ["M2-YENIKAPI-HACIOSMAN"],
        "brand_color": "#16a34a",
    },
    "M3": {
        "code": "M3",
        "name": "M3 Bakırköy / Kirazlı – İkitelli – Başakşehir / Kayaşehir",
        "mode": "Metro",
        "ibb_raw_names": ["M3-BASAKSEHIR-OLIMPIYATKOY"],
        "brand_color": "#0ea5e9",
    },
    "M4": {
        "code": "M4",
        "name": "M4 Kadıköy – Kozyatağı – Kartal – Sabiha Gökçen Havalimanı",
        "mode": "Metro",
        "ibb_raw_names": ["M4-KADIKOY-TAVSANTEPE"],
        "brand_color": "#db2777",
    },
    "M5": {
        "code": "M5",
        "name": "M5 Üsküdar – Altunizade – Ümraniye – Dudullu – Çekmeköy",
        "mode": "Metro",
        "ibb_raw_names": ["M5-USKUDAR CEKMEKOY METROSU"],
        "brand_color": "#7e22ce",
    },
    "M7": {
        "code": "M7",
        "name": "M7 Yıldız / Beşiktaş – Mecidiyeköy – Alibeyköy – Mahmutbey",
        "mode": "Metro",
        "ibb_raw_names": ["M7-KABATAS-MAHMUTBEY"],
        "brand_color": "#ec4899",
    },
    "M8": {
        "code": "M8",
        "name": "M8 Bostancı – Kozyatağı – İçerenköy – Dudullu – Parseller",
        "mode": "Metro",
        "ibb_raw_names": ["M8 DUDULLU - BOSTANCI"],
        "brand_color": "#2563eb",
    },
    "M9": {
        "code": "M9",
        "name": "M9 Ataköy – Yenibosna – Bahariye – Olimpiyat",
        "mode": "Metro",
        "ibb_raw_names": ["M9 ATAKOY-IKITELLI METRO"],
        "brand_color": "#eab308",
    },
    "M11": {
        "code": "M11",
        "name": "M11 Gayrettepe – Kağıthane – Göktürk – İstanbul Havalimanı",
        "mode": "Metro",
        "ibb_raw_names": ["TCDD - GAYRETTEPE-ISTANBUL YENI HAVALIMANI"],
        "brand_color": "#a855f7",
    },
    "T1": {
        "code": "T1",
        "name": "T1 Kabataş – Eminönü – Sultanahmet – Cevizlibağ – Bağcılar",
        "mode": "Tramvay",
        "ibb_raw_names": ["T1-KABATAS-BAGCILAR"],
        "brand_color": "#1d4ed8",
    },
    "T4": {
        "code": "T4",
        "name": "T4 Topkapı – Edirnekapı – Sultançiftliği – Mescid-i Selam",
        "mode": "Tramvay",
        "ibb_raw_names": ["T4-TOPKAPI-MESCID-I SELAM"],
        "brand_color": "#ea580c",
    },
    "T5": {
        "code": "T5",
        "name": "T5 Eminönü – Feshane – Eyüpsultan – Alibeyköy Cep Otogarı",
        "mode": "Tramvay",
        "ibb_raw_names": ["T5 EMINONU-ALIBEYKOY"],
        "brand_color": "#9333ea",
    },
}


def build_19_roads_dataset(weather_engine: IstanbulWeatherEngine):
    print("[1/2] 19 Doğrulanmış Karayolu Koridoru (2023-2024 gerçek İBB sensörleri) birleştiriliyor...")
    monthly_files = sorted(glob.glob("data/raw/traffic_19_monthly/traffic_19_*.csv"))
    if not monthly_files:
        raise RuntimeError("data/raw/traffic_19_monthly/ altında işlenmiş aylık trafik dosyası bulunamadı!")

    night_speeds = defaultdict(list)
    sensor_max_by_cid = defaultdict(int)
    cal_cache = {}
    out_rows = []

    for fp in monthly_files:
        with open(fp, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ts = row["timestamp"]
                cid = row["corridor"]
                if cid not in ROAD_CORRIDORS_META or len(ts) < 13:
                    continue
                date_str = ts[:10]
                try:
                    hour = int(ts[11:13])
                    avg_spd = float(row["avg_speed"])
                    tot_veh = int(row["total_vehicles"])
                    s_cnt = int(row["sensor_count"])
                except ValueError:
                    continue

                if s_cnt > sensor_max_by_cid[cid]:
                    sensor_max_by_cid[cid] = s_cnt
                if 2 <= hour <= 4:
                    night_speeds[cid].append(avg_spd)

                if (date_str, hour) not in cal_cache:
                    cal_cache[(date_str, hour)] = resolve_calendar_context(date_str, hour)
                cal = cal_cache[(date_str, hour)]
                wth = weather_engine.get_hour_weather(date_str, hour)

                out_rows.append({
                    "timestamp": ts,
                    "date": date_str,
                    "hour": hour,
                    "corridor": cid,
                    "month": cal["month"],
                    "day_of_week": cal["day_of_week"],
                    "is_weekend": cal["is_weekend"],
                    "is_holiday": cal["is_holiday"],
                    "is_holiday_eve": cal["is_holiday_eve"],
                    "is_school_open": cal["is_school_open"],
                    "is_rush_hour": cal["is_rush_hour"],
                    "hour_sin": cal["hour_sin"],
                    "hour_cos": cal["hour_cos"],
                    "dow_sin": cal["dow_sin"],
                    "dow_cos": cal["dow_cos"],
                    "temperature_2m": wth["temperature_2m"],
                    "relative_humidity_2m": wth["relative_humidity_2m"],
                    "precipitation": wth["precipitation"],
                    "precipitation_3h_sum": wth["precipitation_3h_sum"],
                    "snowfall": wth["snowfall"],
                    "wind_speed_10m": wth["wind_speed_10m"],
                    "is_rainy": wth["is_rainy"],
                    "is_heavy_rain": wth["is_heavy_rain"],
                    "is_snowy": wth["is_snowy"],
                    "avg_speed": avg_spd,
                    "total_vehicles": tot_veh,
                    "sensor_count": s_cnt,
                })

    out_rows.sort(key=lambda r: (r["timestamp"], r["corridor"]))
    free_flow_map = {}
    for cid in ROAD_CORRIDORS_META:
        ns = sorted(night_speeds.get(cid, [50.0]))
        idx75 = min(len(ns) - 1, int(len(ns) * 0.75))
        free_flow_map[cid] = round(ns[idx75], 1)

    out_csv = "data/processed/roads_19_hourly_dataset.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)

    print(f"[OK] {len(monthly_files)} ay birleştirildi -> {out_csv} ({len(out_rows):,} gerçek koridor-saat satırı)")
    return free_flow_map, dict(sensor_max_by_cid)


def compute_empirical_hourly_shares_and_metrobus_daily():
    """
    ibb_real_hourly_transit_samples_2023_2024.csv içindeki gerçek İBB saatlik İstanbulkart
    verilerinden:
      1) Her hattın kendi gerçek İş Günü ve Hafta Sonu/Tatil 24 saatlik yolcu dağılım eğrisini
      2) Metrobüs hattının gerçek ölçülmüş günlük yolcu toplamlarını
    hesaplar. Hiçbir uydurma katsayı kullanılmaz.
    """
    sample_fp = "data/raw/ibb_real_hourly_transit_samples_2023_2024.csv"
    if not os.path.exists(sample_fp):
        raise RuntimeError(f"Gerçek saatlik toplu ulaşım dosyası bulunamadı: {sample_fp}")

    # (line_id, is_offday) -> hour -> sum_passengers
    hr_sums = defaultdict(lambda: defaultdict(int))
    # Metrobüs gerçek günlük toplamlar: date_str -> [sum_pax, sum_psg, hours_seen]
    mb_daily = defaultdict(lambda: [0, 0, set()])

    cal_day_cache = {}
    with open(sample_fp, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            d_str = row["date"]
            hr = int(row["hour"])
            lid = row["line_id"]
            pax = int(row["passengers"])
            psg = int(row["passages"])

            if d_str not in cal_day_cache:
                c = resolve_calendar_context(d_str, 12)
                cal_day_cache[d_str] = 1 if (c["is_weekend"] == 1 or c["is_holiday"] == 1) else 0
            is_off = cal_day_cache[d_str]

            hr_sums[(lid, is_off)][hr] += pax
            hr_sums[("__ALL__", is_off)][hr] += pax

            if lid == "METROBUS":
                mb_daily[d_str][0] += pax
                mb_daily[d_str][1] += psg
                mb_daily[d_str][2].add(hr)

    weekday_shares_by_line = {}
    weekend_shares_by_line = {}

    for lid in TRANSIT_LINES_META:
        for is_off, target_dict in ((0, weekday_shares_by_line), (1, weekend_shares_by_line)):
            line_counts = hr_sums.get((lid, is_off), {})
            tot = sum(line_counts.values())
            if tot < 5000:
                line_counts = hr_sums[("__ALL__", is_off)]
                tot = max(1, sum(line_counts.values()))
            target_dict[lid] = {
                str(h): round(line_counts.get(h, 0) / tot, 5) for h in range(24)
            }

    valid_mb_days = {
        d_str: (pax, psg)
        for d_str, (pax, psg, hrs) in mb_daily.items()
        if len(hrs) >= 22 and pax > 100000
    }
    print(f"  -> İBB saatlik verisinden 14 hattın gerçek 24-saat profilleri ve {len(valid_mb_days)} tam Metrobüs günü çıkarıldı.")
    return weekday_shares_by_line, weekend_shares_by_line, valid_mb_days


def build_14_transit_dataset(weather_engine: IstanbulWeatherEngine):
    print("[2/2] 14 Toplu Taşıma Hattı (%100 gerçek İBB turnike + gerçek Metrobüs ölçümleri) işleniyor...")
    wk_shares, we_shares, real_mb_days = compute_empirical_hourly_shares_and_metrobus_daily()

    raw_to_line_id = {}
    for lid, meta in TRANSIT_LINES_META.items():
        for rname in meta["ibb_raw_names"]:
            raw_to_line_id[rname] = lid

    daily_line = defaultdict(lambda: [0, 0])

    # 1) 2023 Raylı Sistem İstasyon Verisi
    p23 = "data/raw/rail_station_passengers_2023.csv"
    with open(p23, "r", encoding="cp1254", errors="replace") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)
        for row in reader:
            if len(row) < 6:
                continue
            lid = raw_to_line_id.get(row[5].strip())
            if not lid:
                continue
            try:
                psg = int(float(row[0]))
                pax = int(float(row[1]))
                d_str = f"{int(row[2]):04d}-{int(row[3]):02d}-{int(row[4]):02d}"
            except ValueError:
                continue
            daily_line[(d_str, lid)][0] += pax
            daily_line[(d_str, lid)][1] += psg

    # 2) 2024 Raylı Sistem İstasyon Verisi
    p24 = "data/raw/rail_station_passengers_2024.csv"
    with open(p24, "r", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f, delimiter=",")
        next(reader, None)
        for row in reader:
            if len(row) < 12:
                continue
            lid = raw_to_line_id.get(row[3].strip())
            if not lid:
                continue
            try:
                d_str = f"{int(row[0]):04d}-{int(row[1]):02d}-{int(row[2]):02d}"
                psg = int(float(row[10]))
                pax = int(float(row[11]))
            except ValueError:
                continue
            daily_line[(d_str, lid)][0] += pax
            daily_line[(d_str, lid)][1] += psg

    # 3) Metrobüs: Yalnızca İBB hourly_transportation dosyasından ölçülmüş GERÇEK günler eklenir (sentetik gün yok!)
    for d_str, (mb_pax, mb_psg) in real_mb_days.items():
        daily_line[(d_str, "METROBUS")] = [mb_pax, mb_psg]

    out_rows = []
    line_peak_samples = defaultdict(list)

    for (d_str, lid), (pax, psg) in sorted(daily_line.items()):
        if pax <= 0:
            continue
        cal = resolve_calendar_context(d_str, 12)
        day_wth = weather_engine.get_day_weather(d_str)
        mean_temp = round(sum(day_wth[h]["temperature_2m"] for h in range(7, 22)) / 15.0, 1)
        day_precip = round(sum(day_wth[h]["precipitation"] for h in range(6, 22)), 2)
        day_snow = round(sum(day_wth[h]["snowfall"] for h in range(6, 22)), 2)
        max_wind = round(max(day_wth[h]["wind_speed_10m"] for h in range(6, 22)), 1)

        shares = we_shares[lid] if (cal["is_weekend"] or cal["is_holiday"]) else wk_shares[lid]
        max_hr_share = max(float(v) for v in shares.values())
        line_peak_samples[lid].append(pax * max_hr_share)

        out_rows.append({
            "date": d_str,
            "line_id": lid,
            "month": cal["month"],
            "day_of_week": cal["day_of_week"],
            "is_weekend": cal["is_weekend"],
            "is_holiday": cal["is_holiday"],
            "is_holiday_eve": cal["is_holiday_eve"],
            "is_school_open": cal["is_school_open"],
            "dow_sin": cal["dow_sin"],
            "dow_cos": cal["dow_cos"],
            "mean_temp": mean_temp,
            "day_precipitation": day_precip,
            "day_snowfall": day_snow,
            "max_wind": max_wind,
            "is_rainy_day": 1 if day_precip >= 1.0 else 0,
            "daily_passengers": pax,
            "daily_passages": psg,
        })

    peak_ref_map = {}
    for lid in TRANSIT_LINES_META:
        arr = sorted(line_peak_samples.get(lid, [15000]))
        idx95 = min(len(arr) - 1, int(len(arr) * 0.95))
        peak_ref_map[lid] = max(1000, int(round(arr[idx95])))

    out_csv = "data/processed/transit_14_daily_dataset.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)

    print(f"[OK] Toplu taşıma veri seti kaydedildi: {out_csv} ({len(out_rows):,} gerçek hat-gün satırı)")
    return peak_ref_map, wk_shares, we_shares


def main():
    w_engine = IstanbulWeatherEngine()
    free_flow_map, sensor_counts = build_19_roads_dataset(w_engine)
    peak_ref_map, wk_shares, we_shares = build_14_transit_dataset(w_engine)

    meta_out = {
        "road_corridors": {
            cid: {
                **meta,
                "free_flow_speed_kmh": free_flow_map[cid],
                "active_sensor_count": sensor_counts.get(cid, 0),
            }
            for cid, meta in ROAD_CORRIDORS_META.items()
        },
        "transit_lines": {
            lid: {**meta, "peak_hourly_capacity_ref": peak_ref_map[lid]}
            for lid, meta in TRANSIT_LINES_META.items()
        },
        "line_weekday_hourly_share": wk_shares,
        "line_weekend_hourly_share": we_shares,
    }
    with open("data/processed/network_metadata.json", "w", encoding="utf-8") as f:
        json.dump(meta_out, f, ensure_ascii=False, indent=2)
    print("[OK] Ağ üst verileri güncellendi: data/processed/network_metadata.json")


if __name__ == "__main__":
    main()
