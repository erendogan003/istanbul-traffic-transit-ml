"""
Otomatik İstanbul Hava Durumu Servisi (Canlı Tahmin + Geçmiş Arşiv + İklimsel Yedek).

Kullanıcıya hava durumu seçtirmeden, seçilen herhangi bir tarih (YYYY-MM-DD) ve saat (0-23) için:
  1. Yerel 2023-2024 Saatlik İstanbul Arşivi (0 ms gecikme)
  2. Bellek + Disk Önbelleği (Saat kaydırıcısında 00:00-23:00 anında geçiş)
  3. Open-Meteo Canlı Tahmin API'si (Bugün ve yakın gelecek / son günler)
  4. Open-Meteo Tarihsel Arşiv API'si (2025-2026 geçmiş tarihler)
  5. Mevsimsel İklim Normalleri (16 günden uzak gelecek tarihler veya çevrimdışı sunum modu)
katmanlarını sırasıyla kullanarak 24 saatlik tam meteorolojik veriyi döndürür.
"""

from collections import defaultdict
import csv
from datetime import datetime
import json
import os
import ssl
import time
import urllib.parse
import urllib.request

ISTANBUL_LAT = 41.0422
ISTANBUL_LON = 29.0083

HOURLY_FIELDS = [
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "snowfall",
    "weather_code",
    "wind_speed_10m",
]


def _get_ssl_context() -> ssl.SSLContext:
    for ca_path in [
        r"C:\msys64\ucrt64\etc\ssl\certs\ca-bundle.crt",
        r"C:\msys64\etc\pki\tls\certs\ca-bundle.crt",
    ]:
        if os.path.exists(ca_path):
            return ssl.create_default_context(cafile=ca_path)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def describe_weather_tr(wmo_code: int, precip: float, snow: float, temp_c: float) -> tuple:
    """(durum_etiketi_tr, ikon_tipi) döndürür."""
    if snow > 0.05 or wmo_code in (71, 73, 75, 77, 85, 86):
        return ("Kar Yağışlı", "snow")
    if precip >= 2.5 or wmo_code in (65, 81, 82, 95, 96, 99):
        return ("Sağanak Yağışlı", "heavy_rain")
    if precip >= 0.1 or wmo_code in (51, 53, 55, 61, 63, 80):
        return ("Yağmurlu", "rain")
    if wmo_code in (45, 48):
        return ("Sisli / Puslu", "fog")
    if wmo_code in (2, 3):
        return ("Çok Bulutlu", "cloudy")
    if wmo_code == 1:
        return ("Az Bulutlu", "partly_cloudy")
    if temp_c >= 28.0:
        return ("Açık ve Sıcak", "clear")
    return ("Açık", "clear")


