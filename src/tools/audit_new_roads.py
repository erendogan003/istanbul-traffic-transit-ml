"""
Aday yeni İstanbul karayolu koridorlarının OSRM gerçek yol eğrilerini çeker ve
elimizdeki gerçek İBB sensör verilerinde (traffic_density_202407..202412) her koridorun
güzergâh yakınlığındaki (<= 850m / Geohash-6 hücresi) gerçek sensör sayısını,
saatlik veri eksiksizlik oranını (% kapsama) ve gece/zirve hız fiziğini denetler.
"""

import csv
import glob
import json
import math
import os
import ssl
import time
import urllib.request
from collections import defaultdict

# Mevcut 12 koridor + Aday 9 yeni koridor (Toplam 21 koridor adayı)
CANDIDATE_NEW_WAYPOINTS = {
    "BAGDAT_ANADOLU_SAHIL": {
        "name": "Bağdat Cd. & Anadolu Sahil Yolu (Kadıköy – Bostancı – Kartal)",
        "side": "Anadolu Yakası",
        "road_code": "Anadolu Sahil",
        "parallel_transit": ["MARMARAY", "M4"],
        "waypoints": [
            (40.9805, 29.0382),  # Fenerbahçe / Kızıltoprak
            (40.9672, 29.0675),  # Caddebostan / Suadiye
            (40.9518, 29.0942),  # Bostancı Sahil
            (40.9195, 29.1325),  # Maltepe Sahil
            (40.8882, 29.1855),  # Kartal Sahil
        ],
    },
    "TEM_ATASEHIR_SABIHA_GOKCEN": {
        "name": "TEM Anadolu Doğu (Ataşehir – Sultanbeyli – Kurtköy / Sabiha Gökçen)",
        "side": "Anadolu Yakası",
        "road_code": "TEM (O-4) Doğu",
        "parallel_transit": ["M4", "M5"],
        "waypoints": [
            (40.9985, 29.1385),  # Ataşehir / Samandıra kavşağı
            (40.9825, 29.2105),  # Samandıra - Sultanbeyli
            (40.9580, 29.2745),  # Sultanbeyli Doğu
            (40.9285, 29.3145),  # Kurtköy / Sabiha Gökçen Gişeler
        ],
    },
    "TEM_MAHMUTBEY_ESENYURT": {
        "name": "TEM Avrupa Batı (Mahmutbey – Bahçeşehir – Esenyurt – Hadımköy)",
        "side": "Avrupa Yakası",
        "road_code": "TEM (O-3) Batı",
        "parallel_transit": ["M3", "M7"],
        "waypoints": [
            (41.0630, 28.8095),  # Mahmutbey Gişeler
            (41.0642, 28.7545),  # Halkalı / İkitelli Batı TEM
            (41.0665, 28.6915),  # Ispartakule / Bahçeşehir
            (41.0615, 28.6340),  # Esenyurt / Hadımköy Gişeler
        ],
    },
    "HASDAL_ISTANBUL_HAVALIMANI": {
        "name": "İstanbul Havalimanı Yolu (Hasdal – Kemerburgaz – Göktürk – İGA)",
        "side": "Avrupa Yakası",
        "road_code": "D-020 / Havalimanı",
        "parallel_transit": ["M2", "M7"],
        "waypoints": [
            (41.0958, 28.9585),  # Hasdal Kavşağı
            (41.1535, 28.9165),  # Kemerburgaz
            (41.1852, 28.8825),  # Göktürk / İhsaniye
            (41.2465, 28.7525),  # İstanbul Havalimanı Bağlantısı
        ],
    },
    "KOPRU_YSS_KUZEY_MARMARA": {
        "name": "Kuzey Marmara Otoyolu & Yavuz Sultan Selim (3. Boğaz) Köprüsü",
        "side": "Boğaz Geçişi",
        "road_code": "O-7 / YSS Köprüsü",
        "parallel_transit": [],
        "waypoints": [
            (41.1865, 28.9520),  # Odayeri / Uskumruköy yaklaşımı
            (41.2095, 29.0620),  # Garipçe (Avrupa Kulesi)
            (41.2030, 29.1125),  # YSS Köprüsü Orta / Poyrazköy
            (41.1745, 29.1765),  # Riva / Hüseyinli çıkışı
        ],
    },
    "PIYALEPASA_BOMONTI_DOLMABAHCE": {
        "name": "Kağıthane – Piyalepaşa – Bomonti – Dolmabahçe Tünel Aksı",
        "side": "Avrupa Yakası",
        "road_code": "İç Şehir Tünel Aksı",
        "parallel_transit": ["M2", "M7", "T1"],
        "waypoints": [
            (41.0802, 28.9732),  # Kağıthane Merkez / Cendere
            (41.0578, 28.9738),  # Piyalepaşa / Bomonti
            (41.0452, 28.9885),  # Taksim / Maçka Tünel yaklaşımı
            (41.0394, 28.9992),  # Dolmabahçe / Beşiktaş
        ],
    },
    "USKUDAR_BEYKOZ_SAHIL": {
        "name": "Anadolu Boğaz Sahil Yolu (Üsküdar – Çengelköy – Kavacık – Beykoz)",
        "side": "Anadolu Yakası",
        "road_code": "Boğaz Sahil Anadolu",
        "parallel_transit": ["M5", "MARMARAY"],
        "waypoints": [
            (41.0265, 29.0165),  # Üsküdar Meydan
            (41.0505, 29.0525),  # Çengelköy
            (41.0842, 29.0675),  # Anadolu Hisarı / Küçüksu
            (41.1215, 29.0925),  # Paşabahçe / Beykoz
        ],
    },
    "VATAN_MILLET_FATIH": {
        "name": "Tarihi Yarımada Ana Arterler (Cevizlibağ – Vatan / Millet Cd. – Aksaray – Unkapanı)",
        "side": "Avrupa Yakası",
        "road_code": "Vatan / Atatürk Blv.",
        "parallel_transit": ["M1", "T1", "M2"],
        "waypoints": [
            (41.0205, 28.9185),  # Topkapı / Cevizlibağ
            (41.0168, 28.9388),  # Vatan Caddesi (Adnan Menderes Blv.)
            (41.0108, 28.9525),  # Aksaray
            (41.0218, 28.9635),  # Atatürk Bulvarı / Unkapanı Köprüsü
        ],
    },
    "AVRASYA_TUNELI_GECISI": {
        "name": "Avrasya Tüneli ve Yaklaşım Yolları (Kazlıçeşme – Yenikapı – Göztepe)",
        "side": "Boğaz Geçişi",
        "road_code": "Avrasya Tüneli",
        "parallel_transit": ["MARMARAY"],
        "waypoints": [
            (40.9965, 28.9435),
            (41.0012, 28.9780),
            (41.0018, 29.0215),
            (40.9985, 29.0465),
        ],
    },
}


