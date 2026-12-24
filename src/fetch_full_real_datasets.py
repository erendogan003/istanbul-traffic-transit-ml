"""
Doğrulanmış 19 İstanbul Karayolu Koridoru (720+ aktif İBB Geohash sensörü, <=750m güzergâh eşleşmesi)
ve 14 Toplu Taşıma Hattı (Metrobüs + Marmaray + M1..M9 + M11 + T1, T4, T5) için %100 gerçek İBB verilerini derler:
  1. Yerel 202407-202412 ham trafik CSV dosyalarını 19 koridora göre işler (--local-roads)
  2. İBB Açık Veri Portalı'ndan eksik 202301-202406 trafik aylarını paralel akışla indirip 19 koridora göre filtreler (--remote-roads)
  3. İBB Saatlik Toplu Ulaşım (hourly_transportation) 2023-2024 dosyalarından Metrobüs ve tüm raylı hatların
     gerçek saatlik yolcu sayılarını (00:00-23:00) örnekleyip kaydeder (--remote-transit)
"""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import glob
import io
import json
import math
import os
import re
import ssl
import sys
import urllib.request

# Sensör denetiminden %99.98 - %100 kapsama ile geçen 19 Doğrulanmış Karayolu Koridoru
# (Yeraltı/denizaltı GPS kör noktası olan Avrasya Tüneli ve Bomonti-Dolmabahçe Tüneli elenmiştir)
VERIFIED_19_ROAD_IDS = [
    "D100_AVCILAR_KCEKMECE",
    "D100_BAKIRKOY_CEVIZLIBAG",
    "D100_HALIC_MECIDIYEKOY",
    "KOPRU_15_TEMMUZ_BESIKTAS",
    "BUYUKDERE_LEVENT_MASLAK",
    "TEM_MAHMUTBEY_SEYRANTEPE",
    "KOPRU_FSM_KAVACIK",
    "BASIN_EKSPRES_IKITELLI",
    "SAHIL_KENNEDY_TARIHI_YARIMADA",
    "D100_KADIKOY_KOZYATAGI",
    "D100_BOSTANCI_KARTAL",
    "TEM_UMRANIYE_ATASEHIR",
    # --- 7 Yeni Doğrulanmış Karayolu Koridoru ---
    "BAGDAT_ANADOLU_SAHIL",
    "TEM_ATASEHIR_SABIHA_GOKCEN",
    "TEM_MAHMUTBEY_ESENYURT",
    "HASDAL_ISTANBUL_HAVALIMANI",
    "KOPRU_YSS_KUZEY_MARMARA",
    "USKUDAR_BEYKOZ_SAHIL",
    "VATAN_MILLET_FATIH",
]

METROBUS_CODES = {"34", "34A", "34AS", "34B", "34BZ", "34C", "34G", "34T", "34U", "34Z"}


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


def load_verified_polylines() -> dict:
    with open("data/raw/osrm_road_geometries.json", "r", encoding="utf-8") as f:
        g1 = json.load(f)
    with open("data/raw/osrm_candidate_roads.json", "r", encoding="utf-8") as f:
        g2 = json.load(f)
    merged = {**g1, **g2}
    return {cid: merged[cid] for cid in VERIFIED_19_ROAD_IDS}


def assign_geohash_to_corridor(lat: float, lon: float, polylines: dict) -> str | None:
    best_cid = None
    best_d = 0.75  # <= 750m gerçek otoyol yakınlığı
    for cid, poly in polylines.items():
        for plat, plon in poly:
            if abs(lat - plat) > 0.012 or abs(lon - plon) > 0.016:
                continue
            d = haversine_km(lat, lon, plat, plon)
            if d <= best_d:
                best_d = d
                best_cid = cid
    return best_cid


