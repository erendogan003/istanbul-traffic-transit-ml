"""
data/ klasörüne doğrudan indirilen ham İBB CSV dosyalarını
(traffic_density_YYYYMM.csv ve hourly_transportation_YYYYMM.csv)
yerel diskten çok hızlı okuyarak 4 ana koridora göre filtreler ve birleştirir.
"""

from collections import defaultdict
import csv
import glob
import os
import re
from fetch_ibb_data import (
    TOWN_TO_CORRIDOR,
    assign_traffic_corridor,
    export_direct_links_md,
    merge_monthly_files,
)


def process_local_traffic_file(filepath: str, out_dir: str = "data/raw/traffic_monthly"):
    os.makedirs(out_dir, exist_ok=True)
    m = re.search(r"(202[345]\d{2})", os.path.basename(filepath))
    if not m:
        return
    ym = m.group(1)
    out_path = os.path.join(out_dir, f"traffic_corridors_{ym}.csv")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
        print(f"[SKIP] {out_path} zaten mevcut.")
        return

    print(f"[LOCAL PROCESS] {filepath} isleniyor...")
    agg = defaultdict(lambda: [0.0, 999.0, 0.0, 0, 0])
    total_rows = 0
    matched_rows = 0

    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        header = next(reader, None)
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
                rec[1] = min_spd
            if max_spd > rec[2]:
                rec[2] = max_spd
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
        f"[OK] {ym} tamamlandi: {total_rows:,} ham satirdan {matched_rows:,} koridor satiri -> "
        f"{len(out_rows):,} saatlik kayit ({out_path})"
    )


def process_local_transport_file(filepath: str, out_dir: str = "data/raw/transport_monthly"):
    os.makedirs(out_dir, exist_ok=True)
    m = re.search(r"(202[345]\d{2})", os.path.basename(filepath))
    if not m:
        return
    ym = m.group(1)
    if ym == "202512":
        ym = "202412"
    out_path = os.path.join(out_dir, f"transport_corridors_{ym}.csv")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
        print(f"[SKIP] {out_path} zaten mevcut.")
        return

    print(f"[LOCAL PROCESS] {filepath} isleniyor...")
    agg = defaultdict(lambda: [0, 0, 0, 0])
    total_rows = 0

    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        header = next(reader, None)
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
        f"[OK] Toplu Ulasim {ym} tamamlandi: {total_rows:,} ham satirdan -> "
        f"{len(out_rows):,} saatlik kayit ({out_path})"
    )


def main():
    traffic_files = sorted(glob.glob("data/**/traffic_density_*.csv", recursive=True))
    for tf in traffic_files:
        process_local_traffic_file(tf)

    transport_files = sorted(glob.glob("data/**/hourly_transportation_*.csv", recursive=True))
    for trf in transport_files:
        process_local_transport_file(trf)

    merge_monthly_files("data/raw/traffic_monthly", "data/raw/ibb_traffic_corridors_2023_2024.csv")
    merge_monthly_files("data/raw/transport_monthly", "data/raw/ibb_transport_corridors_2023_2024.csv")
    export_direct_links_md()


if __name__ == "__main__":
    main()
