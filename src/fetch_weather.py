"""
Open-Meteo Historical Weather API üzerinden İstanbul için 2023 ve 2024 yıllarına ait
saatlik hava durumu arşiv verisini (sıcaklık, yağmur, kar, rüzgâr, nem, hava kodu) çeker.
"""

import csv
import json
import os
import ssl
import urllib.parse
import urllib.request

# İstanbul merkezi / Boğaz-Mecidiyeköy-Beşiktaş-Kadıköy üçgeni referans koordinatları
ISTANBUL_LAT = 41.0422
ISTANBUL_LON = 29.0083


def get_ssl_context() -> ssl.SSLContext:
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


def fetch_open_meteo_hourly(
    start_date: str = "2023-01-01",
    end_date: str = "2024-12-31",
    output_dir: str = "data/raw",
):
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "weather_istanbul_hourly_2023_2024.csv")

    params = {
        "latitude": ISTANBUL_LAT,
        "longitude": ISTANBUL_LON,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join([
            "temperature_2m",
            "apparent_temperature",
            "relative_humidity_2m",
            "precipitation",
            "rain",
            "snowfall",
            "weather_code",
            "wind_speed_10m",
            "wind_gusts_10m",
        ]),
        "timezone": "Europe/Istanbul",
    }

    url = f"https://archive-api.open-meteo.com/v1/archive?{urllib.parse.urlencode(params)}"
    print(f"[INFO] Open-Meteo API'den veri cekiliyor: {start_date} -> {end_date} ...")

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BitirmeProjesi/1.0)"})
    with urllib.request.urlopen(req, timeout=60, context=get_ssl_context()) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    hourly = data["hourly"]
    times = hourly["time"]
    n = len(times)

    rows = []
    for i in range(n):
        # Open-Meteo "2023-01-01T00:00" formatinda doner -> "2023-01-01 00:00:00" yapalim
        raw_time = times[i]
        dt_str = raw_time.replace("T", " ") + ":00" if len(raw_time) == 16 else raw_time
        date_str = raw_time[:10]
        hour_int = int(raw_time[11:13])

        precip = hourly["precipitation"][i] or 0.0
        rain_val = hourly["rain"][i] or 0.0
        snow_val = hourly["snowfall"][i] or 0.0

        rows.append({
            "timestamp": dt_str,
            "date": date_str,
            "hour": hour_int,
            "temperature_2m": hourly["temperature_2m"][i],
            "apparent_temperature": hourly["apparent_temperature"][i],
            "relative_humidity_2m": hourly["relative_humidity_2m"][i],
            "precipitation": precip,
            "rain": rain_val,
            "snowfall": snow_val,
            "weather_code": hourly["weather_code"][i],
            "wind_speed_10m": hourly["wind_speed_10m"][i],
            "wind_gusts_10m": hourly["wind_gusts_10m"][i],
            "is_rainy": 1 if precip >= 0.1 else 0,
            "is_heavy_rain": 1 if precip >= 2.5 else 0,
            "is_snowy": 1 if snow_val > 0.0 else 0,
        })

    with open(output_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"[OK] Hava durumu verisi kaydedildi: {output_path} ({len(rows)} saatlik kayit)")


if __name__ == "__main__":
    fetch_open_meteo_hourly()
