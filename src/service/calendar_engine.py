"""
Otomatik Takvim, Resmi/Dini Bayram ve MEB Okul Durumu Motoru.

Kullanıcıdan hiçbir manuel giriş ("Okul açık mı?", "Tatil mi?", "Haftanın hangi günü?")
istemeden, verilen herhangi bir tarih (YYYY-MM-DD) ve saat (0-23) için:
  - Haftanın günü, hafta sonu durumu
  - Resmi tatiller, dini bayramlar, idari izinler ve arife günleri (2023-2028+)
  - MEB eğitim-öğretim takvimine göre okulların açık/kapalı durumu (yaz tatili, sömestr, ara tatiller)
  - Zirve saat (rush hour) ve döngüsel zaman bileşenleri (sin/cos)
  - Arayüzde gösterilecek otomatik durum rozetleri (badges)
bilgilerini üretir.
"""

from datetime import date, datetime
import math

DAY_NAMES_TR = [
    "Pazartesi",
    "Salı",
    "Çarşamba",
    "Perşembe",
    "Cuma",
    "Cumartesi",
    "Pazar",
]

MONTH_NAMES_TR = [
    "",
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
]

# Her yıl sabit olan resmi tatiller ve arifeler: (ay, gün) -> (ad, tür, is_holiday, is_eve)
FIXED_SPECIAL_DAYS = {
    (1, 1): ("Yılbaşı", "Resmi Tatil", 1, 0),
    (4, 23): ("23 Nisan Ulusal Egemenlik ve Çocuk Bayramı", "Resmi Tatil", 1, 0),
    (5, 1): ("1 Mayıs Emek ve Dayanışma Günü", "Resmi Tatil", 1, 0),
    (5, 19): ("19 Mayıs Atatürk'ü Anma, Gençlik ve Spor Bayramı", "Resmi Tatil", 1, 0),
    (7, 15): ("15 Temmuz Demokrasi ve Milli Birlik Günü", "Resmi Tatil", 1, 0),
    (8, 30): ("30 Ağustos Zafer Bayramı", "Resmi Tatil", 1, 0),
    (10, 28): ("Cumhuriyet Bayramı Arifesi", "Arife", 0, 1),
    (10, 29): ("29 Ekim Cumhuriyet Bayramı", "Resmi Tatil", 1, 0),
}

