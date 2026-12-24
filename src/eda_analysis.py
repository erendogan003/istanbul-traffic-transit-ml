"""
Keşifsel Veri Analizi (EDA) ve Görselleştirme Scripti:
Hava Durumu (Yağmur/Kar) ve Takvim (Hafta Sonu, Resmi Tatil, Bayram Arifesi, Okul Açık/Kapalı)
etkilerinin İstanbul'daki 4 ana koridorun trafik hızına ve raylı sistem yolcu yoğunluğuna
etkisini analiz eder; özet istatistikleri (JSON/CSV) ve yüksek çözünürlüklü vektörel
grafikleri (reports/figures/*.svg) üretir.
"""

from collections import defaultdict
import csv
import json
import math
import os

CORRIDORS = [
    ("MECIDIYEKOY_SISLI", "Mecidiyeköy - Şişli (D-100 / M2-M7)", "#1f77b4"),
    ("BESIKTAS_KOPRU", "Beşiktaş - 15 Temmuz Köprü Bağlantısı", "#d62728"),
    ("KADIKOY_GOZTEPE", "Kadıköy - Göztepe (D-100 / M4-Marmaray)", "#2ca02c"),
    ("BAKIRKOY_CEVIZLIBAG", "Bakırköy - Cevizlibağ (D-100 / M1-T1)", "#ff7f0e"),
]


def pearson_corr(xs, ys):
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    denx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    deny = math.sqrt(sum((y - my) ** 2 for y in ys))
    if denx == 0 or deny == 0:
        return 0.0
    return num / (denx * deny)


def svg_header(w, h):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'style="background:#ffffff;font-family:\'Segoe UI\',Arial,sans-serif;">\n'
    )


def render_hourly_profiles_svg(hourly_data, out_path):
    w, h = 1100, 480
    svg = [svg_header(w, h)]
    svg.append(
        '<text x="550" y="32" text-anchor="middle" font-size="18" font-weight="bold" fill="#1a1a1a">'
        'İstanbul 4 Ana Çalışma Koridorunun Hafta İçi 24 Saatlik Trafik Hızı ve Araç Yoğunluğu (2023-2024)</text>\n'
    )

    # Sol Panel: Ortalama Hız (km/s), Sağ Panel: Toplam Araç Sayısı
    panels = [
        (70, 65, 440, 320, "Hafta İçi Saatlik Ortalama Trafik Hızı (km/s)", "Ortalama Hız (km/s)", "speed", 15, 65),
        (590, 65, 440, 320, "Hafta İçi Saatlik Ortalama Araç Geçişi", "Saatlik Araç Sayısı", "veh", 0, 5000),
    ]

    for px, py, pw, ph, title, ylabel, metric, ymin, ymax in panels:
        svg.append(f'<text x="{px + pw/2}" y="{py - 12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">{title}</text>\n')
        svg.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="#fafafa" stroke="#ccc" stroke-width="1"/>\n')

        # Rush hour highlight (07-10, 17-20)
        for h1, h2 in [(7, 10), (17, 20)]:
            rx1 = px + (h1 / 23.0) * pw
            rx2 = px + (h2 / 23.0) * pw
            svg.append(f'<rect x="{rx1:.1f}" y="{py}" width="{rx2-rx1:.1f}" height="{ph}" fill="#ffe5e5" opacity="0.7"/>\n')

        # Y gridlines
        for i in range(6):
            val = ymin + (ymax - ymin) * i / 5.0
            yy = py + ph - (i / 5.0) * ph
            svg.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
            lbl = f"{int(val)}" if ymax > 100 else f"{val:.0f}"
            svg.append(f'<text x="{px - 8}" y="{yy + 4:.1f}" text-anchor="end" font-size="11" fill="#555">{lbl}</text>\n')

        # X gridlines (hours)
        for hr in range(0, 24, 2):
            xx = px + (hr / 23.0) * pw
            svg.append(f'<line x1="{xx:.1f}" y1="{py}" x2="{xx:.1f}" y2="{py+ph}" stroke="#eee"/>\n')
            svg.append(f'<text x="{xx:.1f}" y="{py + ph + 18}" text-anchor="middle" font-size="11" fill="#444">{hr:02d}:00</text>\n')

        # Lines per corridor
        for corr, label, color in CORRIDORS:
            pts = []
            for hr in range(24):
                val = hourly_data[corr][hr][metric]
                xx = px + (hr / 23.0) * pw
                yy = py + ph - ((val - ymin) / (ymax - ymin)) * ph
                yy = max(py, min(py + ph, yy))
                pts.append((xx, yy))
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{poly}"/>\n')
            for x, y in pts:
                svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>\n')

    # Legend at bottom
    lx = 110
    ly = 435
    for corr, label, color in CORRIDORS:
        svg.append(f'<rect x="{lx}" y="{ly-10}" width="18" height="10" fill="{color}" rx="2"/>\n')
        svg.append(f'<text x="{lx + 24}" y="{ly-1}" font-size="11.5" font-weight="600" fill="#222">{label}</text>\n')
        lx += 235

    svg.append('</svg>\n')
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(svg)


