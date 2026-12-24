"""
İstanbul Trafik ve Toplu Taşıma Yoğunluk Tahmin Servisi - Web & REST API Sunucusu.

Çalıştırma:
  C:\\msys64\\ucrt64\\bin\\python.exe app.py
Ardından tarayıcıda açın:
  http://localhost:8050
"""

import argparse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import sys
import urllib.parse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "src"))

from service.prediction_engine import IstanbulPredictionService

PREDICTION_SERVICE: IstanbulPredictionService | None = None
BENCHMARKS_DATA: list = []


def init_service():
    global PREDICTION_SERVICE, BENCHMARKS_DATA
    print("[BOOT] GBDT tahmin motoru ve İstanbul ulaşım ağı yükleniyor...", flush=True)
    PREDICTION_SERVICE = IstanbulPredictionService()
    bm_path = os.path.join(BASE_DIR, "data", "processed", "service_model_benchmarks.json")
    if os.path.exists(bm_path):
        with open(bm_path, "r", encoding="utf-8") as f:
            BENCHMARKS_DATA = json.load(f)
    print("[OK] Tahmin servisi hazır!", flush=True)


class ServiceRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Temiz konsol çıktısı
        sys.stdout.write(f"[HTTP] {self.address_string()} - {fmt % args}\n")
        sys.stdout.flush()

    def _send_json(self, payload: dict | list, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, rel_path: str):
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/").replace("..", "")
        full_path = os.path.join(BASE_DIR, "web", rel_path)
        if not os.path.isfile(full_path):
            self._send_json({"error": "Sayfa bulunamadı"}, status=404)
            return

        ctype, _ = mimetypes.guess_type(full_path)
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"

        with open(full_path, "rb") as f:
            content = f.read()

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if route == "/api/health":
                now = datetime.now()
                self._send_json({
                    "status": "ok",
                    "server_date": now.strftime("%Y-%m-%d"),
                    "server_hour": now.hour,
                    "engine": PREDICTION_SERVICE.bundle["version"],
                })
                return

            if route == "/api/network":
                now = datetime.now()
                self._send_json({
                    "server_now": {
                        "date": now.strftime("%Y-%m-%d"),
                        "hour": now.hour,
                    },
                    "geometries": PREDICTION_SERVICE.geometries,
                    "benchmarks": BENCHMARKS_DATA,
                })
                return

            if route == "/api/predict":
                now = datetime.now()
                date_str = qs.get("date", [now.strftime("%Y-%m-%d")])[0].strip()
                hour_raw = qs.get("hour", [str(now.hour)])[0].strip()
                try:
                    datetime.strptime(date_str, "%Y-%m-%d")
                except ValueError:
                    self._send_json({"error": "Geçersiz tarih formatı (YYYY-MM-DD bekleniyor)"}, status=400)
                    return
                try:
                    hour_val = max(0, min(23, int(hour_raw)))
                except ValueError:
                    hour_val = now.hour

                snapshot = PREDICTION_SERVICE.predict_snapshot(date_str, hour_val)
                self._send_json(snapshot)
                return

            self._serve_static(route)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)


def main():
    parser = argparse.ArgumentParser(description="İstanbul Trafik ve Toplu Taşıma Tahmin Servisi")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()

    init_service()
    server = ThreadingHTTPServer((args.host, args.port), ServiceRequestHandler)
    print(f"\n==============================================================", flush=True)
    print(f"  İstanbul Trafik ve Toplu Taşıma Yoğunluğu Tahmin Servisi", flush=True)
    print(f"  Adres : http://{args.host}:{args.port}", flush=True)
    print(f"==============================================================\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[INFO] Sunucu kapatıldı.")
        server.server_close()


if __name__ == "__main__":
    main()