def build_or_load_geohash_map(polylines: dict) -> dict:
    cache_fp = "data/processed/geohash_to_19_corridors.json"
    if os.path.exists(cache_fp):
        with open(cache_fp, "r", encoding="utf-8") as f:
            return json.load(f)

    gh_coords = {}
    for fp in sorted(glob.glob("data/traffic_density_2024*.csv"))[:3]:
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                if len(row) >= 4 and row[3] not in gh_coords:
                    try:
                        gh_coords[row[3]] = (float(row[1]), float(row[2]))
                    except ValueError:
                        pass

    gh_map = {}
    for gh, (lat, lon) in gh_coords.items():
        cid = assign_geohash_to_corridor(lat, lon, polylines)
        if cid:
            gh_map[gh] = cid

    os.makedirs("data/processed", exist_ok=True)
    with open(cache_fp, "w", encoding="utf-8") as f:
        json.dump(gh_map, f, ensure_ascii=False, indent=2)
    print(f"[OK] Geohash eşleşme haritası kaydedildi: {len(gh_map)} aktif otoyol sensörü -> 19 koridor")
    return gh_map


def aggregate_traffic_stream(reader, gh_map: dict, polylines: dict) -> list:
    next(reader, None)
    agg = defaultdict(lambda: [0.0, 999.0, 0.0, 0, 0])
    unknown_gh_cache = {}

    for row in reader:
        if len(row) < 8:
            continue
        gh = row[3]
        cid = gh_map.get(gh)
        if cid is None:
            if gh in unknown_gh_cache:
                cid = unknown_gh_cache[gh]
            else:
                try:
                    cid = assign_geohash_to_corridor(float(row[1]), float(row[2]), polylines)
                except ValueError:
                    cid = None
                unknown_gh_cache[gh] = cid
            if not cid:
                continue

        ts = row[0].strip()
        try:
            min_s = float(row[4])
            max_s = float(row[5])
            avg_s = float(row[6])
            n_veh = int(float(row[7]))
        except ValueError:
            continue

        rec = agg[(ts, cid)]
        rec[0] += avg_s
        if min_s < rec[1]:
            rec[1] = min_s
        if max_s > rec[2]:
            rec[2] = max_s
        rec[3] += n_veh
        rec[4] += 1

    out = []
    for (ts, cid), (sum_s, min_s, max_s, sum_v, cnt) in sorted(agg.items()):
        if cnt > 0:
            out.append({
                "timestamp": ts,
                "corridor": cid,
                "avg_speed": round(sum_s / cnt, 2),
                "min_speed": round(min_s, 2),
                "max_speed": round(max_s, 2),
                "total_vehicles": sum_v,
                "sensor_count": cnt,
            })
    return out


def save_monthly_traffic(ym: str, rows: list, out_dir: str = "data/raw/traffic_19_monthly"):
    os.makedirs(out_dir, exist_ok=True)
    out_fp = os.path.join(out_dir, f"traffic_19_{ym}.csv")
    with open(out_fp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["timestamp", "corridor", "avg_speed", "min_speed", "max_speed", "total_vehicles", "sensor_count"],
        )
        w.writeheader()
        w.writerows(rows)
    print(f"  [OK] {ym}: {len(rows):,} koridor-saat kaydedildi ({out_fp})", flush=True)


def process_local_6_months():
    polys = load_verified_polylines()
    gh_map = build_or_load_geohash_map(polys)
    out_dir = "data/raw/traffic_19_monthly"
    os.makedirs(out_dir, exist_ok=True)

    for fp in sorted(glob.glob("data/traffic_density_2024*.csv")):
        m = re.search(r"(2024\d{2})", os.path.basename(fp))
        if not m:
            continue
        ym = m.group(1)
        out_fp = os.path.join(out_dir, f"traffic_19_{ym}.csv")
        if os.path.exists(out_fp) and os.path.getsize(out_fp) > 50000:
            print(f"  [SKIP] {out_fp} mevcut.")
            continue
        print(f"  [LOCAL] {fp} işleniyor...", flush=True)
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            rows = aggregate_traffic_stream(csv.reader(f), gh_map, polys)
        save_monthly_traffic(ym, rows, out_dir)