def render_weather_impact_svg(weather_stats, rain_transit_stats, out_path):
    w, h = 1100, 460
    svg = [svg_header(w, h)]
    svg.append(
        '<text x="550" y="32" text-anchor="middle" font-size="18" font-weight="bold" fill="#1a1a1a">'
        'Hava Durumunun (Yağmur ve Sağanak/Kar) Trafik Hızı ve Raylı Sistem Talebine Etkisi (2023-2024)</text>\n'
    )

    # Sol Panel: Koridor Bazlı Zirve Saat Hızı
    px, py, pw, ph = 70, 70, 460, 310
    svg.append(f'<text x="{px+pw/2}" y="{py-12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">Zirve Saatlerde Yağışa Göre Ortalama Trafik Hızı (km/s)</text>\n')
    svg.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="#fafafa" stroke="#ccc"/>\n')

    ymax = 50.0
    for i in range(6):
        val = ymax * i / 5.0
        yy = py + ph - (i / 5.0) * ph
        svg.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        svg.append(f'<text x="{px-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">{val:.0f}</text>\n')

    cats = [("dry_rush_speed", "Açık / Yağışsız", "#2b8cbe"), ("rain_rush_speed", "Yağmurlu", "#f03b20"), ("heavy_rain_rush_speed", "Sağanak / Kar", "#756bb1")]
    short_names = ["Mecidiyeköy-Şişli", "Beşiktaş-Köprü", "Kadıköy-Göztepe", "Bakırköy-Cevizlibağ"]

    for idx, (corr, _, _) in enumerate(CORRIDORS):
        gx = px + 30 + idx * 108
        for c_i, (key, cname, col) in enumerate(cats):
            val = weather_stats[corr][key]
            bh = (val / ymax) * ph
            bx = gx + c_i * 26
            by = py + ph - bh
            svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="23" height="{bh:.1f}" fill="{col}" rx="2"/>\n')
            svg.append(f'<text x="{bx+11.5:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="9.5" font-weight="bold" fill="#222">{val:.1f}</text>\n')
        svg.append(f'<text x="{gx+38}" y="{py+ph+18}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#333">{short_names[idx]}</text>\n')

    # Legend left
    for c_i, (_, cname, col) in enumerate(cats):
        lx = px + 20 + c_i * 145
        svg.append(f'<rect x="{lx}" y="{py+ph+38}" width="14" height="12" fill="{col}" rx="2"/>\n')
        svg.append(f'<text x="{lx+20}" y="{py+ph+48}" font-size="11.5" fill="#222">{cname}</text>\n')

    # Sağ Panel: İş Günlerinde Yağışa Göre Raylı Sistem Yolcu Sayısı & Trafik Hızı
    px2, py2, pw2, ph2 = 600, 70, 440, 310
    svg.append(f'<text x="{px2+pw2/2}" y="{py2-12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">İş Günlerinde Yağış Şiddeti vs. Toplu Taşıma Yolcu Sayısı</text>\n')
    svg.append(f'<rect x="{px2}" y="{py2}" width="{pw2}" height="{ph2}" fill="#fafafa" stroke="#ccc"/>\n')

    p_max = 3.5
    for i in range(6):
        val = p_max * i / 5.0
        yy = py2 + ph2 - (i / 5.0) * ph2
        svg.append(f'<line x1="{px2}" y1="{yy:.1f}" x2="{px2+pw2}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        svg.append(f'<text x="{px2-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">{val:.1f}M</text>\n')

    r_groups = [("dry", "Yağışsız İş Günü", "#2ca02c"), ("mod_rain", "Yağmurlu (0.5-5mm)", "#1f77b4"), ("heavy_rain", "Kuvvetli Yağış (>=5mm)", "#d62728")]
    for idx, (rk, rlabel, rcol) in enumerate(r_groups):
        pax_m = rain_transit_stats[rk]["passengers"] / 1e6
        spd = rain_transit_stats[rk]["speed"]
        bh = (pax_m / p_max) * ph2
        bx = px2 + 50 + idx * 130
        by = py2 + ph2 - bh
        svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="75" height="{bh:.1f}" fill="{rcol}" opacity="0.88" rx="4"/>\n')
        svg.append(f'<text x="{bx+37.5:.1f}" y="{by-18:.1f}" text-anchor="middle" font-size="11" font-weight="bold" fill="{rcol}">{pax_m:.2f} Milyon</text>\n')
        svg.append(f'<text x="{bx+37.5:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="10" fill="#444">(Hız: {spd:.1f} km/s)</text>\n')
        svg.append(f'<text x="{bx+37.5:.1f}" y="{py2+ph2+18}" text-anchor="middle" font-size="11" font-weight="600" fill="#333">{rlabel}</text>\n')

    svg.append('</svg>\n')
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(svg)


def render_calendar_effect_svg(cal_stats, out_path):
    w, h = 1100, 450
    svg = [svg_header(w, h)]
    svg.append(
        '<text x="550" y="32" text-anchor="middle" font-size="18" font-weight="bold" fill="#1a1a1a">'
        'Okul Takvimi, Hafta Sonu, Bayram Arifesi ve Resmi Tatillerin Ulaşıma Etkisi (2023-2024)</text>\n'
    )

    cats = [
        ("Hafta İçi (Okul Açık)", "#d62728"),
        ("Hafta İçi (Okul Tatil/Yaz)", "#ff7f0e"),
        ("Bayram Arifesi", "#9467bd"),
        ("Hafta Sonu (Cmt-Paz)", "#1f77b4"),
        ("Resmi Tatil / Bayram", "#2ca02c"),
    ]

    # Sol Panel: Zirve Saat Trafik Hızı
    px, py, pw, ph = 70, 70, 450, 300
    svg.append(f'<text x="{px+pw/2}" y="{py-12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">Zirve Saat Ortalama Karayolu Hızı (km/s)</text>\n')
    svg.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="#fafafa" stroke="#ccc"/>\n')

    ymax1 = 55.0
    for i in range(6):
        val = ymax1 * i / 5.0
        yy = py + ph - (i / 5.0) * ph
        svg.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        svg.append(f'<text x="{px-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">{val:.0f}</text>\n')

    for idx, (ckey, col) in enumerate(cats):
        val = cal_stats[ckey]["rush_hour_avg_speed"]
        bh = (val / ymax1) * ph
        bx = px + 22 + idx * 85
        by = py + ph - bh
        svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="52" height="{bh:.1f}" fill="{col}" rx="3"/>\n')
        svg.append(f'<text x="{bx+26:.1f}" y="{by-6:.1f}" text-anchor="middle" font-size="10.5" font-weight="bold" fill="#222">{val:.1f}</text>\n')
        short_lbl = ckey.replace(" (", "\n(")
        parts = short_lbl.split("\n")
        for p_i, part in enumerate(parts):
            svg.append(f'<text x="{bx+26:.1f}" y="{py+ph+16+p_i*13}" text-anchor="middle" font-size="9.5" font-weight="600" fill="#333">{part}</text>\n')

    # Sağ Panel: Günlük Raylı Sistem Yolcu Sayısı (Milyon)
    px2, py2, pw2, ph2 = 590, 70, 450, 300
    svg.append(f'<text x="{px2+pw2/2}" y="{py2-12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">Günlük İstanbul Raylı Sistem Yolcu Sayısı (Milyon)</text>\n')
    svg.append(f'<rect x="{px2}" y="{py2}" width="{pw2}" height="{ph2}" fill="#fafafa" stroke="#ccc"/>\n')

    ymax2 = 3.5
    for i in range(6):
        val = ymax2 * i / 5.0
        yy = py2 + ph2 - (i / 5.0) * ph2
        svg.append(f'<line x1="{px2}" y1="{yy:.1f}" x2="{px2+pw2}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        svg.append(f'<text x="{px2-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">{val:.1f}M</text>\n')

    for idx, (ckey, col) in enumerate(cats):
        val = cal_stats[ckey]["istanbul_total_rail_passengers"] / 1e6
        bh = (val / ymax2) * ph2
        bx = px2 + 22 + idx * 85
        by = py2 + ph2 - bh
        svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="52" height="{bh:.1f}" fill="{col}" rx="3"/>\n')
        svg.append(f'<text x="{bx+26:.1f}" y="{by-6:.1f}" text-anchor="middle" font-size="10.5" font-weight="bold" fill="#222">{val:.2f}M</text>\n')
        short_lbl = ckey.replace(" (", "\n(")
        parts = short_lbl.split("\n")
        for p_i, part in enumerate(parts):
            svg.append(f'<text x="{bx+26:.1f}" y="{py2+ph2+16+p_i*13}" text-anchor="middle" font-size="9.5" font-weight="600" fill="#333">{part}</text>\n')

    svg.append('</svg>\n')
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(svg)


def run_eda():
    os.makedirs("reports/figures", exist_ok=True)

    with open("data/processed/istanbul_traffic_transport_master_2023_2024.csv", "r", encoding="utf-8") as f:
        hourly_rows = list(csv.DictReader(f))

    with open("data/processed/istanbul_traffic_transport_daily_2023_2024.csv", "r", encoding="utf-8") as f:
        daily_rows = list(csv.DictReader(f))

    # 1) Saatlik Koridor Profilleri (Hafta içi)
    hr_agg = defaultdict(lambda: defaultdict(lambda: [0.0, 0, 0]))
    for r in hourly_rows:
        if int(r["is_weekend"]) == 0:
            c = r["corridor"]
            h = int(r["hour"])
            hr_agg[c][h][0] += float(r["avg_speed"])
            hr_agg[c][h][1] += int(r["total_vehicles"])
            hr_agg[c][h][2] += 1

    hourly_data = {}
    for corr, _, _ in CORRIDORS:
        hourly_data[corr] = {}
        for h in range(24):
            s_spd, s_veh, cnt = hr_agg[corr][h]
            hourly_data[corr][h] = {
                "speed": round(s_spd / cnt, 2) if cnt else 0.0,
                "veh": round(s_veh / cnt, 1) if cnt else 0.0,
            }

    render_hourly_profiles_svg(hourly_data, "reports/figures/01_hourly_corridor_profiles.svg")

    # 2) Hava Durumu Etkisi (Zirve saat hafta içi)
    w_buckets = defaultdict(lambda: defaultdict(list))
    for r in hourly_rows:
        if int(r["is_weekend"]) == 0 and int(r["is_holiday"]) == 0 and int(r["is_rush_hour"]) == 1:
            c = r["corridor"]
            spd = float(r["avg_speed"])
            if int(r["is_snowy"]) == 1 or int(r["is_heavy_rain"]) == 1:
                w_buckets[c]["heavy"].append(spd)
            elif int(r["is_rainy"]) == 1:
                w_buckets[c]["rain"].append(spd)
            else:
                w_buckets[c]["dry"].append(spd)

    weather_stats = {}
    for corr, _, _ in CORRIDORS:
        dry_m = sum(w_buckets[corr]["dry"]) / len(w_buckets[corr]["dry"])
        rain_m = sum(w_buckets[corr]["rain"]) / len(w_buckets[corr]["rain"])
        heavy_m = sum(w_buckets[corr]["heavy"]) / len(w_buckets[corr]["heavy"])
        weather_stats[corr] = {
            "dry_rush_speed": round(dry_m, 2),
            "rain_rush_speed": round(rain_m, 2),
            "heavy_rain_rush_speed": round(heavy_m, 2),
            "speed_drop_pct": round((dry_m - heavy_m) / dry_m * 100.0, 2),
        }

    # Günlük yağış vs Raylı Sistem Yolcu Talebi (İş günleri)
    rt_buckets = {"dry": [[], []], "mod_rain": [[], []], "heavy_rain": [[], []]}
    for r in daily_rows:
        if int(r["is_weekend"]) == 0 and int(r["is_holiday"]) == 0:
            pax = int(r["istanbul_total_rail_passengers"])
            spd = float(r["rush_hour_avg_speed"])
            pr = float(r["total_precipitation_mm"])
            if pax <= 0:
                continue
            if pr >= 5.0:
                rt_buckets["heavy_rain"][0].append(pax)
                rt_buckets["heavy_rain"][1].append(spd)
            elif pr >= 0.5:
                rt_buckets["mod_rain"][0].append(pax)
                rt_buckets["mod_rain"][1].append(spd)
            else:
                rt_buckets["dry"][0].append(pax)
                rt_buckets["dry"][1].append(spd)

    rain_transit_stats = {}
    for k, (p_list, s_list) in rt_buckets.items():
        rain_transit_stats[k] = {
            "passengers": int(round(sum(p_list) / len(p_list))) if p_list else 0,
            "speed": round(sum(s_list) / len(s_list), 2) if s_list else 0.0,
            "day_count": len(p_list),
        }

    render_weather_impact_svg(weather_stats, rain_transit_stats, "reports/figures/02_weather_impact_on_traffic_and_transit.svg")

    # 3) Takvim ve Okul Etkisi
    cal_buckets = defaultdict(lambda: [[], [], []])
    for r in daily_rows:
        pax_c = int(r["corridor_rail_passengers"])
        pax_ist = int(r["istanbul_total_rail_passengers"])
        spd = float(r["rush_hour_avg_speed"])
        if pax_ist <= 0:
            continue
        if int(r["is_holiday"]) == 1:
            cat = "Resmi Tatil / Bayram"
        elif int(r["is_holiday_eve"]) == 1:
            cat = "Bayram Arifesi"
        elif int(r["is_weekend"]) == 1:
            cat = "Hafta Sonu (Cmt-Paz)"
        elif int(r["is_school_open"]) == 1:
            cat = "Hafta İçi (Okul Açık)"
        else:
            cat = "Hafta İçi (Okul Tatil/Yaz)"

        cal_buckets[cat][0].append(spd)
        cal_buckets[cat][1].append(pax_c)
        cal_buckets[cat][2].append(pax_ist)

    cal_stats = {}
    for cat, (s_l, pc_l, pi_l) in cal_buckets.items():
        cal_stats[cat] = {
            "rush_hour_avg_speed": round(sum(s_l) / len(s_l), 2),
            "corridor_rail_passengers": int(round(sum(pc_l) / len(pc_l))),
            "istanbul_total_rail_passengers": int(round(sum(pi_l) / len(pi_l))),
            "record_count": len(s_l),
        }

    render_calendar_effect_svg(cal_stats, "reports/figures/03_calendar_school_holiday_effect.svg")

    # 4) Korelasyon Analizi (Trafik Hızı vs Raylı Sistem Yolcu Yoğunluğu)
    corr_results = {}
    for corr, _, _ in CORRIDORS:
        sub = [r for r in daily_rows if r["corridor"] == corr and int(r["corridor_rail_passengers"]) > 1000]
        xs = [float(r["rush_hour_avg_speed"]) for r in sub]
        ys = [float(r["corridor_rail_passengers"]) for r in sub]
        corr_results[corr] = round(pearson_corr(xs, ys), 4)

    summary = {
        "total_hourly_records": len(hourly_rows),
        "total_daily_records": len(daily_rows),
        "weather_impact_on_rush_hour_speed": weather_stats,
        "rain_vs_transit_workdays": rain_transit_stats,
        "calendar_and_school_impact": cal_stats,
        "speed_vs_rail_passengers_correlation": corr_results,
    }

    with open("reports/eda_summary_stats.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print("[OK] EDA analizi tamamlandi: reports/eda_summary_stats.json ve 3 SVG grafik uretildi.")


if __name__ == "__main__":
    run_eda()
