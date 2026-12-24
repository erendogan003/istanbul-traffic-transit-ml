"""
Geçmiş saat gecikmeleri (lag_1h / lag_24h) olmadan, doğrudan Takvim, Okul, Hava Durumu,
Saat ve Koridor özelliklerinin (Exogenous Features) trafik hızı ve toplu taşıma yoğunluğu
üzerindeki doğrudan açıklayıcılık ağırlıklarını hesaplar ve 07_feature_importance_ranking.svg
grafiğini günceller.
"""

import csv
from train_models import (
    FEATURES_HOURLY,
    FEATURE_LABELS_TR,
    HistGradientBoostingModel,
    compute_feature_thresholds,
    extract_feature_vector,
    render_feature_importance_svg,
)


def main():
    with open("data/processed/istanbul_traffic_transport_master_2023_2024.csv", "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    train_rows = [r for r in rows if r["date"] < "2024-09-01"]
    exo_features = FEATURES_HOURLY[7:]  # lag'lar hariç 25 dışsal özellik
    X_exo = [extract_feature_vector(r)[7:] for r in train_rows]
    th_exo = compute_feature_thresholds(X_exo, max_bins=14)

    exo_imp = [0.0] * len(exo_features)
    for target_col in ("avg_speed", "estimated_hourly_rail_passengers"):
        y_tr = [float(r[target_col]) for r in train_rows]
        gb = HistGradientBoostingModel(n_estimators=20, learning_rate=0.16, max_depth=6, min_samples_leaf=25, seed=42).fit(
            X_exo, y_tr, th_exo
        )
        for j, v in enumerate(gb.feature_importances_):
            exo_imp[j] += v / 2.0

    exo_rows = []
    for j, fname in enumerate(exo_features):
        exo_rows.append({
            "feature": fname,
            "label_tr": FEATURE_LABELS_TR.get(fname, fname),
            "exo_importance_pct": round(exo_imp[j] * 100.0, 3),
        })
    exo_rows.sort(key=lambda r: r["exo_importance_pct"], reverse=True)

    with open("reports/feature_importance_exogenous.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["feature", "label_tr", "exo_importance_pct"])
        writer.writeheader()
        writer.writerows(exo_rows)

    with open("reports/feature_importance.csv", "r", encoding="utf-8") as f:
        imp_rows = list(csv.DictReader(f))
        for r in imp_rows:
            r["combined_importance_pct"] = float(r["combined_importance_pct"])

    render_feature_importance_svg(imp_rows, exo_rows, "reports/figures/07_feature_importance_ranking.svg")
    print("[OK] Exogenous feature importance ve 07_feature_importance_ranking.svg guncellendi.")


if __name__ == "__main__":
    main()