class IstanbulWeatherEngine:
    def __init__(
        self,
        local_csv_path: str = "data/raw/weather_istanbul_hourly_2023_2024.csv",
        cache_path: str = "data/cache/weather_cache.json",
    ):
        self.local_csv_path = local_csv_path
        self.cache_path = cache_path
        # date_str -> {"source": ..., "fetched_at": epoch, "hours": {0: {...}, ..., 23: {...}}}
        self._daily_archive = {}
        self._cache = {}
        # (month, hour) -> ortalama değerler (uzak gelecek / çevrimdışı yedek)
        self._climatology = {}
        self._load_local_archive_and_climatology()
        self._load_disk_cache()

    def _format_hour_record(
        self,
        hour: int,
        temp: float,
        app_temp: float,
        humidity: float,
        precip: float,
        rain_val: float,
        snow_val: float,
        wmo_code: int,
        wind: float,
        source: str,
    ) -> dict:
        cond_tr, icon_key = describe_weather_tr(wmo_code, precip, snow_val, temp)
        source_labels = {
            "live_forecast": "Canlı Meteoroloji Servisi",
            "historical_archive": "Gerçekleşen Meteoroloji Arşivi",
            "seasonal_climatology": "Mevsimsel İklim Normalleri",
        }
        return {
            "hour": hour,
            "temperature_2m": round(temp, 1),
            "apparent_temperature": round(app_temp, 1),
            "relative_humidity_2m": round(humidity, 1),
            "precipitation": round(precip, 2),
            "rain": round(rain_val, 2),
            "snowfall": round(snow_val, 2),
            "weather_code": int(wmo_code),
            "wind_speed_10m": round(wind, 1),
            "is_rainy": 1 if precip >= 0.1 else 0,
            "is_heavy_rain": 1 if precip >= 2.5 else 0,
            "is_snowy": 1 if snow_val > 0.0 else 0,
            "condition_tr": cond_tr,
            "icon_key": icon_key,
            "source": source,
            "source_label_tr": source_labels.get(source, source),
        }

    def _load_local_archive_and_climatology(self):
        if not os.path.exists(self.local_csv_path):
            return

        clim_sums = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0])
        with open(self.local_csv_path, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                d_str = row["date"]
                hr = int(row["hour"])
                temp = float(row["temperature_2m"] or 15.0)
                app_t = float(row["apparent_temperature"] or temp)
                hum = float(row["relative_humidity_2m"] or 65.0)
                precip = float(row["precipitation"] or 0.0)
                rain_v = float(row["rain"] or 0.0)
                snow_v = float(row["snowfall"] or 0.0)
                wmo = int(float(row["weather_code"] or 0))
                wind = float(row["wind_speed_10m"] or 12.0)

                if d_str not in self._daily_archive:
                    self._daily_archive[d_str] = {}
                self._daily_archive[d_str][hr] = self._format_hour_record(
                    hr, temp, app_t, hum, precip, rain_v, snow_v, wmo, wind, "historical_archive"
                )

                month = int(d_str[5:7])
                acc = clim_sums[(month, hr)]
                acc[0] += temp
                acc[1] += app_t
                acc[2] += hum
                acc[3] += wind
                acc[4] += 1

        for (month, hr), (s_t, s_at, s_h, s_w, cnt) in clim_sums.items():
            if cnt > 0:
                self._climatology[(month, hr)] = self._format_hour_record(
                    hr,
                    s_t / cnt,
                    s_at / cnt,
                    s_h / cnt,
                    0.0,
                    0.0,
                    0.0,
                    1,
                    s_w / cnt,
                    "seasonal_climatology",
                )

    def _load_disk_cache(self):
        if not os.path.exists(self.cache_path):
            return
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            for d_str, entry in raw.items():
                entry["hours"] = {int(k): v for k, v in entry.get("hours", {}).items()}
                self._cache[d_str] = entry
        except Exception:
            self._cache = {}

    def _save_disk_cache(self):
        try:
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(self._cache, f, ensure_ascii=False)
        except Exception:
            pass

    def _fetch_open_meteo_day(self, date_str: str) -> dict | None:
        """
        Önce Open-Meteo Forecast API'yi, tarih tahmin penceresi dışındaysa Archive API'yi dener.
        Başarılı olursa {0: rec, ..., 23: rec} döndürür.
        """
        params = {
            "latitude": ISTANBUL_LAT,
            "longitude": ISTANBUL_LON,
            "start_date": date_str,
            "end_date": date_str,
            "hourly": ",".join(HOURLY_FIELDS),
            "timezone": "Europe/Istanbul",
        }
        qs = urllib.parse.urlencode(params)
        today_iso = datetime.now().strftime("%Y-%m-%d")
        past_or_live = "historical_archive" if date_str < today_iso else "live_forecast"
        endpoints = [
            (past_or_live, f"https://api.open-meteo.com/v1/forecast?{qs}"),
            ("historical_archive", f"https://archive-api.open-meteo.com/v1/archive?{qs}"),
        ]

        ctx = _get_ssl_context()
        for source_type, url in endpoints:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "IstanbulTransitService/1.0"})
                with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                hourly = payload.get("hourly", {})
                times = hourly.get("time", [])
                if not times:
                    continue
                # Tüm değerlerin None olup olmadığını kontrol et (uzak tarihlerde boş dönebilir)
                temps = hourly.get("temperature_2m", [])
                if not temps or all(v is None for v in temps):
                    continue

                day_hours = {}
                for i, t_str in enumerate(times):
                    hr = int(t_str[11:13])
                    temp = float(temps[i] if temps[i] is not None else 15.0)
                    app_list = hourly.get("apparent_temperature", [])
                    app_t = float(app_list[i] if i < len(app_list) and app_list[i] is not None else temp)
                    hum_list = hourly.get("relative_humidity_2m", [])
                    hum = float(hum_list[i] if i < len(hum_list) and hum_list[i] is not None else 65.0)
                    pr_list = hourly.get("precipitation", [])
                    precip = float(pr_list[i] if i < len(pr_list) and pr_list[i] is not None else 0.0)
                    rn_list = hourly.get("rain", [])
                    rain_v = float(rn_list[i] if i < len(rn_list) and rn_list[i] is not None else precip)
                    sn_list = hourly.get("snowfall", [])
                    snow_v = float(sn_list[i] if i < len(sn_list) and sn_list[i] is not None else 0.0)
                    wc_list = hourly.get("weather_code", [])
                    wmo = int(wc_list[i] if i < len(wc_list) and wc_list[i] is not None else 0)
                    wd_list = hourly.get("wind_speed_10m", [])
                    wind = float(wd_list[i] if i < len(wd_list) and wd_list[i] is not None else 12.0)

                    day_hours[hr] = self._format_hour_record(
                        hr, temp, app_t, hum, precip, rain_v, snow_v, wmo, wind, source_type
                    )
                if len(day_hours) == 24:
                    return {"source": source_type, "hours": day_hours}
            except Exception:
                continue
        return None

    def get_day_weather(self, date_str: str) -> dict:
        """Verilen YYYY-MM-DD gününün 24 saatlik hava durumu sözlüğünü {0: {...}, ..., 23: {...}} döndürür."""
        # 1) Yerel 2023-2024 arşivi
        if date_str in self._daily_archive and len(self._daily_archive[date_str]) == 24:
            return self._daily_archive[date_str]

        # 2) Önbellek kontrolü (Arşiv verisi kalıcı, canlı tahmin verisi 2 saat geçerli)
        now_ts = time.time()
        cached = self._cache.get(date_str)
        if cached and len(cached.get("hours", {})) == 24:
            if cached.get("source") == "historical_archive":
                return cached["hours"]
            if now_ts - cached.get("fetched_at", 0) < 7200:
                return cached["hours"]

        # 3) Canlı Open-Meteo API sorgusu
        fetched = self._fetch_open_meteo_day(date_str)
        if fetched:
            self._cache[date_str] = {
                "source": fetched["source"],
                "fetched_at": now_ts,
                "hours": fetched["hours"],
            }
            self._save_disk_cache()
            return fetched["hours"]

        # 4) Varsa eski önbellek veya mevsimsel iklim normalleri yedeği
        if cached and len(cached.get("hours", {})) == 24:
            return cached["hours"]

        dt = datetime.strptime(date_str, "%Y-%m-%d")
        fallback_hours = {}
        for hr in range(24):
            rec = self._climatology.get((dt.month, hr))
            if rec:
                fallback_hours[hr] = dict(rec)
            else:
                fallback_hours[hr] = self._format_hour_record(
                    hr, 15.0, 15.0, 65.0, 0.0, 0.0, 0.0, 1, 14.0, "seasonal_climatology"
                )
        return fallback_hours

    def get_hour_weather(self, date_str: str, hour: int) -> dict:
        hour = max(0, min(23, int(hour)))
        day_map = self.get_day_weather(date_str)
        rec = dict(day_map[hour])
        # Son 3 saatin toplam yağışı (yol ıslaklığı / trafik birikimli etkisi için)
        rain_3h = sum(day_map[max(0, hour - k)]["precipitation"] for k in range(3))
        rec["precipitation_3h_sum"] = round(rain_3h, 2)
        return rec