def get_ssl_context():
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


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def min_dist_to_polyline_km(lat, lon, poly):
    best = 999.0
    for plat, plon in poly:
        # Hızlı ön eleme
        if abs(lat - plat) > 0.015 or abs(lon - plon) > 0.02:
            continue
        d = haversine_km(lat, lon, plat, plon)
        if d < best:
            best = d
    return best


def fetch_candidate_osrm():
    out_fp = "data/raw/osrm_candidate_roads.json"
    geoms = {}
    if os.path.exists(out_fp):
        with open(out_fp, "r", encoding="utf-8") as f:
            geoms = json.load(f)

    ctx = get_ssl_context()
    for cid, meta in CANDIDATE_NEW_WAYPOINTS.items():
        if cid in geoms and len(geoms[cid]) > 15:
            continue
        wps = meta["waypoints"]
        coords_param = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in wps)
        url = f"https://router.project-osrm.org/route/v1/driving/{coords_param}?overview=full&geometries=geojson"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "IstanbulTransitAudit/1.0"})
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            routes = data.get("routes", [])
            if routes:
                coords = routes[0]["geometry"]["coordinates"]
                step = max(1, len(coords) // 160)
                sampled = [[round(c[1], 5), round(c[0], 5)] for c in coords[::step]]
                last_pt = [round(coords[-1][1], 5), round(coords[-1][0], 5)]
                if sampled[-1] != last_pt:
                    sampled.append(last_pt)
                geoms[cid] = sampled
                print(f"[OSRM OK] {cid}: {len(sampled)} nokta")
                time.sleep(0.2)
                continue
        except Exception as e:
            print(f"[OSRM WARN] {cid}: {e}")
        geoms[cid] = [[la, lo] for la, lo in wps]

    with open(out_fp, "w", encoding="utf-8") as f:
        json.dump(geoms, f, ensure_ascii=False, indent=2)
    return geoms


def audit_sensors(cand_geoms: dict):
    with open("data/raw/osrm_road_geometries.json", "r", encoding="utf-8") as f:
        existing_geoms = json.load(f)

    all_polys = {**existing_geoms, **cand_geoms}

    # 1. İlk dosyadan tüm benzersiz (geohash -> (lat, lon)) sensör hücrelerini çıkar
    files = sorted(glob.glob("data/traffic_density_2024*.csv"))
    unique_geohashes = {}
    print("[AUDIT] Benzersiz İBB sensör konumları taranıyor...")
    for fp in files[:2]:
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                gh = row[3]
                if gh not in unique_geohashes:
                    try:
                        unique_geohashes[gh] = (float(row[1]), float(row[2]))
                    except ValueError:
                        pass

    print(f"  -> İstanbul genelinde {len(unique_geohashes):,} benzersiz İBB Geohash sensör hücresi bulundu.")

    # Her sensörü <= 0.75 km mesafedeki EN YAKIN karayolu güzergâhına eşle (çakışma/yan sokak kirliliği sıfır!)
    gh_to_corridor = {}
    corridor_sensors = defaultdict(list)
    for gh, (lat, lon) in unique_geohashes.items():
        best_cid = None
        best_d = 0.75  # maksimum 750 metre (1 Geohash-6 hücresi yarıçapı)
        for cid, poly in all_polys.items():
            d = min_dist_to_polyline_km(lat, lon, poly)
            if d <= best_d:
                best_d = d
                best_cid = cid
        if best_cid:
            gh_to_corridor[gh] = best_cid
            corridor_sensors[best_cid].append((gh, round(lat, 4), round(lon, 4), round(best_d, 3)))

    # 2. 6 aylık tüm saatlerde (202407 - 202412) saatlik kapsama ve hız dağılımını ölç
    all_timestamps = set()
    corr_ts_seen = defaultdict(set)
    night_speeds = defaultdict(list)
    rush_speeds = defaultdict(list)
    veh_totals = defaultdict(lambda: defaultdict(int))

    for fp in files:
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                if len(row) < 8:
                    continue
                ts = row[0].strip()
                all_timestamps.add(ts)
                cid = gh_to_corridor.get(row[3])
                if not cid:
                    continue
                corr_ts_seen[cid].add(ts)
                try:
                    hr = int(ts[11:13])
                    spd = float(row[6])
                    veh = int(float(row[7]))
                except ValueError:
                    continue
                veh_totals[cid][ts] += veh
                if 2 <= hr <= 4:
                    night_speeds[cid].append(spd)
                elif hr in (8, 18):
                    rush_speeds[cid].append(spd)

    total_ts = len(all_timestamps)
    print(f"\n=== GERÇEK İBB SENSÖR DENETİM RAPORU (Toplam Saat: {total_ts:,}) ===")
    report = {}
    for cid in list(existing_geoms.keys()) + list(cand_geoms.keys()):
        is_new = cid in cand_geoms
        n_sens = len(corridor_sensors[cid])
        cov_pct = (len(corr_ts_seen[cid]) / total_ts * 100.0) if total_ts else 0.0
        ns = night_speeds[cid]
        rs = rush_speeds[cid]
        mean_night = (sum(ns) / len(ns)) if ns else 0.0
        mean_rush = (sum(rs) / len(rs)) if rs else 0.0
        v_list = list(veh_totals[cid].values())
        mean_veh = (sum(v_list) / len(v_list)) if v_list else 0.0
        tag = "[YENİ ADAY]" if is_new else "[MEVCUT]   "
        print(
            f"{tag} {cid:30s} | Sensör={n_sens:2d} | Saat Kapsama=%{cov_pct:6.2f} | "
            f"Gece={mean_night:4.1f} km/s | Zirve={mean_rush:4.1f} km/s | Ort.Araç={mean_veh:6.0f}/sa"
        )
        report[cid] = {
            "is_new": is_new,
            "sensor_count": n_sens,
            "coverage_pct": round(cov_pct, 2),
            "mean_night_speed": round(mean_night, 1),
            "mean_rush_speed": round(mean_rush, 1),
            "mean_hourly_vehicles": int(round(mean_veh)),
        }

    with open("data/processed/road_sensor_audit_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    import sys
    if "--fetch-only" in sys.argv:
        fetch_candidate_osrm()
    elif "--audit-only" in sys.argv:
        with open("data/raw/osrm_candidate_roads.json", "r", encoding="utf-8") as f:
            c_geoms = json.load(f)
        audit_sensors(c_geoms)
    else:
        c_geoms = fetch_candidate_osrm()
        audit_sensors(c_geoms)
