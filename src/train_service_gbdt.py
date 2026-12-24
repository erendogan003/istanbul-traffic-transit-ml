"""
3. Adım - Servis Tipi GBDT (Prior-Initialized HistGradientBoosting) Modellerinin Eğitimi.

Herhangi bir tarih (geçmiş, bugün, gelecek) ve saat için canlı 1-saat-önceki sensör verisine (lag_1h)
veya yapay katsayılara ihtiyaç duymadan %100 karar ağaçları üzerinden tahmin üreten 3 ana GBDT modeli eğitir:
  1. Karayolu Saatlik Hız Modeli (12 Ana Arter & Köprü - km/s)
  2. Karayolu Saatlik Araç Hacmi Modeli (12 Ana Arter & Köprü - araç/saat)
  3. Toplu Taşıma Hat Bazlı Yolcu Yoğunluğu Modeli (13 Metro / Marmaray / Tramvay / Metrobüs Hattı)

Eğitilen modeller ve eğitim seti önsel (prior) tabloları models/service_gbdt_models.json dosyasına kaydedilir.
"""

from collections import defaultdict
import csv
import json
import math
import os
import random
import time

ROAD_FEATURE_NAMES = [
    "base_prior_speed",
    "base_prior_vehicles",
    "free_flow_speed",
    "prior_congestion_ratio",
    "hour",
    "hour_sin",
    "hour_cos",
    "day_of_week",
    "dow_sin",
    "dow_cos",
    "month",
    "is_weekend",
    "is_holiday",
    "is_holiday_eve",
    "is_school_open",
    "is_rush_hour",
    "school_x_rush",
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "precipitation_3h_sum",
    "rain_x_rush",
    "snowfall",
    "wind_speed_10m",
    "is_rainy",
    "is_heavy_rain",
    "is_snowy",
]

TRANSIT_FEATURE_NAMES = [
    "base_prior_pax",
    "peak_capacity_ref",
    "month",
    "day_of_week",
    "dow_sin",
    "dow_cos",
    "is_weekend",
    "is_holiday",
    "is_holiday_eve",
    "is_school_open",
    "school_x_weekday",
    "mean_temp",
    "day_precipitation",
    "day_snowfall",
    "max_wind",
    "is_rainy_day",
]


def compute_metrics(y_true: list, y_pred: list) -> dict:
    n = len(y_true)
    mae = sum(abs(y - yp) for y, yp in zip(y_true, y_pred)) / n
    mse = sum((y - yp) ** 2 for y, yp in zip(y_true, y_pred)) / n
    rmse = math.sqrt(mse)
    mape_terms = [abs((y - yp) / y) * 100.0 for y, yp in zip(y_true, y_pred) if abs(y) > 1.0]
    mape = sum(mape_terms) / len(mape_terms) if mape_terms else 0.0
    mean_y = sum(y_true) / n
    ss_tot = sum((y - mean_y) ** 2 for y in y_true)
    r2 = 1.0 - (mse * n / ss_tot) if ss_tot > 0 else 0.0
    return {
        "MAE": round(mae, 3),
        "RMSE": round(rmse, 3),
        "MAPE_pct": round(mape, 2),
        "R2": round(r2, 4),
    }


def build_smart_thresholds(X: list, max_bins: int = 20) -> list:
    """
    Sıfır ağırlıklı (yağış, kar, tatil vb.) özelliklerde kritik eşiklerin kaybolmaması için
    benzersiz (unique) değerler üzerinden yüzdelik dilim eşikleri üretir.
    """
    n = len(X)
    d = len(X[0])
    thresholds = []
    for j in range(d):
        uniq = sorted(set(X[i][j] for i in range(n)))
        if len(uniq) <= 1:
            thresholds.append([uniq[0] if uniq else 0.0])
        elif len(uniq) <= max_bins + 1:
            thresholds.append([(uniq[k] + uniq[k + 1]) / 2.0 for k in range(len(uniq) - 1)])
        else:
            # Sıfırdan büyük değerleri ayrıca örnekle (yağış gibi çarpık dağılımlar için)
            th = set()
            for k in range(1, max_bins + 1):
                idx = int(k * (len(uniq) - 1) / (max_bins + 1))
                th.add(round(uniq[idx], 4))
            thresholds.append(sorted(th))
    return thresholds


