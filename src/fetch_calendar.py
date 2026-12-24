"""
2023 ve 2024 Yılları Resmi Tatiller, Dini Bayramlar, Hafta Sonları ve
MEB Okul Açık/Kapalı Dönemleri Takvim Veri Seti Üreticisi.
"""

import csv
import os
from datetime import date, datetime, timedelta

# 2023 ve 2024 Resmi Tatiller ve Dini Bayramlar (Arife günleri dahil)
SPECIAL_DAYS = {
    # --- 2023 ---
    date(2023, 1, 1): ("Yilbasi", "Resmi Tatil", 1, 0),
    date(2023, 4, 20): ("Ramazan Bayrami Arifesi", "Arife", 0, 1),
    date(2023, 4, 21): ("Ramazan Bayrami 1. Gun", "Dini Bayram", 1, 0),
    date(2023, 4, 22): ("Ramazan Bayrami 2. Gun", "Dini Bayram", 1, 0),
    date(2023, 4, 23): ("Ramazan Bayrami 3. Gun / 23 Nisan", "Resmi ve Dini Tatil", 1, 0),
    date(2023, 5, 1): ("Emek ve Dayanisma Gunu", "Resmi Tatil", 1, 0),
    date(2023, 5, 19): ("Ataturk'u Anma, Genclik ve Spor Bayrami", "Resmi Tatil", 1, 0),
    date(2023, 6, 27): ("Kurban Bayrami Arifesi", "Arife", 0, 1),
    date(2023, 6, 28): ("Kurban Bayrami 1. Gun", "Dini Bayram", 1, 0),
    date(2023, 6, 29): ("Kurban Bayrami 2. Gun", "Dini Bayram", 1, 0),
    date(2023, 6, 30): ("Kurban Bayrami 3. Gun", "Dini Bayram", 1, 0),
    date(2023, 7, 1): ("Kurban Bayrami 4. Gun", "Dini Bayram", 1, 0),
    date(2023, 7, 15): ("Demokrasi ve Milli Birlik Gunu", "Resmi Tatil", 1, 0),
    date(2023, 8, 30): ("Zafer Bayrami", "Resmi Tatil", 1, 0),
    date(2023, 10, 29): ("Cumhuriyet Bayrami", "Resmi Tatil", 1, 0),

    # --- 2024 ---
    date(2024, 1, 1): ("Yilbasi", "Resmi Tatil", 1, 0),
    date(2024, 4, 8): ("Ramazan Bayrami Onyasi (Idari Izin)", "Idari Tatil", 1, 0),
    date(2024, 4, 9): ("Ramazan Bayrami Arifesi", "Arife", 0, 1),
    date(2024, 4, 10): ("Ramazan Bayrami 1. Gun", "Dini Bayram", 1, 0),
    date(2024, 4, 11): ("Ramazan Bayrami 2. Gun", "Dini Bayram", 1, 0),
    date(2024, 4, 12): ("Ramazan Bayrami 3. Gun", "Dini Bayram", 1, 0),
    date(2024, 4, 23): ("Ulusal Egemenlik ve Cocuk Bayrami", "Resmi Tatil", 1, 0),
    date(2024, 5, 1): ("Emek ve Dayanisma Gunu", "Resmi Tatil", 1, 0),
    date(2024, 5, 19): ("Ataturk'u Anma, Genclik ve Spor Bayrami", "Resmi Tatil", 1, 0),
    date(2024, 6, 15): ("Kurban Bayrami Arifesi", "Arife", 0, 1),
    date(2024, 6, 16): ("Kurban Bayrami 1. Gun", "Dini Bayram", 1, 0),
    date(2024, 6, 17): ("Kurban Bayrami 2. Gun", "Dini Bayram", 1, 0),
    date(2024, 6, 18): ("Kurban Bayrami 3. Gun", "Dini Bayram", 1, 0),
    date(2024, 6, 19): ("Kurban Bayrami 4. Gun", "Dini Bayram", 1, 0),
    date(2024, 6, 20): ("Kurban Bayrami Sonrasi (Idari Izin)", "Idari Tatil", 1, 0),
    date(2024, 6, 21): ("Kurban Bayrami Sonrasi (Idari Izin)", "Idari Tatil", 1, 0),
    date(2024, 7, 15): ("Demokrasi ve Milli Birlik Gunu", "Resmi Tatil", 1, 0),
    date(2024, 8, 30): ("Zafer Bayrami", "Resmi Tatil", 1, 0),
    date(2024, 10, 28): ("Cumhuriyet Bayrami Arifesi", "Arife", 0, 1),
    date(2024, 10, 29): ("Cumhuriyet Bayrami", "Resmi Tatil", 1, 0),
}


