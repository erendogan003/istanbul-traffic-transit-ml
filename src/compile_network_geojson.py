"""
İBB Resmi GTFS shapes.csv, İBB Raylı Sistem istasyon koordinatları ve OSRM karayolu geometrilerini
birleştirerek 19 Doğrulanmış Karayolu Koridoru ve 14 Toplu Taşıma Hattı için
data/processed/istanbul_network_geometries.json dosyasını oluşturur.
"""

from collections import defaultdict
import csv
import json
import os

GTFS_ROUTE_MAP = {
    "26615": "MARMARAY",
    "1296": "M1",
    "1298": "M2",
    "1297": "M3",
    "1294": "M4",
    "7098": "M5",
    "28189": "M7",
    "28193": "M8",
    "28190": "M9",
    "4065": "T1",
    "1289": "T4",
}

T5_COORDS = [
    [41.0178, 28.9701],
    [41.0209, 28.9645],
    [41.0258, 28.9585],
    [41.0306, 28.9502],
    [41.0342, 28.9472],
    [41.0398, 28.9432],
    [41.0442, 28.9388],
    [41.0488, 28.9362],
    [41.0544, 28.9378],
    [41.0615, 28.9416],
    [41.0668, 28.9442],
    [41.0738, 28.9445],
    [41.0789, 28.9458],
    [41.0872, 28.9455],
]

# İBB rail_station_passengers_2024.csv içindeki resmi M11 istasyon koordinatları
# (Gayrettepe -> Kağıthane -> Hasdal -> Kemerburgaz -> Göktürk -> İhsaniye -> İstanbul Havalimanı -> Kargo -> Taşoluk -> Arnavutköy)
M11_COORDS = [
    [41.06624, 29.01170],
    [41.07350, 28.99350],
    [41.08046, 28.97580],
    [41.10120, 28.96120],
    [41.12179, 28.94700],
    [41.14030, 28.92870],
    [41.15885, 28.91045],
    [41.16820, 28.89760],
    [41.17749, 28.88481],
    [41.21020, 28.84700],
    [41.24234, 28.80931],
    [41.25120, 28.77600],
    [41.25588, 28.74277],
    [41.25575, 28.71330],
    [41.20677, 28.71483],
    [41.17767, 28.74881],
]

KEY_TRANSIT_HUBS = [
    {"name": "Yenikapı Aktarma Merkezi", "lat": 41.0052, "lon": 28.9517, "lines": ["M1", "M2", "MARMARAY"]},
    {"name": "Mecidiyeköy / Şişli", "lat": 41.0664, "lon": 28.9945, "lines": ["M2", "M7", "METROBUS"]},
    {"name": "Zincirlikuyu / Gayrettepe", "lat": 41.0685, "lon": 29.0112, "lines": ["M2", "M11", "METROBUS"]},
    {"name": "Kağıthane", "lat": 41.0805, "lon": 28.9758, "lines": ["M7", "M11"]},
    {"name": "İstanbul Havalimanı", "lat": 41.2559, "lon": 28.7428, "lines": ["M11"]},
    {"name": "Taksim", "lat": 41.0371, "lon": 28.9858, "lines": ["M2"]},
    {"name": "Levent", "lat": 41.0760, "lon": 29.0146, "lines": ["M2"]},
    {"name": "Cevizlibağ", "lat": 41.0165, "lon": 28.9202, "lines": ["METROBUS", "T1"]},
    {"name": "Zeytinburnu / Merter", "lat": 41.0072, "lon": 28.8910, "lines": ["M1", "T1", "METROBUS"]},
    {"name": "Bakırköy / İncirli", "lat": 40.9985, "lon": 28.8725, "lines": ["M1", "M3", "METROBUS"]},
    {"name": "Avcılar", "lat": 40.9855, "lon": 28.7230, "lines": ["METROBUS"]},
    {"name": "Mahmutbey", "lat": 41.0545, "lon": 28.8315, "lines": ["M3", "M7"]},
    {"name": "Eminönü / Sirkeci", "lat": 41.0162, "lon": 28.9735, "lines": ["T1", "T5", "MARMARAY"]},
    {"name": "Üsküdar", "lat": 41.0256, "lon": 29.0152, "lines": ["M5", "MARMARAY"]},
    {"name": "Altunizade", "lat": 41.0218, "lon": 29.0455, "lines": ["M5", "METROBUS"]},
    {"name": "Söğütlüçeşme / Kadıköy", "lat": 40.9908, "lon": 29.0375, "lines": ["M4", "MARMARAY", "METROBUS"]},
    {"name": "Ayrılık Çeşmesi", "lat": 41.0002, "lon": 29.0302, "lines": ["M4", "MARMARAY"]},
    {"name": "Kozyatağı", "lat": 40.9758, "lon": 29.0995, "lines": ["M4", "M8"]},
    {"name": "Bostancı", "lat": 40.9535, "lon": 29.0955, "lines": ["M4", "M8", "MARMARAY"]},
    {"name": "Dudullu", "lat": 41.0155, "lon": 29.1632, "lines": ["M5", "M8"]},
    {"name": "Kartal", "lat": 40.9062, "lon": 29.1905, "lines": ["M4", "MARMARAY"]},
]