class RegressionTree:
    def __init__(self, max_depth: int = 5, min_samples_leaf: int = 30, feature_fraction: float = 0.8):
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.feature_fraction = feature_fraction
        self.tree = None

    def fit(self, X_cols: list, residuals: list, indices: list, thresholds: list, importances: list, rng: random.Random):
        d = len(X_cols)
        self.tree = self._build(X_cols, residuals, indices, thresholds, importances, 0, d, rng)
        return self

    def _build(self, X_cols, residuals, indices, thresholds, importances, depth, d, rng):
        n = len(indices)
        sum_r = sum(residuals[i] for i in indices)
        # L2 yaprak düzenlileştirmesi (aşırı uyumu önler, nadir hava olaylarında kararlı tahmin sağlar)
        leaf_val = sum_r / (n + 15.0)

        if depth >= self.max_depth or n < 2 * self.min_samples_leaf:
            return {"leaf": True, "val": round(leaf_val, 5)}

        k_feats = max(1, int(round(d * self.feature_fraction)))
        cand_feats = rng.sample(range(d), k_feats) if k_feats < d else list(range(d))

        best_gain = 0.0
        best_feat = -1
        best_th = 0.0
        parent_score = (sum_r * sum_r) / (n + 15.0)

        for j in cand_feats:
            col = X_cols[j]
            for th in thresholds[j]:
                l_cnt = 0
                l_sum = 0.0
                for idx in indices:
                    if col[idx] <= th:
                        l_cnt += 1
                        l_sum += residuals[idx]
                r_cnt = n - l_cnt
                if l_cnt < self.min_samples_leaf or r_cnt < self.min_samples_leaf:
                    continue
                r_sum = sum_r - l_sum
                gain = (l_sum * l_sum) / (l_cnt + 15.0) + (r_sum * r_sum) / (r_cnt + 15.0) - parent_score
                if gain > best_gain:
                    best_gain = gain
                    best_feat = j
                    best_th = th

        if best_feat == -1 or best_gain <= 1e-6:
            return {"leaf": True, "val": round(leaf_val, 5)}

        importances[best_feat] += best_gain
        col = X_cols[best_feat]
        left_idx = [idx for idx in indices if col[idx] <= best_th]
        right_idx = [idx for idx in indices if col[idx] > best_th]

        return {
            "leaf": False,
            "f": best_feat,
            "th": best_th,
            "L": self._build(X_cols, residuals, left_idx, thresholds, importances, depth + 1, d, rng),
            "R": self._build(X_cols, residuals, right_idx, thresholds, importances, depth + 1, d, rng),
        }

    def predict_one(self, x: list) -> float:
        node = self.tree
        while not node["leaf"]:
            if x[node["f"]] <= node["th"]:
                node = node["L"]
            else:
                node = node["R"]
        return node["val"]


class PriorInitializedGBDT:
    """
    F(x) = base_prior(x) + sum_{m=1..M} lr * tree_m(x)
    mimarisinde çalışan servis tipi Gradient Boosting modeli.
    """

    def __init__(
        self,
        n_estimators: int = 36,
        learning_rate: float = 0.14,
        max_depth: int = 5,
        min_samples_leaf: int = 35,
        subsample_max: int = 12000,
        seed: int = 42,
    ):
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.subsample_max = subsample_max
        self.seed = seed
        self.trees = []
        self.feature_importances_ = []

    def fit(self, X: list, y: list, base_priors: list, thresholds: list):
        rng = random.Random(self.seed)
        n = len(X)
        d = len(X[0])
        X_cols = [[X[i][j] for i in range(n)] for j in range(d)]
        residuals = [y[i] - base_priors[i] for i in range(n)]
        self.feature_importances_ = [0.0] * d
        self.trees = []

        sub_n = min(n, self.subsample_max)
        for _ in range(self.n_estimators):
            sub_idx = rng.sample(range(n), sub_n) if sub_n < n else list(range(n))
            tree = RegressionTree(
                max_depth=self.max_depth,
                min_samples_leaf=self.min_samples_leaf,
                feature_fraction=0.82,
            )
            tree.fit(X_cols, residuals, sub_idx, thresholds, self.feature_importances_, rng)
            self.trees.append(tree)
            lr = self.learning_rate
            for i in range(n):
                residuals[i] -= lr * tree.predict_one(X[i])

        tot = sum(self.feature_importances_)
        if tot > 0:
            self.feature_importances_ = [v / tot for v in self.feature_importances_]
        return self

    def predict(self, X: list, base_priors: list) -> list:
        out = []
        lr = self.learning_rate
        for x, bp in zip(X, base_priors):
            val = bp
            for t in self.trees:
                val += lr * t.predict_one(x)
            out.append(val)
        return out

    def to_dict(self) -> dict:
        return {
            "learning_rate": self.learning_rate,
            "trees": [t.tree for t in self.trees],
        }