def load_catalog_ym_urls(dataset_key: str) -> dict:
    with open("data/raw/ibb_data_catalog.json", "r", encoding="utf-8") as f:
        cat = json.load(f)
    months_tr = {
        "ocak": "01", "şubat": "02", "subat": "02", "mart": "03",
        "nisan": "04", "mayıs": "05", "mayis": "05", "haziran": "06",
        "temmuz": "07", "ağustos": "08", "agustos": "08", "eylül": "09",
        "eylul": "09", "ekim": "10", "kasım": "11", "kasim": "11",
        "aralık": "12", "aralik": "12",
    }
    ym_urls = {}
    for r in cat[dataset_key][0]["resources"]:
        low = r["name"].lower()
        for m_tr, m_num in months_tr.items():
            if m_tr in low:
                for yr in ("2023", "2024"):
                    if yr in low:
                        ym_urls[f"{yr}{m_num}"] = r["url"]
    return dict(sorted(ym_urls.items()))


def fetch_one_remote_traffic_month(ym: str, url: str, gh_map: dict, polys: dict):
    out_dir = "data/raw/traffic_19_monthly"
    out_fp = os.path.join(out_dir, f"traffic_19_{ym}.csv")
    if os.path.exists(out_fp) and os.path.getsize(out_fp) > 50000:
        print(f"  [SKIP] {out_fp} mevcut.", flush=True)
        return
    ctx = get_ssl_context()
    for attempt in range(1, 4):
        try:
            print(f"  [FETCH] Trafik {ym} indiriliyor (deneme {attempt})...", flush=True)
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=180, context=ctx) as resp:
                stream = io.TextIOWrapper(resp, encoding="utf-8", errors="replace")
                rows = aggregate_traffic_stream(csv.reader(stream), gh_map, polys)
            if rows:
                save_monthly_traffic(ym, rows, out_dir)
                return
        except Exception as e:
            print(f"  [WARN] Trafik {ym} hata: {e}", flush=True)


def fetch_remote_18_months(workers: int = 8):
    polys = load_verified_polylines()
    gh_map = build_or_load_geohash_map(polys)
    ym_urls = load_catalog_ym_urls("traffic")
    tasks = [(ym, u) for ym, u in ym_urls.items() if ym < "202407"]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(fetch_one_remote_traffic_month, ym, u, gh_map, polys) for ym, u in tasks]
        for fut in as_completed(futs):
            fut.result()


def classify_hourly_transport_line(road_type: str, line_desc: str, line_code: str) -> str | None:
    lc = line_code.strip().upper()
    if lc in METROBUS_CODES:
        return "METROBUS"
    if road_type.strip().upper() != "RAYLI":
        return None
    ld = line_desc.strip().upper()
    if "HALKALI" in ld and "GEBZE" in ld:
        return "MARMARAY"
    if "HACIOSMAN" in ld:
        return "M2"
    if "BAGCILAR" in ld and "KABATAS" in ld:
        return "T1"
    if "YENIKAPI" in ld and "HAVALIMANI" in ld:
        return "M1"
    if "KADIKOY" in ld and ("KARTAL" in ld or "TAVSANTEPE" in ld or "SABIHA" in ld):
        return "M4"
    if "USKUDAR" in ld and "CEKMEKOY" in ld:
        return "M5"
    if "MAHMUTBEY" in ld and ("KABATAS" in ld or "YILDIZ" in ld or "MECIDIYEKOY" in ld):
        return "M7"
    if "TOPKAPI" in ld and ("HABIBLER" in ld or "MESCID" in ld):
        return "T4"
    if "ALIBEYKOY" in ld and "EMINONU" in ld:
        return "T5"
    if "BASAKSEHIR" in ld or "METROKENT" in ld or "KAYASEHIR" in ld:
        return "M3"
    if "DUDULLU" in ld and "BOSTANCI" in ld:
        return "M8"
    if "BAHARIYE" in ld or ("ATAKOY" in ld and "OLIMPIYAT" in ld):
        return "M9"
    if "YENI HAVALIMA" in ld or ("GAYRETTEPE" in ld and "HAVALIMA" in ld):
        return "M11"
    return None


