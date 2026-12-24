import os
import ssl
import urllib.request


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


def fetch_and_inspect(url: str, out_path: str):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60, context=get_ssl_context()) as resp:
        cl = resp.headers.get("Content-Length", "unknown")
        print(f"Downloading {out_path} (Size: {cl} bytes)...")
        data = resp.read()
        with open(out_path, "wb") as f:
            f.write(data)
    text = data[:2048].decode("utf-8", errors="replace")
    for i, line in enumerate(text.splitlines()[:6]):
        print(f"  [{i}] {line}")
    print()


if __name__ == "__main__":
    fetch_and_inspect(
        "https://data.ibb.gov.tr/dataset/ae3b2e4b-073a-48d0-8ef3-f28f19bcb19c/resource/5de4fee9-4b31-45f3-bb8d-f566e6a302af/download/rayl-sistemler-istasyon-bazl-yolcu-ve-yolculuk-saylar-2023.csv",
        "data/raw/rail_station_passengers_2023.csv",
    )
    fetch_and_inspect(
        "https://data.ibb.gov.tr/dataset/ae3b2e4b-073a-48d0-8ef3-f28f19bcb19c/resource/6028373f-6bcf-45a9-95a3-f3f741b4b55e/download/2024-yl-rayl-sistemler-istasyon-bazl-yolcu-ve-yolculuk-saylar.csv",
        "data/raw/rail_station_passengers_2024.csv",
    )