def make_road_features(row: dict, prior_spd: float, prior_veh: float, ff_spd: float) -> list:
    hr = float(row["hour"])
    is_rush = float(row["is_rush_hour"])
    is_sch = float(row["is_school_open"])
    p3h = float(row["precipitation_3h_sum"])
    cong_ratio = max(0.0, min(1.0, 1.0 - (prior_spd / max(10.0, ff_spd))))
    return [
        prior_spd,
        prior_veh,
        ff_spd,
        round(cong_ratio, 4),
        hr,
        float(row["hour_sin"]),
        float(row["hour_cos"]),
        float(row["day_of_week"]),
        float(row["dow_sin"]),
        float(row["dow_cos"]),
        float(row["month"]),
        float(row["is_weekend"]),
        float(row["is_holiday"]),
        float(row["is_holiday_eve"]),
        is_sch,
        is_rush,
        is_sch * is_rush,
        float(row["temperature_2m"]),
        float(row["relative_humidity_2m"]),
        float(row["precipitation"]),
        p3h,
        p3h * is_rush,
        float(row["snowfall"]),
        float(row["wind_speed_10m"]),
        float(row["is_rainy"]),
        float(row["is_heavy_rain"]),
        float(row["is_snowy"]),
    ]


def make_transit_features(row: dict, prior_pax: float, peak_ref: float) -> list:
    is_wknd = float(row["is_weekend"])
    is_sch = float(row["is_school_open"])
    return [
        prior_pax,
        peak_ref,
        float(row["month"]),
        float(row["day_of_week"]),
        float(row["dow_sin"]),
        float(row["dow_cos"]),
        is_wknd,
        float(row["is_holiday"]),
        float(row["is_holiday_eve"]),
        is_sch,
        is_sch * (1.0 - is_wknd),
        float(row["mean_temp"]),
        float(row["day_precipitation"]),
        float(row["day_snowfall"]),
        float(row["max_wind"]),
        float(row["is_rainy_day"]),
    ]


