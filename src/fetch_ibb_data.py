"""
İBB Açık Veri Portalı'ndan (data.ibb.gov.tr) 2023 ve 2024 yıllarına ait:
1) Saatlik Trafik Yoğunluk Verisi (Hourly Traffic Density)
2) Saatlik Toplu Ulaşım Verisi (Hourly Public Transport)

dosyalarını paralel (multi-threaded) akış halinde veya yerel klasöre indirilmiş
CSV dosyalarından okur, seçilen 4 ana koridora göre filtreler ve birleştirir.

Kullanım:
  python src/fetch_ibb_data.py --dataset traffic --workers 6
  python src/fetch_ibb_data.py --export-links
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import io
import json
import os
import re
import ssl
import urllib.request
from collections import defaultdict

# Seçilen 4 Ana Çalışma Koridoru (Bounding Box: min_lat, max_lat, min_lon, max_lon)
CORRIDORS = {
    "MECIDIYEKOY_SISLI": (41.058, 41.076, 28.980, 29.015),
    "BESIKTAS_KOPRU": (41.040, 41.065, 29.000, 29.035),
    "KADIKOY_GOZTEPE": (40.975, 41.005, 29.025, 29.095),
    "BAKIRKOY_CEVIZLIBAG": (40.990, 41.025, 28.860, 28.925),
}

TOWN_TO_CORRIDOR = {
    "SISLI": "MECIDIYEKOY_SISLI",
    "BESIKTAS": "BESIKTAS_KOPRU",
    "KADIKOY": "KADIKOY_GOZTEPE",
    "BAKIRKOY": "BAKIRKOY_CEVIZLIBAG",
    "ZEYTINBURNU": "BAKIRKOY_CEVIZLIBAG",
}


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


def assign_traffic_corridor(lat: float, lon: float):
    for name, (min_lat, max_lat, min_lon, max_lon) in CORRIDORS.items():
        if min_lat <= lat <= max_lat and min_lon <= lon <= max_lon:
            return name
    return None


def extract_ym_from_resource(res: dict) -> str:
    url = res.get("url", "")
    name = res.get("name", "")
    months_tr = {
        "ocak": "01", "şubat": "02", "subat": "02", "mart": "03",
        "nisan": "04", "mayıs": "05", "mayis": "05", "haziran": "06",
        "temmuz": "07", "ağustos": "08", "agustos": "08", "eylül": "09",
        "eylul": "09", "ekim": "10", "kasım": "11", "kasim": "11",
        "aralık": "12", "aralik": "12",
    }
    lower_name = name.lower()
    for m_name, m_num in months_tr.items():
        if m_name in lower_name:
            for yr in ("2023", "2024"):
                if yr in lower_name:
                    return f"{yr}{m_num}"
    m = re.search(r"(202[34]\d{2})", url)
    return m.group(1) if m else ""


def load_catalog_urls(dataset_type: str):
    with open("data/raw/ibb_data_catalog.json", "r", encoding="utf-8") as f:
        catalog = json.load(f)
    pkgs = catalog.get(dataset_type, [])
    if not pkgs:
        return {}
    resources = pkgs[0].get("resources", [])
    ym_map = {}
    for r in resources:
        ym = extract_ym_from_resource(r)
        if ym and (ym.startswith("2023") or ym.startswith("2024")):
            ym_map[ym] = (r["name"], r["url"])
    return dict(sorted(ym_map.items()))


def export_direct_links_md(out_md: str = "data/raw/IBB_DOGRUDAN_INDIRME_LINKLERI.md"):
    traffic_urls = load_catalog_urls("traffic")
    transport_urls = load_catalog_urls("transport")

    lines = [
        "# İBB Açık Veri Portalı 2023–2024 Doğrudan İndirme Bağlantıları\n\n",
        "## 1. Saatlik Trafik Yoğunluk Verisi (Her ay ~70–130 MB | 24 Ay Toplam ~2.5 GB)\n",
        "Not: `data/raw/traffic_monthly/` klasörüne ilk 18 ay (`202301`–`202406`) zaten indirilip filtrelenmiştir.\n\n",
    ]
    for ym, (name, url) in traffic_urls.items():
        done = os.path.exists(f"data/raw/traffic_monthly/traffic_corridors_{ym}.csv")
        status = "✅ İndirildi" if done else "⏳ Bekliyor"
        lines.append(f"- **{ym}** ({status}) - [{name}]({url})\n")

    lines.append("\n## 2. Saatlik Toplu Ulaşım Verisi (Her ay ~1.5 GB | 24 Ay Toplam ~37 GB)\n")
    lines.append(
        "İBB bu veri setinde her otobüs/metro hattını, bilet tipini ve ilçeyi ayrı satır olarak tuttuğu için "
        "tek bir aylık CSV dosyası **~1.5 GB** boyutundadır.\n\n"
    )
    for ym, (name, url) in transport_urls.items():
        done = os.path.exists(f"data/raw/transport_monthly/transport_corridors_{ym}.csv")
        status = "✅ İndirildi" if done else "⏳ Bekliyor"
        lines.append(f"- **{ym}** ({status}) - [{name}]({url})\n")

    with open(out_md, "w", encoding="utf-8") as f:
        f.writelines(lines)
    print(f"[OK] Dogrudan indirme baglantilari kaydedildi: {out_md}")


def process_traffic_month(ym: str, url: str, out_dir: str = "data/raw/traffic_monthly"):
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"traffic_corridors_{ym}.csv")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
        print(f"[SKIP] {out_path} zaten mevcut.", flush=True)
        return out_path

    print(f"[START] Trafik {ym} indiriliyor...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BitirmeProjesi/1.0)"})

    agg = defaultdict(lambda: [0.0, 999.0, 0.0, 0, 0])
    total_rows = 0
    matched_rows = 0

    with urllib.request.urlopen(req, timeout=180, context=get_ssl_context()) as resp:
        text_stream = io.TextIOWrapper(resp, encoding="utf-8", errors="replace")
        reader = csv.reader(text_stream)
        header = next(reader, None)
        if not header:
            return None

        for row in reader:
            total_rows += 1
            if len(row) < 8:
                continue
            try:
                lat = float(row[1])
                lon = float(row[2])
            except ValueError:
                continue

            corridor = assign_traffic_corridor(lat, lon)
            if not corridor:
                continue

            matched_rows += 1
            dt_str = row[0].strip()
            try:
                min_spd = float(row[4])
                max_spd = float(row[5])
                avg_spd = float(row[6])
                n_veh = int(float(row[7]))
            except ValueError:
                continue

            rec = agg[(dt_str, corridor)]
            rec[0] += avg_spd
            if min_spd < rec[1]:
                rec[1]: float = min_spd
            if max_spd > rec[2]:
                rec[2]: float = max_spd
            rec[3] += n_veh
            rec[4] += 1

    out_rows = []
    for (dt_str, corridor), (sum_spd, min_spd, max_spd, sum_veh, cnt) in sorted(agg.items()):
        out_rows.append({
            "timestamp": dt_str,
            "corridor": corridor,
            "avg_speed": round(sum_spd / cnt, 2) if cnt else 0.0,
            "min_speed": round(min_spd, 2) if cnt else 0.0,
            "max_speed": round(max_spd, 2) if cnt else 0.0,
            "total_vehicles": sum_veh,
            "sensor_count": cnt,
        })

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["timestamp", "corridor", "avg_speed", "min_speed", "max_speed", "total_vehicles", "sensor_count"],
        )
        writer.writeheader()
        writer.writerows(out_rows)

    print(
        f"[OK] Trafik {ym} tamamlandi ({total_rows:,} -> {len(out_rows):,} saatlik kayit)",
        flush=True,
    )
    return out_path


def process_transport_month(ym: str, url: str, out_dir: str = "data/raw/transport_monthly"):
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"transport_corridors_{ym}.csv")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
        print(f"[SKIP] {out_path} zaten mevcut.", flush=True)
        return out_path

    print(f"[START] Toplu Ulasim {ym} indiriliyor...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (BitirmeProjesi/1.0)"})

    agg = defaultdict(lambda: [0, 0, 0, 0])
    total_rows = 0

    with urllib.request.urlopen(req, timeout=300, context=get_ssl_context()) as resp:
        text_stream = io.TextIOWrapper(resp, encoding="utf-8", errors="replace")
        reader = csv.reader(text_stream)
        header = next(reader, None)
        if not header:
            return None

        for row in reader:
            total_rows += 1
            if len(row) < 11:
                continue
            town = row[10].strip().upper()
            corridor = TOWN_TO_CORRIDOR.get(town)
            if not corridor:
                continue

            t_date = row[0].strip()
            t_hour = row[1].strip().zfill(2)
            dt_str = f"{t_date} {t_hour}:00:00"

            try:
                passages = int(float(row[6]))
                passengers = int(float(row[7]))
            except ValueError:
                continue

            road_type = row[3].strip().upper()
            line_code = row[11].strip().upper() if len(row) > 11 else ""

            rec = agg[(dt_str, corridor)]
            rec[0] += passengers
            rec[1] += passages
            if road_type == "RAYLI" or line_code.startswith("34") or "METRO" in row[4].upper():
                rec[2] += passengers
            else:
                rec[3] += passengers

    out_rows = []
    for (dt_str, corridor), (tot_pass, tot_psg, rail_mb_pass, bus_pass) in sorted(agg.items()):
        out_rows.append({
            "timestamp": dt_str,
            "corridor": corridor,
            "total_passengers": tot_pass,
            "total_passages": tot_psg,
            "rail_metrobus_passengers": rail_mb_pass,
            "bus_other_passengers": bus_pass,
        })

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "timestamp",
                "corridor",
                "total_passengers",
                "total_passages",
                "rail_metrobus_passengers",
                "bus_other_passengers",
            ],
        )
        writer.writeheader()
        writer.writerows(out_rows)

    print(
        f"[OK] Toplu Ulasim {ym} tamamlandi ({total_rows:,} -> {len(out_rows):,} saatlik kayit)",
        flush=True,
    )
    return out_path


def merge_monthly_files(folder: str, output_file: str):
    if not os.path.exists(folder):
        return
    files = sorted([os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".csv")])
    if not files:
        return
    all_rows = []
    fieldnames = None
    for fp in files:
        with open(fp, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if not fieldnames:
                fieldnames = reader.fieldnames
            all_rows.extend(list(reader))
    if fieldnames and all_rows:
        with open(output_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(all_rows)
        print(f"[MERGED] {len(files)} aylik dosya birlestirildi -> {output_file} ({len(all_rows):,} satir)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=["traffic", "transport", "both"], default="traffic")
    parser.add_argument("--months", type=str, default="")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--export-links", action="store_true")
    parser.add_argument("--merge-only", action="store_true")
    args = parser.parse_args()

    export_direct_links_md()
    if args.export_links:
        return

    if args.merge_only:
        merge_monthly_files("data/raw/traffic_monthly", "data/raw/ibb_traffic_corridors_2023_2024.csv")
        merge_monthly_files("data/raw/transport_monthly", "data/raw/ibb_transport_corridors_2023_2024.csv")
        return

    selected_months = [m.strip() for m in args.months.split(",") if m.strip()] if args.months else None

    if args.dataset in ("traffic", "both"):
        urls = load_catalog_urls("traffic")
        tasks = [
            (ym, url)
            for ym, (_, url) in urls.items()
            if not selected_months or ym in selected_months
        ]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(process_traffic_month, ym, url): ym for ym, url in tasks}
            for fut in as_completed(futs):
                ym = futs[fut]
                try:
                    fut.result()
                except Exception as e:
                    print(f"[ERROR] Trafik {ym}: {e}", flush=True)
        merge_monthly_files("data/raw/traffic_monthly", "data/raw/ibb_traffic_corridors_2023_2024.csv")

    if args.dataset in ("transport", "both"):
        urls = load_catalog_urls("transport")
        tasks = [
            (ym, url)
            for ym, (_, url) in urls.items()
            if not selected_months or ym in selected_months
        ]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(process_transport_month, ym, url): ym for ym, url in tasks}
            for fut in as_completed(futs):
                ym = futs[fut]
                try:
                    fut.result()
                except Exception as e:
                    print(f"[ERROR] Toplu Ulasim {ym}: {e}", flush=True)
        merge_monthly_files("data/raw/transport_monthly", "data/raw/ibb_transport_corridors_2023_2024.csv")


if __name__ == "__main__":
    main()