# Yıllara göre dini bayramlar, arifeler ve resmi/idari tatiller (2023 - 2028)
YEARLY_RELIGIOUS_AND_ADMIN_DAYS = {
    # --- 2023 ---
    date(2023, 4, 20): ("Ramazan Bayramı Arifesi", "Arife", 0, 1),
    date(2023, 4, 21): ("Ramazan Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2023, 4, 22): ("Ramazan Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2023, 4, 23): ("Ramazan Bayramı (3. Gün) & 23 Nisan", "Resmi ve Dini Tatil", 1, 0),
    date(2023, 6, 27): ("Kurban Bayramı Arifesi", "Arife", 0, 1),
    date(2023, 6, 28): ("Kurban Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2023, 6, 29): ("Kurban Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2023, 6, 30): ("Kurban Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2023, 7, 1): ("Kurban Bayramı (4. Gün)", "Dini Bayram", 1, 0),

    # --- 2024 ---
    date(2024, 4, 8): ("Ramazan Bayramı İdari İzin", "İdari Tatil", 1, 0),
    date(2024, 4, 9): ("Ramazan Bayramı Arifesi", "Arife", 0, 1),
    date(2024, 4, 10): ("Ramazan Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2024, 4, 11): ("Ramazan Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2024, 4, 12): ("Ramazan Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2024, 6, 15): ("Kurban Bayramı Arifesi", "Arife", 0, 1),
    date(2024, 6, 16): ("Kurban Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2024, 6, 17): ("Kurban Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2024, 6, 18): ("Kurban Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2024, 6, 19): ("Kurban Bayramı (4. Gün)", "Dini Bayram", 1, 0),
    date(2024, 6, 20): ("Kurban Bayramı İdari İzin", "İdari Tatil", 1, 0),
    date(2024, 6, 21): ("Kurban Bayramı İdari İzin", "İdari Tatil", 1, 0),

    # --- 2025 ---
    date(2025, 3, 29): ("Ramazan Bayramı Arifesi", "Arife", 0, 1),
    date(2025, 3, 30): ("Ramazan Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2025, 3, 31): ("Ramazan Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2025, 4, 1): ("Ramazan Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2025, 4, 2): ("Ramazan Bayramı İdari İzin", "İdari Tatil", 1, 0),
    date(2025, 4, 3): ("Ramazan Bayramı İdari İzin", "İdari Tatil", 1, 0),
    date(2025, 4, 4): ("Ramazan Bayramı İdari İzin", "İdari Tatil", 1, 0),
    date(2025, 6, 5): ("Kurban Bayramı Arifesi", "Arife", 0, 1),
    date(2025, 6, 6): ("Kurban Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2025, 6, 7): ("Kurban Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2025, 6, 8): ("Kurban Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2025, 6, 9): ("Kurban Bayramı (4. Gün)", "Dini Bayram", 1, 0),

    # --- 2026 ---
    date(2026, 3, 19): ("Ramazan Bayramı Arifesi", "Arife", 0, 1),
    date(2026, 3, 20): ("Ramazan Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2026, 3, 21): ("Ramazan Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2026, 3, 22): ("Ramazan Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2026, 5, 26): ("Kurban Bayramı Arifesi", "Arife", 0, 1),
    date(2026, 5, 27): ("Kurban Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2026, 5, 28): ("Kurban Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2026, 5, 29): ("Kurban Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2026, 5, 30): ("Kurban Bayramı (4. Gün)", "Dini Bayram", 1, 0),

    # --- 2027 ---
    date(2027, 3, 8): ("Ramazan Bayramı Arifesi", "Arife", 0, 1),
    date(2027, 3, 9): ("Ramazan Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2027, 3, 10): ("Ramazan Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2027, 3, 11): ("Ramazan Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2027, 5, 15): ("Kurban Bayramı Arifesi", "Arife", 0, 1),
    date(2027, 5, 16): ("Kurban Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2027, 5, 17): ("Kurban Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2027, 5, 18): ("Kurban Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2027, 5, 19): ("Kurban Bayramı (4. Gün) & 19 Mayıs", "Resmi ve Dini Tatil", 1, 0),

    # --- 2028 ---
    date(2028, 2, 25): ("Ramazan Bayramı Arifesi", "Arife", 0, 1),
    date(2028, 2, 26): ("Ramazan Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2028, 2, 27): ("Ramazan Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2028, 2, 28): ("Ramazan Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2028, 5, 4): ("Kurban Bayramı Arifesi", "Arife", 0, 1),
    date(2028, 5, 5): ("Kurban Bayramı (1. Gün)", "Dini Bayram", 1, 0),
    date(2028, 5, 6): ("Kurban Bayramı (2. Gün)", "Dini Bayram", 1, 0),
    date(2028, 5, 7): ("Kurban Bayramı (3. Gün)", "Dini Bayram", 1, 0),
    date(2028, 5, 8): ("Kurban Bayramı (4. Gün)", "Dini Bayram", 1, 0),
}

# MEB Okul Tatil Dönemleri (başlangıç, bitiş, dönem etiketi)
MEB_SCHOOL_BREAKS = [
    # 2023
    (date(2023, 1, 23), date(2023, 2, 19), "Yarıyıl Tatili"),
    (date(2023, 4, 17), date(2023, 4, 20), "MEB Bahar Ara Tatili"),
    (date(2023, 6, 17), date(2023, 9, 10), "Yaz Tatili"),
    (date(2023, 11, 13), date(2023, 11, 17), "MEB Kasım Ara Tatili"),
    # 2024
    (date(2024, 1, 22), date(2024, 2, 2), "Yarıyıl Tatili"),
    (date(2024, 4, 8), date(2024, 4, 12), "MEB Bahar Ara Tatili"),
    (date(2024, 6, 15), date(2024, 9, 8), "Yaz Tatili"),
    (date(2024, 11, 11), date(2024, 11, 15), "MEB Kasım Ara Tatili"),
    # 2025
    (date(2025, 1, 20), date(2025, 1, 31), "Yarıyıl Tatili"),
    (date(2025, 3, 31), date(2025, 4, 4), "MEB Bahar Ara Tatili"),
    (date(2025, 6, 21), date(2025, 9, 7), "Yaz Tatili"),
    (date(2025, 11, 10), date(2025, 11, 14), "MEB Kasım Ara Tatili"),
    # 2025-2026 (MEB Resmi Çalışma Takvimi)
    (date(2026, 1, 19), date(2026, 1, 30), "Yarıyıl Tatili"),
    (date(2026, 3, 16), date(2026, 3, 20), "MEB Bahar Ara Tatili"),
    (date(2026, 6, 27), date(2026, 9, 13), "Yaz Tatili"),
    (date(2026, 11, 16), date(2026, 11, 20), "MEB Kasım Ara Tatili"),
    # 2026-2027 (MEB Resmi Çalışma Takvimi)
    (date(2027, 1, 25), date(2027, 2, 5), "Yarıyıl Tatili"),
    (date(2027, 3, 8), date(2027, 3, 12), "MEB Bahar Ara Tatili"),
    (date(2027, 6, 26), date(2027, 9, 12), "Yaz Tatili"),
    (date(2027, 11, 15), date(2027, 11, 19), "MEB Kasım Ara Tatili"),
]


def get_special_day_info(d: date) -> tuple:
    """(holiday_name, holiday_type, is_holiday, is_holiday_eve) döndürür."""
    if d in YEARLY_RELIGIOUS_AND_ADMIN_DAYS:
        return YEARLY_RELIGIOUS_AND_ADMIN_DAYS[d]
    key = (d.month, d.day)
    if key in FIXED_SPECIAL_DAYS:
        return FIXED_SPECIAL_DAYS[key]
    return ("Normal Gün", "Yok", 0, 0)


def get_school_status(d: date, is_holiday: int) -> tuple:
    """(is_school_open, school_label) döndürür."""
    if d.weekday() >= 5:
        return (0, "Okullar Kapalı (Hafta Sonu)")
    if is_holiday == 1:
        return (0, "Okullar Kapalı (Resmi/Dini Tatil)")

    for start_d, end_d, break_label in MEB_SCHOOL_BREAKS:
        if start_d <= d <= end_d:
            return (0, f"Okullar Kapalı ({break_label})")

    # 2028+ veya tanımlı aralık dışı yıllar için mevsimsel MEB kuralı
    if d.year >= 2028 or d.year < 2023:
        if (d.month == 6 and d.day >= 18) or d.month in (7, 8) or (d.month == 9 and d.day <= 9):
            return (0, "Okullar Kapalı (Yaz Tatili)")
        if d.month == 1 and 18 <= d.day <= 31:
            return (0, "Okullar Kapalı (Yarıyıl Tatili)")
        if d.month == 11 and 9 <= d.day <= 15:
            return (0, "Okullar Kapalı (Ara Tatil)")
        if d.month == 4 and 8 <= d.day <= 14:
            return (0, "Okullar Kapalı (Ara Tatil)")

    return (1, "Okullar Açık")


def resolve_calendar_context(target_date_str: str, hour: int) -> dict:
    """
    Verilen YYYY-MM-DD tarihi ve 0..23 saati için tüm takvim, okul ve zaman
    özelliklerini otomatik olarak hesaplar.
    """
    d = datetime.strptime(target_date_str, "%Y-%m-%d").date()
    hour = max(0, min(23, int(hour)))
    dow = d.weekday()  # 0=Pazartesi .. 6=Pazar
    is_weekend = 1 if dow >= 5 else 0

    holiday_name, holiday_type, is_holiday, is_eve = get_special_day_info(d)
    is_school_open, school_label = get_school_status(d, is_holiday)
    is_rush_hour = 1 if (7 <= hour <= 10 or 17 <= hour <= 20) else 0

    hour_sin = round(math.sin(2.0 * math.pi * hour / 24.0), 4)
    hour_cos = round(math.cos(2.0 * math.pi * hour / 24.0), 4)
    dow_sin = round(math.sin(2.0 * math.pi * dow / 7.0), 4)
    dow_cos = round(math.cos(2.0 * math.pi * dow / 7.0), 4)

    # Kullanıcı dostu özet gün etiketi
    if is_holiday:
        day_category_label = holiday_name
    elif is_eve:
        day_category_label = holiday_name
    elif is_weekend:
        day_category_label = f"Hafta Sonu ({DAY_NAMES_TR[dow]})"
    else:
        day_category_label = f"Hafta İçi İş Günü ({DAY_NAMES_TR[dow]})"

    if 7 <= hour <= 10:
        period_label = "Sabah Zirve Saatleri"
    elif 17 <= hour <= 20:
        period_label = "Akşam İş Çıkışı"
    elif 11 <= hour <= 16:
        period_label = "Gün Ortası Akışı"
    elif 21 <= hour <= 23:
        period_label = "Akşam / Gece Akışı"
    else:
        period_label = "Gece Serbest Akış"

    formatted_date_tr = f"{d.day} {MONTH_NAMES_TR[d.month]} {d.year} {DAY_NAMES_TR[dow]}"

    return {
        "date": d.isoformat(),
        "formatted_date_tr": formatted_date_tr,
        "year": d.year,
        "month": d.month,
        "day": d.day,
        "hour": hour,
        "hour_str": f"{hour:02d}:00",
        "day_of_week": dow,
        "day_name_tr": DAY_NAMES_TR[dow],
        "is_weekend": is_weekend,
        "is_holiday": is_holiday,
        "is_holiday_eve": is_eve,
        "holiday_type": holiday_type,
        "holiday_name": holiday_name,
        "is_school_open": is_school_open,
        "school_label": school_label,
        "is_rush_hour": is_rush_hour,
        "period_label": period_label,
        "day_category_label": day_category_label,
        "hour_sin": hour_sin,
        "hour_cos": hour_cos,
        "dow_sin": dow_sin,
        "dow_cos": dow_cos,
    }
