"""
İBB Saatlik Toplu Ulaşım (hourly_transportation) dosyasının içeriğini ve indirme hızını ölçer.
İlk ~60 MB'ı akış halinde okuyup ulaşım türlerini, yol tiplerini ve hat adlarını listeler.
"""
import csv
import io
import os
import ssl
import time
import urllib.request
from collections import Counter

URL = "https://data.ibb.gov.tr/dataset/a6855ce7-4092-40a5-82b5-34cf3c7e36e3/resource/36f60fe4-6054-4660-88a6-bf09db0c1581/download/hourly_transportation_202401.csv"


def ctx():
    p = r"C:\msys64\ucrt64\etc\ssl\certs\ca-bundle.crt"
    if os.path.exists(p):
        return ssl.create_default_context(cafile=p)
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    return c


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    t0 = time.time()
    road_types = Counter()
    ttype = Counter()
    rail_lines = Counter()
    mb_lines = Counter()
    hours = Counter()
    n = 0
    with urllib.request.urlopen(req, timeout=60, context=ctx()) as resp:
        stream = io.TextIOWrapper(resp, encoding="utf-8", errors="replace")
        reader = csv.reader(stream)
        header = next(reader)
        print("HEADER:", header)
        for row in reader:
            n += 1
            if len(row) < 12:
                continue
            road_types[row[3]] += int(float(row[7] or 0))
            ttype[(row[2], row[3])] += 1
            hours[row[1]] += 1
            if row[3].upper() != "OTOYOL":
                rail_lines[row[4]] += int(float(row[7] or 0))
            ln = row[11].strip().upper()
            if ln.startswith("34") or "METROB" in row[4].upper():
                mb_lines[(ln, row[4])] += int(float(row[7] or 0))
            if n >= 450000:
                break
    dt = time.time() - t0
    print(f"rows={n:,} time={dt:.1f}s")
    print("ROAD TYPES (passengers):", road_types.most_common())
    print("TRANSPORT TYPE x ROAD TYPE:", ttype.most_common(20))
    print("HOURS seen:", sorted(hours.keys())[:5], "...", len(hours))
    print("NON-OTOYOL LINES:")
    for k, v in rail_lines.most_common(60):
        print("   ", v, k)
    print("METROBUS-LIKE LINES:")
    for k, v in mb_lines.most_common(30):
        print("   ", v, k)


if __name__ == "__main__":
    main()