def is_school_open(d: date) -> int:
    """
    MEB 2022-2023, 2023-2024 ve 2024-2025 takvimlerine göre
    İstanbul'da okulların açık olduğu günleri (1) ve kapalı olduğu günleri (0) döndürür.
    """
    # Hafta sonu veya resmi tatil/idari tatil ise okullar kapalıdır
    if d.weekday() >= 5:
        return 0
    if d in SPECIAL_DAYS and SPECIAL_DAYS[d][2] == 1:
        return 0

    # 2022-2023 Eğitim Öğretim Yılı (2023'e sarkan kısım)
    # Yarıyıl tatili + 6 Şubat depremi sebebiyle İstanbul'da okullar 20 Şubat 2023'te açıldı
    if date(2023, 1, 23) <= d <= date(2023, 2, 19):
        return 0
    # 2023 Nisan ara tatili (Ramazan bayramı ile birleşti: 17-20 Nisan 2023)
    if date(2023, 4, 17) <= d <= date(2023, 4, 20):
        return 0
    # 2023 Yaz tatili: 16 Haziran 2023 Cuma karneler verildi -> 19 Haziran - 8 Eylül 2023 kapalı
    if date(2023, 6, 17) <= d <= date(2023, 9, 10):
        return 0

    # 2023-2024 Eğitim Öğretim Yılı (11 Eylül 2023 - 14 Haziran 2024)
    # 1. Ara Tatil: 13 - 17 Kasım 2023
    if date(2023, 11, 13) <= d <= date(2023, 11, 17):
        return 0
    # Yarıyıl Tatili (Sömestr): 22 Ocak - 2 Şubat 2024
    if date(2024, 1, 22) <= d <= date(2024, 2, 2):
        return 0
    # 2. Ara Tatil: 8 - 12 Nisan 2024 (Ramazan Bayramı haftası)
    if date(2024, 4, 8) <= d <= date(2024, 4, 12):
        return 0
    # 2024 Yaz Tatili: 15 Haziran 2024 - 8 Eylül 2024
    if date(2024, 6, 15) <= d <= date(2024, 9, 8):
        return 0

    # 2024-2025 Eğitim Öğretim Yılı (9 Eylül 2024'te başladı)
    # 6 Ekim İstanbul'un Kurtuluşu / İBB toplu taşıma & okul etkisi
    # 1. Ara Tatil: 11 - 15 Kasım 2024
    if date(2024, 11, 11) <= d <= date(2024, 11, 15):
        return 0

    return 1


def generate_calendar_csv(output_dir: str = "data/raw"):
    os.makedirs(output_dir, exist_ok=True)
    daily_path = os.path.join(output_dir, "calendar_daily_2023_2024.csv")

    start_date = date(2023, 1, 1)
    end_date = date(2024, 12, 31)
    day_names_tr = ["Pazartesi", "Sali", "Carsamba", "Persembe", "Cuma", "Cumartesi", "Pazar"]

    rows = []
    curr = start_date
    while curr <= end_date:
        weekday = curr.weekday()  # 0=Pazartesi .. 6=Pazar
        is_weekend = 1 if weekday >= 5 else 0

        if curr in SPECIAL_DAYS:
            holiday_name, holiday_type, is_holiday, is_eve = SPECIAL_DAYS[curr]
        else:
            holiday_name, holiday_type, is_holiday, is_eve = ("Normal Gun", "Yok", 0, 0)

        school_open = is_school_open(curr)

        rows.append({
            "date": curr.isoformat(),
            "year": curr.year,
            "month": curr.month,
            "day": curr.day,
            "day_of_week": weekday,
            "day_name": day_names_tr[weekday],
            "is_weekend": is_weekend,
            "is_holiday": is_holiday,
            "is_holiday_eve": is_eve,
            "holiday_type": holiday_type,
            "holiday_name": holiday_name,
            "is_school_open": school_open,
        })
        curr += timedelta(days=1)

    with open(daily_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"[OK] Takvim verisi kaydedildi: {daily_path} ({len(rows)} gun)")


if __name__ == "__main__":
    generate_calendar_csv()
