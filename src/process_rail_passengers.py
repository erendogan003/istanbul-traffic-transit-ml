"""
İBB 2023 ve 2024 Yılı Raylı Sistemler İstasyon Bazlı Yolcu ve Yolculuk Sayıları
(rail_station_passengers_2023.csv ve rail_station_passengers_2024.csv)
veri setlerini okur, 4 ana çalışma koridoruna (Mecidiyeköy-Şişli, Beşiktaş, Kadıköy, Bakırköy-Zeytinburnu)
ve İstanbul geneline göre birleştirerek temiz bir tablo üretir.
"""

from collections import defaultdict
import csv
import os

TOWN_MAP = {
    "ŞİŞLİ": "MECIDIYEKOY_SISLI",
    "SISLI": "MECIDIYEKOY_SISLI",
    "KAĞITHANE": "MECIDIYEKOY_SISLI",
    "KAGITHANE": "MECIDIYEKOY_SISLI",
    "BEŞİKTAŞ": "BESIKTAS_KOPRU",
    "BESIKTAS": "BESIKTAS_KOPRU",
    "KADIKÖY": "KADIKOY_GOZTEPE",
    "KADIKOY": "KADIKOY_GOZTEPE",
    "ÜSKÜDAR": "KADIKOY_GOZTEPE",
    "USKUDAR": "KADIKOY_GOZTEPE",
    "ATAŞEHİR": "KADIKOY_GOZTEPE",
    "ATASEHIR": "KADIKOY_GOZTEPE",
    "BAKIRKÖY": "BAKIRKOY_CEVIZLIBAG",
    "BAKIRKOY": "BAKIRKOY_CEVIZLIBAG",
    "ZEYTİNBURNU": "BAKIRKOY_CEVIZLIBAG",
    "ZEYTINBURNU": "BAKIRKOY_CEVIZLIBAG",
    "BAHÇELİEVLER": "BAKIRKOY_CEVIZLIBAG",
    "BAHCELIEVLER": "BAKIRKOY_CEVIZLIBAG",
}


def normalize_town(raw_town: str) -> str:
    t = raw_town.strip().upper()
    if "L" in t and ("Ş" in t or "S" in t) and len(t) <= 6 and t.startswith(("Ş", "S")):
        return "MECIDIYEKOY_SISLI"
    if "BE" in t and "KTA" in t:
        return "BESIKTAS_KOPRU"
    if "KADIK" in t or "SK" in t and "DAR" in t or "ATA" in t and "EH" in t:
        return "KADIKOY_GOZTEPE"
    if "BAKIRK" in t or "ZEYT" in t or "BAH" in t and "EL" in t:
        return "BAKIRKOY_CEVIZLIBAG"
    return TOWN_MAP.get(t, "")


def process_rail_datasets():
    # (date_str, corridor) -> [passengers, passages]
    corridor_daily = defaultdict(lambda: [0, 0])
    city_daily = defaultdict(lambda: [0, 0])

    # 1) 2023 Dosyası (; ile ayrılmış)
    p2023 = "data/raw/rail_station_passengers_2023.csv"
    if os.path.exists(p2023):
        print(f"[PROCESS] {p2023} okunuyor...")
        with open(p2023, "r", encoding="cp1254", errors="replace") as f:
            reader = csv.reader(f, delimiter=";")
            header = next(reader, None)
            # passage_cnt;passanger_cnt;transaction_year;transaction_month;transaction_day;line;station_name;station_number;town;longitude;latitude
            for row in reader:
                if len(row) < 9:
                    continue
                try:
                    psg = int(float(row[0]))
                    pax = int(float(row[1]))
                    yr = int(row[2])
                    mn = int(row[3])
                    dy = int(row[4])
                except ValueError:
                    continue
                date_str = f"{yr:04d}-{mn:02d}-{dy:02d}"
                city_daily[date_str][0] += pax
                city_daily[date_str][1] += psg

                corridor = normalize_town(row[8])
                if corridor:
                    corridor_daily[(date_str, corridor)][0] += pax
                    corridor_daily[(date_str, corridor)][1] += psg

    # 2) 2024 Dosyası (, ile ayrılmış)
    p2024 = "data/raw/rail_station_passengers_2024.csv"
    if os.path.exists(p2024):
        print(f"[PROCESS] {p2024} okunuyor...")
        with open(p2024, "r", encoding="utf-8-sig", errors="replace") as f:
            reader = csv.reader(f, delimiter=",")
            header = next(reader, None)
            # transaction_year,transaction_month,transaction_day,line,station_name,station_number,terminal_number,town,longitude,latitude,passage_cnt,passanger_cnt
            for row in reader:
                if len(row) < 12:
                    continue
                try:
                    yr = int(row[0])
                    mn = int(row[1])
                    dy = int(row[2])
                    psg = int(float(row[10]))
                    pax = int(float(row[11]))
                except ValueError:
                    continue
                date_str = f"{yr:04d}-{mn:02d}-{dy:02d}"
                city_daily[date_str][0] += pax
                city_daily[date_str][1] += psg

                corridor = normalize_town(row[7])
                if corridor:
                    corridor_daily[(date_str, corridor)][0] += pax
                    corridor_daily[(date_str, corridor)][1] += psg

    out_path = "data/raw/ibb_rail_corridors_daily_2023_2024.csv"
    out_rows = []
    for (date_str, corridor), (pax, psg) in sorted(corridor_daily.items()):
        c_pax, c_psg = city_daily.get(date_str, [0, 0])
        out_rows.append({
            "date": date_str,
            "corridor": corridor,
            "corridor_rail_passengers": pax,
            "corridor_rail_passages": psg,
            "istanbul_total_rail_passengers": c_pax,
            "istanbul_total_rail_passages": c_psg,
        })

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "date",
                "corridor",
                "corridor_rail_passengers",
                "corridor_rail_passages",
                "istanbul_total_rail_passengers",
                "istanbul_total_rail_passages",
            ],
        )
        writer.writeheader()
        writer.writerows(out_rows)

    print(f"[OK] Rayli sistem koridor verisi kaydedildi: {out_path} ({len(out_rows):,} satir)")


if __name__ == "__main__":
    process_rail_datasets()
