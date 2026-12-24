"""
Genişletilmiş 12 Karayolu + 13 Toplu Taşıma ağı üzerinde 4 farklı algoritmayı
(Tarihsel/Ridge Baseline, Karar Ağacı CART, Random Forest ve Servis GBDT) aynı
kronolojik test setinde karşılaştırarak data/processed/service_model_benchmarks.json üretir.
"""

import csv
import json
import random
from train_models import RidgeRegressor
from train_service_gbdt import (
    RegressionTree,
    build_smart_thresholds,
    compute_metrics,
    make_road_features,
    make_transit_features,
)


def main():
    with open("models/service_gbdt_models.json", "r", encoding="utf-8") as f:
        bundle = json.load(f)
    with open("data/processed/network_metadata.json", "r", encoding="utf-8") as f:
        net_meta = json.load(f)

    # 1) Karayolu Hız Test Karşılaştırması
    with open("data/processed/roads_19_hourly_dataset.csv", "r", encoding="utf-8") as f:
        r_rows = list(csv.DictReader(f))
    r_tr = [r for r in r_rows if r["date"] < "2024-10-01"]
    r_te = [r for r in r_rows if r["date"] >= "2024-10-01"]

    rng = random.Random(42)
    r_tr_sub = rng.sample(r_tr, min(14000, len(r_tr)))

    def prep_road(rows):
        X, bp, y = [], [], []
        for r in rows:
            ps, pv = bundle["road_priors"][f"{r['corridor']}|{int(r['day_of_week'])}|{int(r['hour'])}"]
            ff = float(net_meta["road_corridors"][r["corridor"]]["free_flow_speed_kmh"])
            X.append(make_road_features(r, ps, pv, ff))
            bp.append(ps)
            y.append(float(r["avg_speed"]))
        return X, bp, y

    Xr_tr, bpr_tr, yr_tr = prep_road(r_tr_sub)
    Xr_te, bpr_te, yr_te = prep_road(r_te)
    th_r = build_smart_thresholds(Xr_tr, max_bins=16)

    # Ridge
    ridge_r = RidgeRegressor(alpha=20.0).fit(Xr_tr, yr_tr)
    m_ridge_r = compute_metrics(yr_te, [max(5.0, v) for v in ridge_r.predict(Xr_te)])

    # CART (Tek Karar Ağacı residual üzerinde)
    d_r = len(Xr_tr[0])
    X_cols_r = [[Xr_tr[i][j] for i in range(len(Xr_tr))] for j in range(d_r)]
    res_r = [yr_tr[i] - bpr_tr[i] for i in range(len(Xr_tr))]
    cart_r = RegressionTree(max_depth=6, min_samples_leaf=35, feature_fraction=1.0).fit(
        X_cols_r, res_r, list(range(len(Xr_tr))), th_r, [0.0] * d_r, rng
    )
    m_cart_r = compute_metrics(yr_te, [max(5.0, bpr_te[i] + cart_r.predict_one(Xr_te[i])) for i in range(len(Xr_te))])

    # Random Forest (12 ağaç ortalaması)
    rf_preds_r = [0.0] * len(Xr_te)
    for t_i in range(12):
        b_idx = [rng.randrange(len(Xr_tr)) for _ in range(len(Xr_tr))]
        tr_rf = RegressionTree(max_depth=7, min_samples_leaf=25, feature_fraction=0.65).fit(
            X_cols_r, res_r, b_idx, th_r, [0.0] * d_r, random.Random(100 + t_i)
        )
        for i in range(len(Xr_te)):
            rf_preds_r[i] += (bpr_te[i] + tr_rf.predict_one(Xr_te[i])) / 12.0
    m_rf_r = compute_metrics(yr_te, [max(5.0, v) for v in rf_preds_r])

    m_gbdt_r = bundle["metrics"]["road_speed"]

    # 2) Toplu Taşıma Yolcu Test Karşılaştırması
    with open("data/processed/transit_14_daily_dataset.csv", "r", encoding="utf-8") as f:
        t_rows = list(csv.DictReader(f))
    t_tr = [r for r in t_rows if r["date"] < "2024-10-01"]
    t_te = [r for r in t_rows if r["date"] >= "2024-10-01"]

    def prep_tr(rows):
        X, bp, y = [], [], []
        for r in rows:
            lid = r["line_id"]
            p = bundle["transit_priors"][f"{lid}|{int(r['day_of_week'])}"]
            pref = float(net_meta["transit_lines"][lid]["peak_hourly_capacity_ref"])
            X.append(make_transit_features(r, p, pref))
            bp.append(p)
            y.append(float(r["daily_passengers"]))
        return X, bp, y

    Xt_tr, bpt_tr, yt_tr = prep_tr(t_tr)
    Xt_te, bpt_te, yt_te = prep_tr(t_te)
    th_t = build_smart_thresholds(Xt_tr, max_bins=16)

    ridge_t = RidgeRegressor(alpha=20.0).fit(Xt_tr, yt_tr)
    m_ridge_t = compute_metrics(yt_te, [max(1000.0, v) for v in ridge_t.predict(Xt_te)])

    d_t = len(Xt_tr[0])
    X_cols_t = [[Xt_tr[i][j] for i in range(len(Xt_tr))] for j in range(d_t)]
    res_t = [yt_tr[i] - bpt_tr[i] for i in range(len(Xt_tr))]
    cart_t = RegressionTree(max_depth=6, min_samples_leaf=20, feature_fraction=1.0).fit(
        X_cols_t, res_t, list(range(len(Xt_tr))), th_t, [0.0] * d_t, rng
    )
    m_cart_t = compute_metrics(yt_te, [max(1000.0, bpt_te[i] + cart_t.predict_one(Xt_te[i])) for i in range(len(Xt_te))])

    rf_preds_t = [0.0] * len(Xt_te)
    for t_i in range(12):
        b_idx = [rng.randrange(len(Xt_tr)) for _ in range(len(Xt_tr))]
        tr_rf = RegressionTree(max_depth=7, min_samples_leaf=18, feature_fraction=0.65).fit(
            X_cols_t, res_t, b_idx, th_t, [0.0] * d_t, random.Random(200 + t_i)
        )
        for i in range(len(Xt_te)):
            rf_preds_t[i] += (bpt_te[i] + tr_rf.predict_one(Xt_te[i])) / 12.0
    m_rf_t = compute_metrics(yt_te, [max(1000.0, v) for v in rf_preds_t])

    m_gbdt_t = bundle["metrics"]["transit_daily_passengers"]

    benchmarks = [
        {"task": "Karayolu Hızı (19 Doğrulanmış Arter, km/s)", "model": "Ridge Regresyon (Doğrusal)", **m_ridge_r, "selected": False},
        {"task": "Karayolu Hızı (19 Doğrulanmış Arter, km/s)", "model": "Karar Ağacı (CART)", **m_cart_r, "selected": False},
        {"task": "Karayolu Hızı (19 Doğrulanmış Arter, km/s)", "model": "Random Forest (Rastgele Orman)", **m_rf_r, "selected": False},
        {"task": "Karayolu Hızı (19 Doğrulanmış Arter, km/s)", "model": "Gradient Boosting (GBDT - Aktif Motor)", **m_gbdt_r, "selected": True},
        {"task": "Toplu Taşıma Talebi (14 Raylı/Metrobüs Hattı)", "model": "Ridge Regresyon (Doğrusal)", **m_ridge_t, "selected": False},
        {"task": "Toplu Taşıma Talebi (14 Raylı/Metrobüs Hattı)", "model": "Karar Ağacı (CART)", **m_cart_t, "selected": False},
        {"task": "Toplu Taşıma Talebi (14 Raylı/Metrobüs Hattı)", "model": "Random Forest (Rastgele Orman)", **m_rf_t, "selected": False},
        {"task": "Toplu Taşıma Talebi (14 Raylı/Metrobüs Hattı)", "model": "Gradient Boosting (GBDT - Aktif Motor)", **m_gbdt_t, "selected": True},
    ]

    with open("data/processed/service_model_benchmarks.json", "w", encoding="utf-8") as f:
        json.dump(benchmarks, f, ensure_ascii=False, indent=2)

    for b in benchmarks:
        print(f"{b['task']:45s} | {b['model']:38s} | R2={b['R2']:.4f} | MAE={b['MAE']:8.2f} | MAPE=%{b['MAPE_pct']}")


if __name__ == "__main__":
    main()