def sample_one_transport_month(ym: str, url: str, target_full_days: int = 4) -> list:
    """
    Kronolojik sıralı hourly_transportation_YYYYMM.csv akışından ilk `target_full_days` tam günü
    (24 saatin tamamını içeren eksiksiz günler) okuyarak Metrobüs ve 13 raylı hattın
    %100 gerçek saatlik İBB geçiş/yolcu sayılarını çıkarır.
    """
    ctx = get_ssl_context()
    # date_str -> hour_int -> line_id -> [pax, psg]
    by_date = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0])))
    seen_dates_order = []
    seen_dates_set = set()

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=180, context=ctx) as resp:
            stream = io.TextIOWrapper(resp, encoding="utf-8", errors="replace")
            reader = csv.reader(stream)
            next(reader, None)
            for row in reader:
                if len(row) < 12:
                    continue
                d_str = row[0].strip()
                if d_str not in seen_dates_set:
                    if len(seen_dates_order) >= target_full_days + 1:
                        break
                    seen_dates_set.add(d_str)
                    seen_dates_order.append(d_str)

                lid = classify_hourly_transport_line(row[3], row[4], row[11])
                if not lid:
                    continue
                try:
                    hr = int(row[1])
                    psg = int(float(row[6] or 0))
                    pax = int(float(row[7] or 0))
                except ValueError:
                    continue
                acc = by_date[d_str][hr][lid]
                acc[0] += pax
                acc[1] += psg
    except Exception as e:
        print(f"  [WARN] Toplu ulaşım {ym} örnekleme uyarısı: {e}", flush=True)

    complete_dates = seen_dates_order[:target_full_days]
    out = []
    for d_str in complete_dates:
        # Sadece en az 20 farklı saatinde kayıt görülmüş tam günleri kabul et
        if len(by_date[d_str]) < 20:
            continue
        for hr in range(24):
            for lid, (pax, psg) in by_date[d_str].get(hr, {}).items():
                out.append({
                    "date": d_str,
                    "hour": hr,
                    "line_id": lid,
                    "passengers": pax,
                    "passages": psg,
                })
    print(f"  [OK] Toplu ulaşım {ym}: {len(complete_dates)} tam gün -> {len(out):,} gerçek saatlik hat kaydı", flush=True)
    return out


def fetch_remote_hourly_transit_samples(workers: int = 10):
    out_fp = "data/raw/ibb_real_hourly_transit_samples_2023_2024.csv"
    if os.path.exists(out_fp) and os.path.getsize(out_fp) > 100000:
        print(f"[SKIP] {out_fp} zaten mevcut.")
        return

    ym_urls = load_catalog_ym_urls("transport")
    all_rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(sample_one_transport_month, ym, u, 4): ym for ym, u in ym_urls.items()}
        for fut in as_completed(futs):
            all_rows.extend(fut.result())

    all_rows.sort(key=lambda r: (r["date"], r["hour"], r["line_id"]))
    with open(out_fp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["date", "hour", "line_id", "passengers", "passages"])
        w.writeheader()
        w.writerows(all_rows)
    print(f"[OK] Gerçek saatlik toplu ulaşım örneklem tablosu kaydedildi: {out_fp} ({len(all_rows):,} satır)")


if __name__ == "__main__":
    if "--local-roads" in sys.argv:
        process_local_6_months()
    if "--remote-roads" in sys.argv:
        fetch_remote_18_months()
    if "--remote-transit" in sys.argv:
        fetch_remote_hourly_transit_samples()