def train_all_service_models():
    t0 = time.time()
    with open("data/processed/network_metadata.json", "r", encoding="utf-8") as f:
        net_meta = json.load(f)

    # =========================================================
    # BÖLÜM 1: 12 KARAYOLU KORİDORU SAATLİK HIZ VE ARAÇ HACMİ GBDT
    # =========================================================
    print("[1/2] Karayolu Servis GBDT Modelleri Eğitiliyor (19 Doğrulanmış Arter & 3 Köprü)...", flush=True)
    with open("data/processed/roads_19_hourly_dataset.csv", "r", encoding="utf-8") as f:
        road_rows = list(csv.DictReader(f))

    # Kronolojik Eğitim / Test Ayrımı (Eğitim: Ocak 2023 - Eylül 2024 | Test: Ekim - Aralık 2024)
    r_train_all = [r for r in road_rows if r["date"] < "2024-10-01"]
    r_test = [r for r in road_rows if r["date"] >= "2024-10-01"]
    print(f"  -> Kronolojik Ayrım: Train (Tam) = {len(r_train_all):,} saat | Test = {len(r_test):,} saat", flush=True)

    # Yalnızca Eğitim Setinin TAMAMI üzerinden (corridor, dow, hour) ve (corridor, is_weekend, hour) önsel ortalamaları
    spd_dow_hr = defaultdict(lambda: [0.0, 0])
    spd_wk_hr = defaultdict(lambda: [0.0, 0])
    veh_dow_hr = defaultdict(lambda: [0.0, 0])
    veh_wk_hr = defaultdict(lambda: [0.0, 0])

    for r in r_train_all:
        # Resmi tatilleri normal gün önselini bozmaması için önsel hesabından hariç tut, GBDT tatil etkisini öğrensin!
        if int(r["is_holiday"]) == 1:
            continue
        cid = r["corridor"]
        dow = int(r["day_of_week"])
        wk = int(r["is_weekend"])
        hr = int(r["hour"])
        spd = float(r["avg_speed"])
        veh = float(r["total_vehicles"])

        spd_dow_hr[(cid, dow, hr)][0] += spd
        spd_dow_hr[(cid, dow, hr)][1] += 1
        spd_wk_hr[(cid, wk, hr)][0] += spd
        spd_wk_hr[(cid, wk, hr)][1] += 1

        veh_dow_hr[(cid, dow, hr)][0] += veh
        veh_dow_hr[(cid, dow, hr)][1] += 1
        veh_wk_hr[(cid, wk, hr)][0] += veh
        veh_wk_hr[(cid, wk, hr)][1] += 1

    road_priors_dict = {}
    for cid, cmeta in net_meta["road_corridors"].items():
        ff = float(cmeta["free_flow_speed_kmh"])
        for dow in range(7):
            wk = 1 if dow >= 5 else 0
            for hr in range(24):
                wk_s_sum, wk_s_cnt = spd_wk_hr[(cid, wk, hr)]
                wk_spd = (wk_s_sum / wk_s_cnt) if wk_s_cnt > 0 else (ff * 0.75)

                dw_s_sum, dw_s_cnt = spd_dow_hr[(cid, dow, hr)]
                # Laplace yumuşatma (smoothing = 5)
                sm_spd = (dw_s_sum + 5.0 * wk_spd) / (dw_s_cnt + 5.0)

                wk_v_sum, wk_v_cnt = veh_wk_hr[(cid, wk, hr)]
                wk_veh = (wk_v_sum / wk_v_cnt) if wk_v_cnt > 0 else 1500.0
                dw_v_sum, dw_v_cnt = veh_dow_hr[(cid, dow, hr)]
                sm_veh = (dw_v_sum + 5.0 * wk_veh) / (dw_v_cnt + 5.0)

                road_priors_dict[f"{cid}|{dow}|{hr}"] = [round(sm_spd, 3), round(sm_veh, 1)]

    def lookup_road_prior(row):
        key = f"{row['corridor']}|{int(row['day_of_week'])}|{int(row['hour'])}"
        return road_priors_dict[key]

    # Ağaç artıkları için tüm yağışlı/karlı/tatil/arife saatleri + dengeli normal saat örneklemi (~50,000 satır)
    rng_strat = random.Random(42)
    special_train = [
        r for r in r_train_all
        if int(r["is_rainy"]) == 1 or int(r["is_snowy"]) == 1 or int(r["is_holiday"]) == 1 or int(r["is_holiday_eve"]) == 1
    ]
    normal_train = [
        r for r in r_train_all
        if not (int(r["is_rainy"]) == 1 or int(r["is_snowy"]) == 1 or int(r["is_holiday"]) == 1 or int(r["is_holiday_eve"]) == 1)
    ]
    keep_normal = min(len(normal_train), max(25000, 52000 - len(special_train)))
    r_train = special_train + rng_strat.sample(normal_train, keep_normal)
    rng_strat.shuffle(r_train)

    X_r_train, bp_spd_tr, bp_veh_tr, y_spd_tr, y_veh_tr = [], [], [], [], []
    for r in r_train:
        ps, pv = lookup_road_prior(r)
        ff = float(net_meta["road_corridors"][r["corridor"]]["free_flow_speed_kmh"])
        X_r_train.append(make_road_features(r, ps, pv, ff))
        bp_spd_tr.append(ps)
        bp_veh_tr.append(pv)
        y_spd_tr.append(float(r["avg_speed"]))
        y_veh_tr.append(float(r["total_vehicles"]))

    X_r_test, bp_spd_te, bp_veh_te, y_spd_te, y_veh_te = [], [], [], [], []
    for r in r_test:
        ps, pv = lookup_road_prior(r)
        ff = float(net_meta["road_corridors"][r["corridor"]]["free_flow_speed_kmh"])
        X_r_test.append(make_road_features(r, ps, pv, ff))
        bp_spd_te.append(ps)
        bp_veh_te.append(pv)
        y_spd_te.append(float(r["avg_speed"]))
        y_veh_te.append(float(r["total_vehicles"]))

    r_thresholds = build_smart_thresholds(X_r_train, max_bins=20)

    gbdt_speed = PriorInitializedGBDT(
        n_estimators=38, learning_rate=0.14, max_depth=5, min_samples_leaf=35, subsample_max=14000, seed=42
    ).fit(X_r_train, y_spd_tr, bp_spd_tr, r_thresholds)

    gbdt_vehicles = PriorInitializedGBDT(
        n_estimators=34, learning_rate=0.14, max_depth=5, min_samples_leaf=35, subsample_max=14000, seed=42
    ).fit(X_r_train, y_veh_tr, bp_veh_tr, r_thresholds)

    pred_spd_te = [max(5.0, v) for v in gbdt_speed.predict(X_r_test, bp_spd_te)]
    pred_veh_te = [max(50.0, v) for v in gbdt_vehicles.predict(X_r_test, bp_veh_te)]

    m_prior_spd = compute_metrics(y_spd_te, bp_spd_te)
    m_gbdt_spd = compute_metrics(y_spd_te, pred_spd_te)
    m_gbdt_veh = compute_metrics(y_veh_te, pred_veh_te)

    print(f"  -> Karayolu Hız (Sadece Tarihsel Profil Baseline) : R2={m_prior_spd['R2']:.4f} | MAE={m_prior_spd['MAE']} km/s | MAPE=%{m_prior_spd['MAPE_pct']}")
    print(f"  -> Karayolu Hız (Servis GBDT + Hava & Takvim)     : R2={m_gbdt_spd['R2']:.4f} | MAE={m_gbdt_spd['MAE']} km/s | MAPE=%{m_gbdt_spd['MAPE_pct']}")
    print(f"  -> Karayolu Araç Hacmi (Servis GBDT)              : R2={m_gbdt_veh['R2']:.4f} | MAE={m_gbdt_veh['MAE']} araç | MAPE=%{m_gbdt_veh['MAPE_pct']}")

    # =========================================================
    # BÖLÜM 2: 13 TOPLU TAŞIMA HATTI YOLCU YOĞUNLUĞU GBDT
    # =========================================================
    print("\n[2/2] Toplu Taşıma Servis GBDT Modeli Eğitiliyor (14 Metro / Marmaray / Tramvay / Metrobüs Hattı)...", flush=True)
    with open("data/processed/transit_14_daily_dataset.csv", "r", encoding="utf-8") as f:
        tr_rows = list(csv.DictReader(f))

    t_train = [r for r in tr_rows if r["date"] < "2024-10-01"]
    t_test = [r for r in tr_rows if r["date"] >= "2024-10-01"]
    print(f"  -> Kronolojik Ayrım: Train = {len(t_train):,} hat-gün | Test = {len(t_test):,} hat-gün")

    pax_line_dow = defaultdict(lambda: [0.0, 0])
    pax_line_wk = defaultdict(lambda: [0.0, 0])
    for r in t_train:
        if int(r["is_holiday"]) == 1:
            continue
        lid = r["line_id"]
        dow = int(r["day_of_week"])
        wk = int(r["is_weekend"])
        pax = float(r["daily_passengers"])
        pax_line_dow[(lid, dow)][0] += pax
        pax_line_dow[(lid, dow)][1] += 1
        pax_line_wk[(lid, wk)][0] += pax
        pax_line_wk[(lid, wk)][1] += 1

    transit_priors_dict = {}
    for lid, lmeta in net_meta["transit_lines"].items():
        for dow in range(7):
            wk = 1 if dow >= 5 else 0
            w_sum, w_cnt = pax_line_wk[(lid, wk)]
            w_mean = (w_sum / w_cnt) if w_cnt > 0 else 100000.0
            d_sum, d_cnt = pax_line_dow[(lid, dow)]
            sm_pax = (d_sum + 3.0 * w_mean) / (d_cnt + 3.0)
            transit_priors_dict[f"{lid}|{dow}"] = round(sm_pax, 1)

    X_t_train, bp_pax_tr, y_pax_tr = [], [], []
    for r in t_train:
        lid = r["line_id"]
        bp = transit_priors_dict[f"{lid}|{int(r['day_of_week'])}"]
        pref = float(net_meta["transit_lines"][lid]["peak_hourly_capacity_ref"])
        X_t_train.append(make_transit_features(r, bp, pref))
        bp_pax_tr.append(bp)
        y_pax_tr.append(float(r["daily_passengers"]))

    X_t_test, bp_pax_te, y_pax_te = [], [], []
    for r in t_test:
        lid = r["line_id"]
        bp = transit_priors_dict[f"{lid}|{int(r['day_of_week'])}"]
        pref = float(net_meta["transit_lines"][lid]["peak_hourly_capacity_ref"])
        X_t_test.append(make_transit_features(r, bp, pref))
        bp_pax_te.append(bp)
        y_pax_te.append(float(r["daily_passengers"]))

    t_thresholds = build_smart_thresholds(X_t_train, max_bins=20)
    gbdt_transit = PriorInitializedGBDT(
        n_estimators=36, learning_rate=0.14, max_depth=5, min_samples_leaf=20, subsample_max=10000, seed=42
    ).fit(X_t_train, y_pax_tr, bp_pax_tr, t_thresholds)

    pred_pax_te = [max(1000.0, v) for v in gbdt_transit.predict(X_t_test, bp_pax_te)]
    m_prior_pax = compute_metrics(y_pax_te, bp_pax_te)
    m_gbdt_pax = compute_metrics(y_pax_te, pred_pax_te)

    print(f"  -> Toplu Taşıma (Sadece Gün Profili Baseline)     : R2={m_prior_pax['R2']:.4f} | MAE={m_prior_pax['MAE']:,.0f} | MAPE=%{m_prior_pax['MAPE_pct']}")
    print(f"  -> Toplu Taşıma (Servis GBDT + Okul/Tatil/Hava)   : R2={m_gbdt_pax['R2']:.4f} | MAE={m_gbdt_pax['MAE']:,.0f} | MAPE=%{m_gbdt_pax['MAPE_pct']}")

    # Dışsal özellik önem sıralamasını göster (GBDT residual ağaçlarının neye odaklandığı)
    print("\n  -> Karayolu Hız GBDT Ağaçlarının En Çok Kullandığı Faktörler:")
    r_imp = sorted(zip(ROAD_FEATURE_NAMES, gbdt_speed.feature_importances_), key=lambda x: x[1], reverse=True)
    for fname, val in r_imp[:10]:
        print(f"     * {fname:26s}: %{val*100:.2f}")

    print("\n  -> Toplu Taşıma GBDT Ağaçlarının En Çok Kullandığı Faktörler:")
    t_imp = sorted(zip(TRANSIT_FEATURE_NAMES, gbdt_transit.feature_importances_), key=lambda x: x[1], reverse=True)
    for fname, val in t_imp[:10]:
        print(f"     * {fname:26s}: %{val*100:.2f}")

    os.makedirs("models", exist_ok=True)
    bundle = {
        "version": "2.0-istanbul-service-gbdt",
        "road_features": ROAD_FEATURE_NAMES,
        "transit_features": TRANSIT_FEATURE_NAMES,
        "road_priors": road_priors_dict,
        "transit_priors": transit_priors_dict,
        "models": {
            "road_speed_gbdt": gbdt_speed.to_dict(),
            "road_vehicles_gbdt": gbdt_vehicles.to_dict(),
            "transit_daily_pax_gbdt": gbdt_transit.to_dict(),
        },
        "metrics": {
            "road_speed": m_gbdt_spd,
            "road_speed_prior_baseline": m_prior_spd,
            "road_vehicles": m_gbdt_veh,
            "transit_daily_passengers": m_gbdt_pax,
            "transit_prior_baseline": m_prior_pax,
        },
        "feature_importances": {
            "road_speed": {k: round(v * 100, 2) for k, v in r_imp},
            "transit_passengers": {k: round(v * 100, 2) for k, v in t_imp},
        },
    }

    out_model = "models/service_gbdt_models.json"
    with open(out_model, "w", encoding="utf-8") as f:
        json.dump(bundle, f, ensure_ascii=False)

    print(f"\n[OK] Servis GBDT modelleri kaydedildi: {out_model} ({time.time() - t0:.1f} sn)")


if __name__ == "__main__":
    train_all_service_models()
