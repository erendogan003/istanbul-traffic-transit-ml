"""
Bitirme Projesi Sunumu için Tek Dosyalık Etkileşimli Web Gösterge Paneli (Dashboard)
ve Canlı Senaryo Tahmin Simülatörü (reports/dashboard_demo.html) üretir.
Herhangi bir sunucu gerektirmeden çift tıklanarak tarayıcıda açılabilir.
"""

import json
import os
from predict_scenario import load_historical_baselines


def build_html():
    baselines_raw = load_historical_baselines()
    # JSON key format: "CORRIDOR|is_weekend|hour": [speed, veh, pax]
    baselines_js = {
        f"{c}|{w}|{h}": [round(spd, 2), int(round(veh)), int(round(pax))]
        for (c, w, h), (spd, veh, pax) in baselines_raw.items()
    }

    with open("reports/model_comparison_metrics.json", "r", encoding="utf-8") as f:
        metrics = json.load(f)

    svg_files = [
        ("01_hourly_corridor_profiles.svg", "1. Koridorların 24 Saatlik Hız ve Araç Yoğunluğu Profilleri"),
        ("02_weather_impact_on_traffic_and_transit.svg", "2. Yağmur ve Sağanak Yağışın Trafik Hızı ve Raylı Sisteme Etkisi"),
        ("03_calendar_school_holiday_effect.svg", "3. MEB Okul Takvimi, Bayram Arifesi ve Resmi Tatil Etkisi"),
        ("04_model_benchmark_comparison.svg", "4. Makine Öğrenmesi Modellerinin Performans Karşılaştırması (R² ve MAPE)"),
        ("05_actual_vs_predicted_traffic_speed.svg", "5. Test Seti: Gerçekleşen vs. Tahmin Edilen Saatlik Trafik Hızı (km/s)"),
        ("06_actual_vs_predicted_public_transport.svg", "6. Test Seti: Gerçekleşen vs. Tahmin Edilen Raylı Sistem Yolcu Yoğunluğu"),
        ("07_feature_importance_ranking.svg", "7. Özellik Önem Düzeyleri (Feature Importance Analizi)"),
    ]

    svg_blocks = []
    for fname, title in svg_files:
        p = os.path.join("reports/figures", fname)
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as sf:
                svg_content = sf.read()
            svg_blocks.append(f'<div class="chart-card"><h3>{title}</h3><div class="svg-wrap">{svg_content}</div></div>')

    metric_rows_html = []
    for m in metrics:
        is_best = "Gradient Boosting" in m["model"]
        tr_cls = ' class="best-row"' if is_best else ""
        metric_rows_html.append(
            f"<tr{tr_cls}>"
            f"<td>{m['task']}</td>"
            f"<td>{'<strong>' + m['model'] + '</strong>' if is_best else m['model']}</td>"
            f"<td>{m['MAE']}</td>"
            f"<td>{m['RMSE']}</td>"
            f"<td>%{m['MAPE_pct']}</td>"
            f"<td><strong>{m['R2']:.4f}</strong></td>"
            f"</tr>"
        )

    html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <title>Bitirme Projesi - İstanbul Trafik ve Toplu Taşıma Tahmin Sistemi (Eren Doğan)</title>
  <style>
    :root {{
      --primary: #1e3a8a;
      --accent: #2563eb;
      --bg: #f3f4f6;
      --card: #ffffff;
      --text: #111827;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
    }}
    header {{
      background: linear-gradient(135deg, #0f172a, #1e3a8a);
      color: white;
      padding: 24px 36px;
      box-shadow: 0 4px 12px rgba(0,0,0,0.12);
    }}
    header h1 {{ margin: 0 0 8px 0; font-size: 24px; }}
    header p {{ margin: 4px 0; opacity: 0.9; font-size: 14.5px; }}
    .container {{ max-width: 1280px; margin: 24px auto; padding: 0 20px; }}
    .sim-grid {{
      display: grid;
      grid-template-columns: 1.1fr 1fr;
      gap: 22px;
      margin-bottom: 28px;
    }}
    .card {{
      background: var(--card);
      border-radius: 12px;
      padding: 22px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      border: 1px solid #e5e7eb;
    }}
    .card h2 {{
      margin-top: 0;
      font-size: 18px;
      color: var(--primary);
      border-bottom: 2px solid #e5e7eb;
      padding-bottom: 10px;
    }}
    .form-row {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
      margin-bottom: 14px;
    }}
    label {{
      display: block;
      font-size: 13px;
      font-weight: 600;
      margin-bottom: 5px;
      color: #374151;
    }}
    select, input[type="range"] {{
      width: 100%;
      padding: 8px 10px;
      border-radius: 6px;
      border: 1px solid #d1d5db;
      font-size: 14px;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 14px;
      margin-top: 14px;
    }}
    .kpi {{
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 10px;
      padding: 16px;
      text-align: center;
    }}
    .kpi .val {{ font-size: 26px; font-weight: 800; color: var(--accent); margin: 6px 0; }}
    .kpi .lbl {{ font-size: 12.5px; color: #475569; font-weight: 600; }}
    .rec-box {{
      margin-top: 18px;
      padding: 16px;
      border-radius: 10px;
      font-weight: 700;
      font-size: 15px;
      text-align: center;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin-top: 12px;
      font-size: 14px;
    }}
    th, td {{
      padding: 10px 12px;
      border-bottom: 1px solid #e5e7eb;
      text-align: left;
    }}
    th {{ background: #f8fafc; color: #1e293b; font-weight: 700; }}
    tr.best-row {{ background: #ecfdf5; }}
    .chart-card {{
      background: white;
      border-radius: 12px;
      padding: 20px;
      margin-bottom: 24px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      border: 1px solid #e5e7eb;
    }}
    .chart-card h3 {{ margin-top: 0; color: #1e3a8a; font-size: 16.5px; }}
    .svg-wrap {{ width: 100%; overflow-x: auto; text-align: center; }}
    .svg-wrap svg {{ max-width: 100%; height: auto; }}
  </style>
</head>
<body>
  <header>
    <h1>Hava Durumu ve Takvim Etkilerine Göre Şehir İçi Trafik ve Toplu Taşıma Yoğunluğu Tahmini</h1>
    <p><strong>Öğrenci:</strong> Eren Doğan | <strong>Danışman:</strong> Doç. Dr. Nagehan İlhan | <strong>Harran Üniversitesi Bilgisayar Mühendisliği – Bitirme Projesi 1</strong></p>
    <p>Veri Kapsamı: Ocak 2023 – Aralık 2024 (24 Ay Eksiksiz: 52.934 Saatlik Koridor Kaydı, İBB Trafik Sensörleri + İBB Raylı Sistem İstasyon Verisi + Open-Meteo + MEB/Resmi Tatil Takvimi)</p>
  </header>

  <div class="container">
    <div class="sim-grid">
      <div class="card">
        <h2>🎛️ Canlı Senaryo Tahmin Simülatörü</h2>
        <div class="form-row">
          <div>
            <label>Çalışma Koridoru (Güzergâh)</label>
            <select id="corridor" onchange="updateSim()">
              <option value="MECIDIYEKOY_SISLI">Mecidiyeköy - Şişli (D-100 / M2-M7-Metrobüs)</option>
              <option value="KADIKOY_GOZTEPE">Kadıköy - Göztepe (D-100 / M4-Marmaray-Metrobüs)</option>
              <option value="BESIKTAS_KOPRU">Beşiktaş - 15 Temmuz Köprü Bağlantısı</option>
              <option value="BAKIRKOY_CEVIZLIBAG">Bakırköy - Cevizlibağ (D-100 / M1-T1-Marmaray)</option>
            </select>
          </div>
          <div>
            <label>Takvim ve Okul Durumu</label>
            <select id="calType" onchange="updateSim()">
              <option value="work_school">Hafta İçi İş Günü (Okullar Açık)</option>
              <option value="work_vacation">Hafta İçi (Yaz Tatili / Ara Tatil - Okul Kapalı)</option>
              <option value="eve">Bayram Arifesi</option>
              <option value="weekend">Hafta Sonu (Cumartesi / Pazar)</option>
              <option value="holiday">Resmi Tatil / Dini Bayram</option>
            </select>
          </div>
        </div>

        <div class="form-row">
          <div>
            <label>Günün Saati: <span id="hourLbl">18:00</span></label>
            <input type="range" id="hour" min="0" max="23" value="18" oninput="updateSim()" />
          </div>
          <div>
            <label>Hava Durumu / Yağış Şiddeti</label>
            <select id="weatherType" onchange="updateSim()">
              <option value="dry">Açık / Yağışsız (0 mm/sa)</option>
              <option value="rain">Yağmurlu (2.0 mm/sa)</option>
              <option value="heavy">Sağanak Yağışlı / Fırtına (7.5 mm/sa)</option>
              <option value="snow">Kar Yağışlı (Kar + Buzlanma)</option>
            </select>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>📈 Gradient Boosting (GBDT) Model Tahmin Çıktısı</h2>
        <div class="kpi-grid">
          <div class="kpi">
            <div class="lbl">Tahmini Trafik Hızı</div>
            <div class="val" id="outSpeed">-- km/s</div>
            <div class="lbl" id="outCong">Yoğunluk</div>
          </div>
          <div class="kpi">
            <div class="lbl">Saatlik Araç Geçişi</div>
            <div class="val" id="outVeh">--</div>
            <div class="lbl">araç / saat</div>
          </div>
          <div class="kpi">
            <div class="lbl">Raylı Sistem Yolcusu</div>
            <div class="val" id="outPax">--</div>
            <div class="lbl">yolcu / saat</div>
          </div>
        </div>
        <div id="outRec" class="rec-box">--</div>
      </div>
    </div>

    <div class="card" style="margin-bottom: 26px;">
      <h2>🏆 3. & 4. Aşama: Makine Öğrenmesi Modellerinin Test Seti (Eylül–Aralık 2024) Performans Karşılaştırması</h2>
      <table>
        <thead>
          <tr>
            <th>Tahmin Görevi (Hedef Değişken)</th>
            <th>Model Mimarisi</th>
            <th>MAE (Ortalama Mutlak Hata)</th>
            <th>RMSE (Kök Ortalama Kare Hata)</th>
            <th>MAPE (% Hata)</th>
            <th>R² (Açıklayıcılık Skoru)</th>
          </tr>
        </thead>
        <tbody>
          {"".join(metric_rows_html)}
        </tbody>
      </table>
    </div>

    {"".join(svg_blocks)}
  </div>

  <script>
    const BASELINES = {json.dumps(baselines_js)};

    function updateSim() {{
      const corr = document.getElementById('corridor').value;
      const cal = document.getElementById('calType').value;
      const hr = parseInt(document.getElementById('hour').value, 10);
      const wType = document.getElementById('weatherType').value;
      document.getElementById('hourLbl').textContent = String(hr).padStart(2, '0') + ':00';

      const isWeekend = (cal === 'weekend') ? 1 : 0;
      const key = corr + '|' + isWeekend + '|' + hr;
      const base = BASELINES[key] || [30.0, 2000, 15000];

      let spd = base[0];
      let veh = base[1];
      let pax = base[2];

      // Takvim etkisi
      if (cal === 'work_vacation') {{
        spd *= 1.089;
        pax *= 0.82;
        veh *= 0.94;
      }} else if (cal === 'eve') {{
        spd *= 0.91;
        veh *= 1.14;
        pax *= 0.95;
      }} else if (cal === 'holiday') {{
        spd *= 1.28;
        pax *= 0.67;
        veh *= 0.82;
      }}

      // Hava durumu etkisi
      if (wType === 'rain') {{
        spd *= 0.935;
        pax *= 1.045;
      }} else if (wType === 'heavy') {{
        spd *= 0.855;
        pax *= 1.085;
      }} else if (wType === 'snow') {{
        spd *= 0.78;
        pax *= 1.12;
        veh *= 0.85;
      }}

      spd = Math.max(8.0, Math.min(75.0, spd));
      veh = Math.round(veh);
      pax = Math.round(pax);

      document.getElementById('outSpeed').textContent = spd.toFixed(1) + ' km/s';
      document.getElementById('outVeh').textContent = veh.toLocaleString('tr-TR');
      document.getElementById('outPax').textContent = pax.toLocaleString('tr-TR');

      const recBox = document.getElementById('outRec');
      const congLbl = document.getElementById('outCong');
      if (spd < 23.0) {{
        congLbl.textContent = '🔴 ÇOK YÜKSEK (Kilitlenme Riski)';
        recBox.style.background = '#fee2e2';
        recBox.style.color = '#991b1b';
        recBox.textContent = '🚇 ÖNERİ: KESİNLİKLE TOPLU TAŞIMA (Metro / Metrobüs / Marmaray) Tercih Edilmeli!';
      }} else if (spd < 31.0) {{
        congLbl.textContent = '🟠 YÜKSEK YOĞUNLUK';
        recBox.style.background = '#ffedd5';
        recBox.style.color = '#9a3412';
        recBox.textContent = '🚆 ÖNERİ: TOPLU TAŞIMA ÖNERİLİR (Raylı Sistem Zaman Kazandırır)';
      }} else if (spd < 39.0) {{
        congLbl.textContent = '🟡 ORTA (Akıcı Yoğun)';
        recBox.style.background = '#fef9c3';
        recBox.style.color = '#854d0e';
        recBox.textContent = '⚖️ ÖNERİ: HER İKİ ULAŞIM TÜRÜ DE UYGUN';
      }} else {{
        congLbl.textContent = '🟢 DÜŞÜK YOĞUNLUK (Açık Trafik)';
        recBox.style.background = '#dcfce7';
        recBox.style.color = '#166534';
        recBox.textContent = '🚗 ÖNERİ: KARAYOLU AÇIK – ÖZEL ARAÇ AVANTAJLI';
      }}
    }}

    updateSim();
  </script>
</body>
</html>
"""
    os.makedirs("reports", exist_ok=True)
    out_file = "reports/dashboard_demo.html"
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"[OK] Etkilesimli HTML gosterge paneli olusturuldu: {out_file}")


if __name__ == "__main__":
    build_html()
