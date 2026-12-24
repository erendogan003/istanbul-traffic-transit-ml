"""
İBB Resmi GTFS (Metro, Marmaray, Tramvay, Metrobüs güzergah ve durak şekilleri) ile
OSRM üzerinden İstanbul'un 12 ana karayolu koridorunun gerçek kıvrımlı yol geometrilerini
indirip data/raw/gtfs/ ve data/processed/network_geometries.json olarak kaydeder.
"""

import csv
import io
import json
import os
import ssl
import time
import urllib.request

GTFS_URLS = {
    "routes": "https://data.ibb.gov.tr/dataset/121a9892-7945-419a-9b89-49f6083926df/resource/36b554c7-cae0-4b7e-978f-fc6a43664e88/download/routes.csv",
    "stops": "https://data.ibb.gov.tr/dataset/121a9892-7945-419a-9b89-49f6083926df/resource/d1f7c258-bbc1-406f-9ab2-7a7c1797c673/download/stops.csv",
    "trips": "https://data.ibb.gov.tr/dataset/121a9892-7945-419a-9b89-49f6083926df/resource/dcee1700-e59f-4a5f-8009-f602045a4507/download/trips.csv",
    "shapes": "https://data.ibb.gov.tr/dataset/121a9892-7945-419a-9b89-49f6083926df/resource/83317085-aa56-41b0-9447-ea579567f2cb/download/shapes.csv",
}

# 12 Ana Karayolu Arteri: OSRM sürüş rotası ara noktaları [(lat, lon), ...]
ROAD_CORRIDOR_WAYPOINTS = {
    "D100_AVCILAR_KCEKMECE": [
        (41.0031, 28.6365),
        (41.0053, 28.6815),
        (40.9855, 28.7230),
        (40.9904, 28.7720),
        (40.9958, 28.8180),
    ],
    "D100_BAKIRKOY_CEVIZLIBAG": [
        (40.9958, 28.8180),
        (40.9930, 28.8368),
        (40.9984, 28.8724),
        (41.0076, 28.8955),
        (41.0169, 28.9195),
    ],
    "D100_HALIC_MECIDIYEKOY": [
        (41.0169, 28.9195),
        (41.0365, 28.9388),
        (41.0442, 28.9478),
        (41.0618, 28.9752),
        (41.0671, 28.9958),
    ],
    "KOPRU_15_TEMMUZ_BESIKTAS": [
        (41.0671, 28.9958),
        (41.0667, 29.0102),
        (41.0570, 29.0238),
        (41.0456, 29.0342),
        (41.0358, 29.0450),
        (41.0218, 29.0445),
    ],
    "BUYUKDERE_LEVENT_MASLAK": [
        (41.0680, 29.0125),
        (41.0785, 29.0138),
        (41.0865, 29.0072),
        (41.1095, 29.0205),
        (41.1385, 29.0315),
    ],
    "TEM_MAHMUTBEY_SEYRANTEPE": [
        (41.0630, 28.8095),
        (41.0688, 28.8675),
        (41.0842, 28.9105),
        (41.0958, 28.9585),
        (41.1018, 28.9912),
    ],
    "KOPRU_FSM_KAVACIK": [
        (41.1018, 28.9912),
        (41.0938, 29.0245),
        (41.0913, 29.0615),
        (41.0908, 29.0942),
        (41.0560, 29.1055),
    ],
    "BASIN_EKSPRES_IKITELLI": [
        (40.9922, 28.8238),
        (41.0150, 28.8170),
        (41.0380, 28.8115),
        (41.0628, 28.8075),
    ],
    "SAHIL_KENNEDY_TARIHI_YARIMADA": [
        (40.9752, 28.8758),
        (40.9896, 28.9165),
        (41.0022, 28.9555),
        (41.0168, 28.9725),
        (41.0418, 29.0045),
    ],
    "D100_KADIKOY_KOZYATAGI": [
        (41.0218, 29.0445),
        (40.9986, 29.0558),
        (40.9924, 29.0715),
        (40.9818, 29.0982),
    ],
    "D100_BOSTANCI_KARTAL": [
        (40.9818, 29.0982),
        (40.9648, 29.1185),
        (40.9355, 29.1562),
        (40.9052, 29.2015),
        (40.8878, 29.2425),
    ],
    "TEM_UMRANIYE_ATASEHIR": [
        (41.0245, 29.0685),
        (41.0248, 29.1165),
        (41.0185, 29.1580),
        (41.0010, 29.1240),
    ],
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


def download_gtfs_files(out_dir: str = "data/raw/gtfs"):
    os.makedirs(out_dir, exist_ok=True)
    ctx = get_ssl_context()
    for name, url in GTFS_URLS.items():
        fp = os.path.join(out_dir, f"{name}.csv")
        if os.path.exists(fp) and os.path.getsize(fp) > 500:
            print(f"[SKIP] GTFS {name}.csv mevcut ({os.path.getsize(fp):,} byte)")
            continue
        print(f"[DOWNLOAD] GTFS {name}.csv indiriliyor...")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
            raw = resp.read()
        with open(fp, "wb") as f:
            f.write(raw)
        print(f"[OK] {fp} ({len(raw):,} byte)")


def fetch_osrm_road_polylines(out_path: str = "data/raw/osrm_road_geometries.json"):
    ctx = get_ssl_context()
    road_geoms = {}
    if os.path.exists(out_path):
        try:
            with open(out_path, "r", encoding="utf-8") as f:
                road_geoms = json.load(f)
        except Exception:
            road_geoms = {}

    for corr_id, wps in ROAD_CORRIDOR_WAYPOINTS.items():
        if corr_id in road_geoms and len(road_geoms[corr_id]) > 10:
            print(f"[SKIP] OSRM {corr_id} mevcut ({len(road_geoms[corr_id])} nokta)")
            continue
        coords_param = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in wps)
        url = f"https://router.project-osrm.org/route/v1/driving/{coords_param}?overview=full&geometries=geojson"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "IstanbulTransitService/1.0"})
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            routes = data.get("routes", [])
            if routes:
                # GeoJSON [lon, lat] -> Leaflet [lat, lon]
                coords = routes[0]["geometry"]["coordinates"]
                # Nokta sayısını optimize et (~80-150 nokta yeterli akıcılık sağlar)
                step = max(1, len(coords) // 140)
                sampled = [[round(c[1], 5), round(c[0], 5)] for c in coords[::step]]
                if [round(coords[-1][1], 5), round(coords[-1][0], 5)] != sampled[-1]:
                    sampled.append([round(coords[-1][1], 5), round(coords[-1][0], 5)])
                road_geoms[corr_id] = sampled
                print(f"[OK] OSRM {corr_id}: {len(coords)} -> {len(sampled)} nokta")
                time.sleep(0.25)
                continue
        except Exception as e:
            print(f"[WARN] OSRM {corr_id} hata ({e}), waypoint fallback kullaniliyor.")
        road_geoms[corr_id] = [[lat, lon] for lat, lon in wps]

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(road_geoms, f, ensure_ascii=False, indent=2)
    print(f"[OK] Karayolu geometrileri kaydedildi: {out_path}")


if __name__ == "__main__":
    download_gtfs_files()
    fetch_osrm_road_polylines()