def compile_geometries():
    with open("data/raw/osrm_road_geometries.json", "r", encoding="utf-8") as f:
        g1 = json.load(f)
    with open("data/raw/osrm_candidate_roads.json", "r", encoding="utf-8") as f:
        g2 = json.load(f)
    road_geoms = {**g1, **g2}

    with open("data/processed/network_metadata.json", "r", encoding="utf-8") as f:
        meta = json.load(f)

    route_shapes = defaultdict(set)
    with open("data/raw/gtfs/trips.csv", "r", encoding="cp1254", errors="replace") as f:
        for row in csv.DictReader(f):
            rid = row.get("route_id", "").strip()
            sid = row.get("shape_id", "").strip()
            if rid in GTFS_ROUTE_MAP and sid:
                route_shapes[rid].add(sid)

    wanted_shape_ids = set()
    for sids in route_shapes.values():
        wanted_shape_ids.update(sids)

    shape_points = defaultdict(list)
    with open("data/raw/gtfs/shapes.csv", "r", encoding="cp1254", errors="replace") as f:
        for row in csv.DictReader(f):
            sid = row.get("shape_id", "").strip()
            if sid in wanted_shape_ids:
                try:
                    seq = int(row["shape_pt_sequence"])
                    lat = float(row["shape_pt_lat"])
                    lon = float(row["shape_pt_lon"])
                    shape_points[sid].append((seq, lat, lon))
                except Exception:
                    continue

    transit_geoms = {}
    for rid, lid in GTFS_ROUTE_MAP.items():
        sids = route_shapes.get(rid, set())
        if not sids:
            continue
        best_sid = max(sids, key=lambda s: len(shape_points.get(s, [])))
        pts = sorted(shape_points[best_sid], key=lambda x: x[0])
        step = max(1, len(pts) // 160)
        sampled = [[round(lat, 5), round(lon, 5)] for _, lat, lon in pts[::step]]
        last_pt = [round(pts[-1][1], 5), round(pts[-1][2], 5)]
        if sampled and sampled[-1] != last_pt:
            sampled.append(last_pt)
        transit_geoms[lid] = sampled

    transit_geoms["T5"] = T5_COORDS
    transit_geoms["M11"] = M11_COORDS

    mb_segments = [
        road_geoms["D100_AVCILAR_KCEKMECE"],
        road_geoms["D100_BAKIRKOY_CEVIZLIBAG"],
        road_geoms["D100_HALIC_MECIDIYEKOY"],
        road_geoms["KOPRU_15_TEMMUZ_BESIKTAS"],
        [[41.0218, 29.0445], [41.0085, 29.0488], [40.9986, 29.0558], [40.9942, 29.0465], [40.9908, 29.0375]],
    ]
    mb_raw = []
    for seg in mb_segments:
        for lat, lon in seg:
            mb_raw.append([round(lat + 0.0014, 5), round(lon - 0.0008, 5)])
    mb_step = max(1, len(mb_raw) // 180)
    transit_geoms["METROBUS"] = mb_raw[::mb_step] + ([mb_raw[-1]] if mb_raw[-1] != mb_raw[::mb_step][-1] else [])

    compiled = {
        "roads": [
            {
                "id": cid,
                **cmeta,
                "coordinates": road_geoms[cid],
            }
            for cid, cmeta in meta["road_corridors"].items()
        ],
        "transit_lines": [
            {
                "id": lid,
                **lmeta,
                "coordinates": transit_geoms.get(lid, []),
            }
            for lid, lmeta in meta["transit_lines"].items()
        ],
        "hubs": KEY_TRANSIT_HUBS,
    }

    out_path = "data/processed/istanbul_network_geometries.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False)

    print(f"[OK] Harita ağ paketi derlendi: {out_path}")
    print(f"  -> Karayolları : {len(compiled['roads'])} adet")
    print(f"  -> Toplu Taşıma: {len(compiled['transit_lines'])} adet")


if __name__ == "__main__":
    compile_geometries()
