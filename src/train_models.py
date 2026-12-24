"""
3. ve 4. Aşama - Tahmin Modellerinin Kurulması, Eğitilmesi ve Değerlendirilmesi:
Kronolojik Zaman Serisi Ayrımı (Train: Ocak 2023 - Ağustos 2024 | Test: Eylül 2024 - Aralık 2024) ile
4 farklı makine öğrenmesi algoritmasını eğitir ve karşılaştırır:
  1. Ridge Regression (L2 Düzenlileştirilmiş Doğrusal Regresyon - Baseline)
  2. Decision Tree Regressor (Karar Ağacı - CART)
  3. Random Forest Regressor (Rastgele Orman - Bagging Ağaç Topluluğu)
  4. HistGradientBoosting Regressor (GBDT - XGBoost / LightGBM Mimarisi)

Tahmin Hedefleri:
  - Hedef 1: Saatlik Ortalama Trafik Hızı (avg_speed, km/s)
  - Hedef 2: Saatlik Toplam Araç Sayısı (total_vehicles, araç/saat)
  - Hedef 3: Koridor Raylı Sistem Toplu Taşıma Yolcu Yoğunluğu (corridor_rail_passengers / saatlik yolcu)
"""

import csv
import json
import math
import os
import random
import time

FEATURES_HOURLY = [
    "lag_1h_speed",
    "lag_24h_speed",
    "lag_168h_speed",
    "lag_1h_vehicles",
    "lag_24h_vehicles",
    "lag_1h_passengers",
    "lag_24h_passengers",
    "hour",
    "hour_sin",
    "hour_cos",
    "day_of_week",
    "dow_sin",
    "dow_cos",
    "month",
    "is_rush_hour",
    "is_weekend",
    "is_holiday",
    "is_holiday_eve",
    "is_school_open",
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "snowfall",
    "wind_speed_10m",
    "is_rainy",
    "is_heavy_rain",
    "is_snowy",
    "corridor_MECIDIYEKOY",
    "corridor_BESIKTAS",
    "corridor_KADIKOY",
    "corridor_BAKIRKOY",
]

FEATURE_LABELS_TR = {
    "lag_1h_speed": "1 Saat Önceki Trafik Hızı (lag_1h)",
    "lag_24h_speed": "24 Saat Önceki Trafik Hızı (lag_24h)",
    "lag_168h_speed": "1 Hafta Önceki Trafik Hızı (lag_168h)",
    "lag_1h_vehicles": "1 Saat Önceki Araç Sayısı",
    "lag_24h_vehicles": "24 Saat Önceki Araç Sayısı",
    "lag_1h_passengers": "1 Saat Önceki Toplu Taşıma Yolcusu",
    "lag_24h_passengers": "24 Saat Önceki Toplu Taşıma Yolcusu",
    "hour": "Günün Saati (0-23)",
    "hour_sin": "Saat Döngüsel Bileşeni (sin)",
    "hour_cos": "Saat Döngüsel Bileşeni (cos)",
    "day_of_week": "Haftanın Günü (0-6)",
    "dow_sin": "Gün Döngüsel Bileşeni (sin)",
    "dow_cos": "Gün Döngüsel Bileşeni (cos)",
    "month": "Ay (1-12)",
    "is_rush_hour": "Zirve Saat (Rush Hour 07-10 / 17-20)",
    "is_weekend": "Hafta Sonu Durumu",
    "is_holiday": "Resmi Tatil / Bayram Durumu",
    "is_holiday_eve": "Bayram Arifesi Durumu",
    "is_school_open": "Okul Açık/Kapalı Durumu (MEB Takvimi)",
    "temperature_2m": "Hava Sıcaklığı (°C)",
    "relative_humidity_2m": "Bağıl Nem (%)",
    "precipitation": "Yağış Miktarı (mm/saat)",
    "rain": "Yağmur Miktarı (mm)",
    "snowfall": "Kar Yağışı (cm)",
    "wind_speed_10m": "Rüzgâr Hızı (km/s)",
    "is_rainy": "Yağmurlu Saat Durumu",
    "is_heavy_rain": "Sağanak Yağış Durumu",
    "is_snowy": "Karlı Saat Durumu",
    "corridor_MECIDIYEKOY": "Koridor: Mecidiyeköy-Şişli",
    "corridor_BESIKTAS": "Koridor: Beşiktaş-Köprü",
    "corridor_KADIKOY": "Koridor: Kadıköy-Göztepe",
    "corridor_BAKIRKOY": "Koridor: Bakırköy-Cevizlibağ",
}


def extract_feature_vector(row: dict) -> list:
    c = row["corridor"]
    return [
        float(row["lag_1h_speed"]),
        float(row["lag_24h_speed"]),
        float(row["lag_168h_speed"]),
        float(row["lag_1h_vehicles"]),
        float(row["lag_24h_vehicles"]),
        float(row["lag_1h_passengers"]),
        float(row["lag_24h_passengers"]),
        float(row["hour"]),
        float(row["hour_sin"]),
        float(row["hour_cos"]),
        float(row["day_of_week"]),
        float(row["dow_sin"]),
        float(row["dow_cos"]),
        float(row["month"]),
        float(row["is_rush_hour"]),
        float(row["is_weekend"]),
        float(row["is_holiday"]),
        float(row["is_holiday_eve"]),
        float(row["is_school_open"]),
        float(row["temperature_2m"]),
        float(row["relative_humidity_2m"]),
        float(row["precipitation"]),
        float(row["rain"]),
        float(row["snowfall"]),
        float(row["wind_speed_10m"]),
        float(row["is_rainy"]),
        float(row["is_heavy_rain"]),
        float(row["is_snowy"]),
        1.0 if c == "MECIDIYEKOY_SISLI" else 0.0,
        1.0 if c == "BESIKTAS_KOPRU" else 0.0,
        1.0 if c == "KADIKOY_GOZTEPE" else 0.0,
        1.0 if c == "BAKIRKOY_CEVIZLIBAG" else 0.0,
    ]


def compute_metrics(y_true: list, y_pred: list) -> dict:
    n = len(y_true)
    mae = sum(abs(y - yp) for y, yp in zip(y_true, y_pred)) / n
    mse = sum((y - yp) ** 2 for y, yp in zip(y_true, y_pred)) / n
    rmse = math.sqrt(mse)
    mape_terms = [abs((y - yp) / y) * 100.0 for y, yp in zip(y_true, y_pred) if abs(y) > 1e-3]
    mape = sum(mape_terms) / len(mape_terms) if mape_terms else 0.0
    y_mean = sum(y_true) / n
    ss_tot = sum((y - y_mean) ** 2 for y in y_true)
    ss_res = mse * n
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    return {
        "MAE": round(mae, 3),
        "RMSE": round(rmse, 3),
        "MAPE_pct": round(mape, 2),
        "R2": round(r2, 4),
    }


# =====================================================================
# 1. RIDGE REGRESSION (Closed-Form L2 Linear Solver via Gauss-Jordan)
# =====================================================================
class RidgeRegressor:
    def __init__(self, alpha: float = 10.0):
        self.alpha = alpha
        self.means = []
        self.stds = []
        self.weights = []
        self.bias = 0.0

    def fit(self, X: list, y: list):
        n = len(X)
        d = len(X[0])
        self.means = [sum(X[i][j] for i in range(n)) / n for j in range(d)]
        self.stds = []
        for j in range(d):
            m = self.means[j]
            var = sum((X[i][j] - m) ** 2 for i in range(n)) / n
            self.stds.append(math.sqrt(var) if var > 1e-12 else 1.0)

        self.bias = sum(y) / n
        yc = [yi - self.bias for yi in y]

        # X_norm^T * X_norm + alpha * I
        A = [[0.0] * d for _ in range(d)]
        b = [0.0] * d
        for i in range(n):
            row = [(X[i][j] - self.means[j]) / self.stds[j] for j in range(d)]
            yi = yc[i]
            for j in range(d):
                rj = row[j]
                b[j] += rj * yi
                for k in range(j, d):
                    A[j][k] += rj * row[k]
        for j in range(d):
            for k in range(j):
                A[j][k] = A[k][j]
            A[j][j] += self.alpha

        # Solve A * w = b via Gaussian elimination
        aug = [A[j][:] + [b[j]] for j in range(d)]
        for col in range(d):
            pivot = max(range(col, d), key=lambda r: abs(aug[r][col]))
            aug[col], aug[pivot] = aug[pivot], aug[col]
            piv_val = aug[col][col]
            if abs(piv_val) < 1e-12:
                continue
            for k in range(col, d + 1):
                aug[col][k] /= piv_val
            for r in range(d):
                if r != col and abs(aug[r][col]) > 1e-12:
                    factor = aug[r][col]
                    for k in range(col, d + 1):
                        aug[r][k] -= factor * aug[col][k]

        self.weights = [aug[j][d] for j in range(d)]
        return self

    def predict_one(self, x: list) -> float:
        s = self.bias
        for j, w in enumerate(self.weights):
            s += w * ((x[j] - self.means[j]) / self.stds[j])
        return s

    def predict(self, X: list) -> list:
        return [self.predict_one(x) for x in X]

    def to_dict(self) -> dict:
        return {
            "means": self.means,
            "stds": self.stds,
            "weights": self.weights,
            "bias": self.bias,
        }


# =====================================================================
# 2. HISTOGRAM-BINNED REGRESSION TREE (Fast LightGBM/HistGBDT Core)
# =====================================================================
def compute_feature_thresholds(X: list, max_bins: int = 16) -> list:
    n = len(X)
    d = len(X[0])
    thresholds = []
    sample_idx = [int(i * (n - 1) / min(n, 2500)) for i in range(min(n, 2500))]
    for j in range(d):
        vals = sorted(set(X[i][j] for i in sample_idx))
        if len(vals) <= max_bins:
            th = [(vals[k] + vals[k + 1]) / 2.0 for k in range(len(vals) - 1)]
        else:
            th = [vals[int((k + 1) * len(vals) / (max_bins + 1))] for k in range(max_bins)]
            th = sorted(set(th))
        thresholds.append(th if th else [0.0])
    return thresholds


class FastRegressionTree:
    def __init__(self, max_depth: int = 6, min_samples_leaf: int = 25, feature_fraction: float = 1.0):
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.feature_fraction = feature_fraction
        self.tree = None

    def fit(self, X_cols: list, y: list, indices: list, thresholds: list, feat_importances: list, rng: random.Random):
        d = len(X_cols)
        self.tree = self._build(X_cols, y, indices, thresholds, feat_importances, 0, d, rng)
        return self

    def _build(self, X_cols, y, indices, thresholds, feat_importances, depth, d, rng):
        n = len(indices)
        sum_y = sum(y[i] for i in indices)
        mean_y = sum_y / n if n else 0.0

        if depth >= self.max_depth or n < 2 * self.min_samples_leaf:
            return {"leaf": True, "val": mean_y}

        sum_sq = sum(y[i] * y[i] for i in indices)
        base_var = sum_sq - (sum_y * sum_y) / n
        if base_var <= 1e-7:
            return {"leaf": True, "val": mean_y}

        k_feats = max(1, int(round(d * self.feature_fraction)))
        cand_feats = rng.sample(range(d), k_feats) if k_feats < d else list(range(d))

        best_gain = 0.0
        best_feat = -1
        best_thresh = 0.0

        for j in cand_feats:
            col = X_cols[j]
            ths = thresholds[j]
            # Evaluate middle & quartile thresholds quickly
            for th in ths:
                l_cnt = 0
                l_sum = 0.0
                for i in indices:
                    if col[i] <= th:
                        l_cnt += 1
                        l_sum += y[i]
                r_cnt = n - l_cnt
                if l_cnt < self.min_samples_leaf or r_cnt < self.min_samples_leaf:
                    continue
                r_sum = sum_y - l_sum
                gain = (l_sum * l_sum) / l_cnt + (r_sum * r_sum) / r_cnt - (sum_y * sum_y) / n
                if gain > best_gain:
                    best_gain = gain
                    best_feat = j
                    best_thresh = th

        if best_feat == -1 or best_gain <= 1e-6:
            return {"leaf": True, "val": mean_y}

        feat_importances[best_feat] += best_gain
        col = X_cols[best_feat]
        left_idx = [i for i in indices if col[i] <= best_thresh]
        right_idx = [i for i in indices if col[i] > best_thresh]

        return {
            "leaf": False,
            "f": best_feat,
            "th": best_thresh,
            "L": self._build(X_cols, y, left_idx, thresholds, feat_importances, depth + 1, d, rng),
            "R": self._build(X_cols, y, right_idx, thresholds, feat_importances, depth + 1, d, rng),
        }

    def predict_one(self, x: list) -> float:
        node = self.tree
        while not node["leaf"]:
            if x[node["f"]] <= node["th"]:
                node = node["L"]
            else:
                node = node["R"]
        return node["val"]

    def predict(self, X: list) -> list:
        return [self.predict_one(x) for x in X]


# =====================================================================
# 3. RANDOM FOREST REGRESSOR
# =====================================================================
class RandomForestModel:
    def __init__(self, n_estimators: int = 12, max_depth: int = 7, min_samples_leaf: int = 25, seed: int = 42):
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.seed = seed
        self.trees = []
        self.feature_importances_ = []

    def fit(self, X: list, y: list, thresholds: list):
        rng = random.Random(self.seed)
        n = len(X)
        d = len(X[0])
        X_cols = [[X[i][j] for i in range(n)] for j in range(d)]
        self.feature_importances_ = [0.0] * d
        self.trees = []

        sample_size = min(n, 7000)
        for _ in range(self.n_estimators):
            boot_idx = [rng.randrange(n) for _ in range(sample_size)]
            tree = FastRegressionTree(
                max_depth=self.max_depth,
                min_samples_leaf=self.min_samples_leaf,
                feature_fraction=0.65,
            )
            tree.fit(X_cols, y, boot_idx, thresholds, self.feature_importances_, rng)
            self.trees.append(tree)

        tot_imp = sum(self.feature_importances_)
        if tot_imp > 0:
            self.feature_importances_ = [v / tot_imp for v in self.feature_importances_]
        return self

    def predict(self, X: list) -> list:
        m = len(self.trees)
        preds = [0.0] * len(X)
        for tree in self.trees:
            tp = tree.predict(X)
            for i, v in enumerate(tp):
                preds[i] += v
        return [v / m for v in preds]


# =====================================================================
# 4. HIST-GRADIENT BOOSTING REGRESSOR (GBDT - LightGBM / XGBoost)
# =====================================================================
class HistGradientBoostingModel:
    def __init__(
        self,
        n_estimators: int = 28,
        learning_rate: float = 0.16,
        max_depth: int = 6,
        min_samples_leaf: int = 25,
        seed: int = 42,
    ):
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.seed = seed
        self.init_mean = 0.0
        self.trees = []
        self.feature_importances_ = []

    def fit(self, X: list, y: list, thresholds: list):
        rng = random.Random(self.seed)
        n = len(X)
        d = len(X[0])
        X_cols = [[X[i][j] for i in range(n)] for j in range(d)]
        self.init_mean = sum(y) / n
        residuals = [yi - self.init_mean for yi in y]
        self.feature_importances_ = [0.0] * d
        self.trees = []

        sub_size = min(n, 7500)
        for _ in range(self.n_estimators):
            sub_idx = rng.sample(range(n), sub_size) if sub_size < n else list(range(n))
            tree = FastRegressionTree(
                max_depth=self.max_depth,
                min_samples_leaf=self.min_samples_leaf,
                feature_fraction=0.75,
            )
            tree.fit(X_cols, residuals, sub_idx, thresholds, self.feature_importances_, rng)
            self.trees.append(tree)
            lr = self.learning_rate
            for i in range(n):
                residuals[i] -= lr * tree.predict_one(X[i])

        tot_imp = sum(self.feature_importances_)
        if tot_imp > 0:
            self.feature_importances_ = [v / tot_imp for v in self.feature_importances_]
        return self

    def predict_one(self, x: list) -> float:
        s = self.init_mean
        lr = self.learning_rate
        for tree in self.trees:
            s += lr * tree.predict_one(x)
        return s

    def predict(self, X: list) -> list:
        return [self.predict_one(x) for x in X]

    def to_dict(self) -> dict:
        return {
            "init_mean": self.init_mean,
            "learning_rate": self.learning_rate,
            "trees": [t.tree for t in self.trees],
        }


# =====================================================================
# SVG GRAFİK ÜRETİCİLERİ (4. AŞAMA RAPOR GRAFİKLERİ)
# =====================================================================
def svg_header(w, h):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'style="background:#ffffff;font-family:\'Segoe UI\',Arial,sans-serif;">\n'
    )


def render_model_benchmark_svg(all_metrics: list, out_path: str):
    w, h = 1100, 460
    svg = [svg_header(w, h)]
    svg.append(
        '<text x="550" y="32" text-anchor="middle" font-size="18" font-weight="bold" fill="#1a1a1a">'
        '4. Aşama: Makine Öğrenmesi Tahmin Modellerinin Performans Karşılaştırması (Test Seti: Eylül-Aralık 2024)</text>\n'
    )

    tasks = ["Saatlik Trafik Hızı (km/s)", "Saatlik Araç Yoğunluğu", "Toplu Taşıma Yolcu Yoğunluğu"]
    models = [
        ("Ridge Regresyon (Baseline)", "#7f7f7f"),
        ("Karar Ağacı (CART)", "#ff7f0e"),
        ("Random Forest (Rastgele Orman)", "#1f77b4"),
        ("Gradient Boosting (GBDT / XGBoost)", "#2ca02c"),
    ]

    # Sol Panel: R2 Skoru Karşılaştırması, Sağ Panel: MAPE (%) Hata Oranı Karşılaştırması
    px, py, pw, ph = 75, 75, 445, 300
    svg.append(f'<text x="{px+pw/2}" y="{py-12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">Açıklayıcılık Katsayısı (R² Skoru - Yüksek Daha İyi)</text>\n')
    svg.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="#fafafa" stroke="#ccc"/>\n')

    for i in range(6):
        val = i * 0.2
        yy = py + ph - (i / 5.0) * ph
        svg.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        svg.append(f'<text x="{px-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">{val:.1f}</text>\n')

    for t_idx, t_name in enumerate(tasks):
        gx = px + 22 + t_idx * 142
        for m_idx, (m_name, col) in enumerate(models):
            rec = next(r for r in all_metrics if r["task"] == t_name and r["model"] == m_name)
            r2 = max(0.05, rec["R2"])
            bh = r2 * ph
            bx = gx + m_idx * 27
            by = py + ph - bh
            svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="24" height="{bh:.1f}" fill="{col}" rx="2"/>\n')
            svg.append(f'<text x="{bx+12:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="8.5" font-weight="bold" fill="#222">{rec["R2"]:.2f}</text>\n')
        svg.append(f'<text x="{gx+52}" y="{py+ph+18}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#222">{t_name}</text>\n')

    # Sağ Panel: MAPE (%)
    px2, py2, pw2, ph2 = 595, 75, 445, 300
    svg.append(f'<text x="{px2+pw2/2}" y="{py2-12}" text-anchor="middle" font-size="14" font-weight="bold" fill="#222">Ortalama Yüzde Hata (MAPE % - Düşük Daha İyi)</text>\n')
    svg.append(f'<rect x="{px2}" y="{py2}" width="{pw2}" height="{ph2}" fill="#fafafa" stroke="#ccc"/>\n')

    ymax_mape = 25.0
    for i in range(6):
        val = ymax_mape * i / 5.0
        yy = py2 + ph2 - (i / 5.0) * ph2
        svg.append(f'<line x1="{px2}" y1="{yy:.1f}" x2="{px2+pw2}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        svg.append(f'<text x="{px2-8}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">%{val:.0f}</text>\n')

    for t_idx, t_name in enumerate(tasks):
        gx = px2 + 22 + t_idx * 142
        for m_idx, (m_name, col) in enumerate(models):
            rec = next(r for r in all_metrics if r["task"] == t_name and r["model"] == m_name)
            mp = min(ymax_mape, rec["MAPE_pct"])
            bh = (mp / ymax_mape) * ph2
            bx = gx + m_idx * 27
            by = py2 + ph2 - bh
            svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="24" height="{bh:.1f}" fill="{col}" rx="2"/>\n')
            svg.append(f'<text x="{bx+12:.1f}" y="{by-4:.1f}" text-anchor="middle" font-size="8.5" font-weight="bold" fill="#222">%{rec["MAPE_pct"]:.1f}</text>\n')
        svg.append(f'<text x="{gx+52}" y="{py2+ph2+18}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#222">{t_name}</text>\n')

    # Legend
    lx = 120
    for m_name, col in models:
        svg.append(f'<rect x="{lx}" y="420" width="16" height="12" fill="{col}" rx="2"/>\n')
        svg.append(f'<text x="{lx+22}" y="431" font-size="11.5" font-weight="600" fill="#222">{m_name}</text>\n')
        lx += 225

    svg.append('</svg>\n')
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(svg)


def render_actual_vs_pred_svg(ts_list, y_true, y_pred, rain_flags, title, ylabel, out_path):
    w, h = 1100, 430
    svg = [svg_header(w, h)]
    svg.append(f'<text x="550" y="32" text-anchor="middle" font-size="17" font-weight="bold" fill="#1a1a1a">{title}</text>\n')

    px, py, pw, ph = 80, 65, 960, 290
    svg.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="#fafafa" stroke="#ccc"/>\n')

    n = len(y_true)
    ymin = max(0.0, min(min(y_true), min(y_pred)) * 0.88)
    ymax = max(max(y_true), max(y_pred)) * 1.10

    # Rainy hour background shading
    for i in range(n):
        if rain_flags[i]:
            xx = px + (i / max(1, n - 1)) * pw
            bw = pw / max(1, n) + 1.5
            svg.append(f'<rect x="{xx:.1f}" y="{py}" width="{bw:.1f}" height="{ph}" fill="#cfe8ff" opacity="0.65"/>\n')

    for i in range(6):
        val = ymin + (ymax - ymin) * i / 5.0
        yy = py + ph - (i / 5.0) * ph
        svg.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e0e0e0" stroke-dasharray="4,4"/>\n')
        lbl = f"{int(val):,}" if ymax > 200 else f"{val:.1f}"
        svg.append(f'<text x="{px-10}" y="{yy+4:.1f}" text-anchor="end" font-size="11" fill="#555">{lbl}</text>\n')

    step = max(1, n // 8)
    for i in range(0, n, step):
        xx = px + (i / max(1, n - 1)) * pw
        svg.append(f'<line x1="{xx:.1f}" y1="{py}" x2="{xx:.1f}" y2="{py+ph}" stroke="#eee"/>\n')
        svg.append(f'<text x="{xx:.1f}" y="{py+ph+18}" text-anchor="middle" font-size="10" fill="#444">{ts_list[i][:13]}h</text>\n')

    # True vs Pred polylines
    pts_true = []
    pts_pred = []
    for i in range(n):
        xx = px + (i / max(1, n - 1)) * pw
        yt = py + ph - ((y_true[i] - ymin) / (ymax - ymin)) * ph
        yp = py + ph - ((y_pred[i] - ymin) / (ymax - ymin)) * ph
        pts_true.append(f"{xx:.1f},{max(py, min(py+ph, yt)):.1f}")
        pts_pred.append(f"{xx:.1f},{max(py, min(py+ph, yp)):.1f}")

    svg.append(f'<polyline fill="none" stroke="#1f77b4" stroke-width="2.2" points="{" ".join(pts_true)}"/>\n')
    svg.append(f'<polyline fill="none" stroke="#d62728" stroke-width="2.0" stroke-dasharray="5,3" points="{" ".join(pts_pred)}"/>\n')

    # Legend
    svg.append('<rect x="260" y="395" width="22" height="4" fill="#1f77b4"/>\n')
    svg.append('<text x="290" y="401" font-size="12" font-weight="bold" fill="#1f77b4">Gerçekleşen Değer (İBB Sensör / İstasyon)</text>\n')
    svg.append('<rect x="590" y="395" width="22" height="4" fill="#d62728"/>\n')
    svg.append('<text x="620" y="401" font-size="12" font-weight="bold" fill="#d62728">Gradient Boosting Model Tahmini</text>\n')
    svg.append('<rect x="860" y="390" width="16" height="12" fill="#cfe8ff" stroke="#88bbee"/>\n')
    svg.append('<text x="882" y="401" font-size="11.5" fill="#333">Yağışlı Saatler</text>\n')

    svg.append('</svg>\n')
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(svg)


def render_feature_importance_svg(imp_rows: list, exo_imp_rows: list, out_path: str):
    w, h = 1120, 500
    svg = [svg_header(w, h)]
    svg.append(
        '<text x="560" y="30" text-anchor="middle" font-size="17" font-weight="bold" fill="#1a1a1a">'
        'Özellik Önem Düzeyleri (Feature Importance): Kısa Vadeli vs. Takvim ve Hava Durumu Odaklı Model</text>\n'
    )

    # Sol Panel: Kısa Vadeli (Lag Dahil) İlk 10 Özellik
    svg.append('<text x="280" y="56" text-anchor="middle" font-size="13.5" font-weight="bold" fill="#1f77b4">A) Kısa Vadeli Model (Geçmiş Saat Gecikmeleri Dahil)</text>\n')
    top10_lag = imp_rows[:10]
    px1, py1, pw1 = 230, 75, 270
    max_v1 = max(r["combined_importance_pct"] for r in top10_lag) * 1.18
    for idx, r in enumerate(top10_lag):
        yy = py1 + idx * 36
        bw = (r["combined_importance_pct"] / max_v1) * pw1
        col = "#1f77b4" if "lag" in r["feature"] else "#2ca02c"
        lbl = r["label_tr"].split(" (")[0]
        svg.append(f'<text x="{px1-8}" y="{yy+16}" text-anchor="end" font-size="10.5" font-weight="600" fill="#222">{lbl}</text>\n')
        svg.append(f'<rect x="{px1}" y="{yy+3}" width="{bw:.1f}" height="19" fill="{col}" rx="3" opacity="0.88"/>\n')
        svg.append(f'<text x="{px1+bw+6:.1f}" y="{yy+17}" font-size="10.5" font-weight="bold" fill="#222">%{r["combined_importance_pct"]:.1f}</text>\n')

    # Sağ Panel: İleri Tarihli / Dışsal Model (Sadece Zaman + Takvim + Okul + Hava Durumu)
    svg.append('<text x="830" y="56" text-anchor="middle" font-size="13.5" font-weight="bold" fill="#d62728">B) Senaryo Modeli (Takvim, Okul ve Hava Durumu Etkisi)</text>\n')
    top10_exo = exo_imp_rows[:10]
    px2, py2, pw2 = 775, 75, 275
    max_v2 = max(r["exo_importance_pct"] for r in top10_exo) * 1.18
    for idx, r in enumerate(top10_exo):
        yy = py2 + idx * 36
        bw = (r["exo_importance_pct"] / max_v2) * pw2
        f = r["feature"]
        if f in ("temperature_2m", "relative_humidity_2m", "precipitation", "rain", "wind_speed_10m", "is_rainy", "is_heavy_rain"):
            col = "#ff7f0e"
        elif f in ("is_school_open", "is_weekend", "is_holiday", "is_holiday_eve", "day_of_week", "dow_sin", "dow_cos", "month"):
            col = "#d62728"
        else:
            col = "#2ca02c"
        lbl = r["label_tr"].split(" (")[0]
        svg.append(f'<text x="{px2-8}" y="{yy+16}" text-anchor="end" font-size="10.5" font-weight="600" fill="#222">{lbl}</text>\n')
        svg.append(f'<rect x="{px2}" y="{yy+3}" width="{bw:.1f}" height="19" fill="{col}" rx="3" opacity="0.88"/>\n')
        svg.append(f'<text x="{px2+bw+6:.1f}" y="{yy+17}" font-size="10.5" font-weight="bold" fill="#222">%{r["exo_importance_pct"]:.1f}</text>\n')

    svg.append('<rect x="140" y="465" width="14" height="12" fill="#1f77b4" rx="2"/>\n')
    svg.append('<text x="160" y="475" font-size="11" fill="#222">Geçmiş Yoğunluk Gecikmeleri (Lag)</text>\n')
    svg.append('<rect x="390" y="465" width="14" height="12" fill="#2ca02c" rx="2"/>\n')
    svg.append('<text x="410" y="475" font-size="11" fill="#222">Saat / Koridor Özellikleri</text>\n')
    svg.append('<rect x="610" y="465" width="14" height="12" fill="#d62728" rx="2"/>\n')
    svg.append('<text x="630" y="475" font-size="11" fill="#222">Takvim, Okul ve Tatil Özellikleri</text>\n')
    svg.append('<rect x="850" y="465" width="14" height="12" fill="#ff7f0e" rx="2"/>\n')
    svg.append('<text x="870" y="475" font-size="11" fill="#222">Hava Durumu (Sıcaklık, Yağış, Rüzgâr)</text>\n')

    svg.append('</svg>\n')
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(svg)


def main():
    t0 = time.time()
    os.makedirs("models", exist_ok=True)
    os.makedirs("reports/figures", exist_ok=True)

    print("[INFO] Birleştirilmiş veri seti yükleniyor...")
    with open("data/processed/istanbul_traffic_transport_master_2023_2024.csv", "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    # Kronolojik Eğitim / Test Ayrımı:
    # Eğitim: 2023-01-01 .. 2024-08-31 (20 Ay)
    # Test:   2024-09-01 .. 2024-12-31 (Son 4 Ay)
    train_rows = [r for r in rows if r["date"] < "2024-09-01"]
    test_rows = [r for r in rows if r["date"] >= "2024-09-01"]
    print(f"[SPLIT] Kronolojik Ayrım -> Eğitim (Train): {len(train_rows):,} kayıt | Test: {len(test_rows):,} kayıt")

    X_train = [extract_feature_vector(r) for r in train_rows]
    X_test = [extract_feature_vector(r) for r in test_rows]
    thresholds = compute_feature_thresholds(X_train, max_bins=14)

    tasks = [
        ("Saatlik Trafik Hızı (km/s)", "avg_speed"),
        ("Saatlik Araç Yoğunluğu", "total_vehicles"),
        ("Toplu Taşıma Yolcu Yoğunluğu", "estimated_hourly_rail_passengers"),
    ]

    all_metrics = []
    saved_models = {"features": FEATURES_HOURLY, "targets": {}}
    combined_imp = [0.0] * len(FEATURES_HOURLY)
    test_preds_by_task = {}

    for task_label, target_col in tasks:
        print(f"\n=== GÖREV: {task_label} ({target_col}) ===")
        y_train = [float(r[target_col]) for r in train_rows]
        y_test = [float(r[target_col]) for r in test_rows]

        # 1) Ridge Regression
        ridge = RidgeRegressor(alpha=15.0).fit(X_train, y_train)
        p_ridge = ridge.predict(X_test)
        m_ridge = compute_metrics(y_test, p_ridge)
        print(f"  1. Ridge Regresyon (Baseline)       -> R2: {m_ridge['R2']:.4f} | MAE: {m_ridge['MAE']} | RMSE: {m_ridge['RMSE']} | MAPE: %{m_ridge['MAPE_pct']}")
        all_metrics.append({"task": task_label, "target": target_col, "model": "Ridge Regresyon (Baseline)", **m_ridge})

        # 2) Decision Tree (CART)
        rng = random.Random(42)
        X_cols = [[X_train[i][j] for i in range(len(X_train))] for j in range(len(FEATURES_HOURLY))]
        dt_imp = [0.0] * len(FEATURES_HOURLY)
        sub_idx = rng.sample(range(len(X_train)), min(len(X_train), 9000))
        cart = FastRegressionTree(max_depth=7, min_samples_leaf=30, feature_fraction=1.0).fit(
            X_cols, y_train, sub_idx, thresholds, dt_imp, rng
        )
        p_cart = cart.predict(X_test)
        m_cart = compute_metrics(y_test, p_cart)
        print(f"  2. Karar Ağacı (CART)               -> R2: {m_cart['R2']:.4f} | MAE: {m_cart['MAE']} | RMSE: {m_cart['RMSE']} | MAPE: %{m_cart['MAPE_pct']}")
        all_metrics.append({"task": task_label, "target": target_col, "model": "Karar Ağacı (CART)", **m_cart})

        # 3) Random Forest
        rf = RandomForestModel(n_estimators=12, max_depth=8, min_samples_leaf=20, seed=42).fit(X_train, y_train, thresholds)
        p_rf = rf.predict(X_test)
        m_rf = compute_metrics(y_test, p_rf)
        print(f"  3. Random Forest (Rastgele Orman)   -> R2: {m_rf['R2']:.4f} | MAE: {m_rf['MAE']} | RMSE: {m_rf['RMSE']} | MAPE: %{m_rf['MAPE_pct']}")
        all_metrics.append({"task": task_label, "target": target_col, "model": "Random Forest (Rastgele Orman)", **m_rf})

        # 4) Gradient Boosting (GBDT)
        gbdt = HistGradientBoostingModel(n_estimators=26, learning_rate=0.16, max_depth=6, min_samples_leaf=22, seed=42).fit(
            X_train, y_train, thresholds
        )
        p_gbdt = gbdt.predict(X_test)
        m_gbdt = compute_metrics(y_test, p_gbdt)
        print(f"  4. Gradient Boosting (GBDT/XGBoost) -> R2: {m_gbdt['R2']:.4f} | MAE: {m_gbdt['MAE']} | RMSE: {m_gbdt['RMSE']} | MAPE: %{m_gbdt['MAPE_pct']}")
        all_metrics.append({"task": task_label, "target": target_col, "model": "Gradient Boosting (GBDT / XGBoost)", **m_gbdt})

        for j, v in enumerate(gbdt.feature_importances_):
            combined_imp[j] += v / len(tasks)

        saved_models["targets"][target_col] = {
            "gbdt": gbdt.to_dict(),
            "ridge": ridge.to_dict(),
            "metrics": m_gbdt,
        }
        test_preds_by_task[target_col] = (y_test, p_gbdt)

    # Metrikleri Kaydet
    with open("reports/model_comparison_metrics.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["task", "target", "model", "MAE", "RMSE", "MAPE_pct", "R2"])
        writer.writeheader()
        writer.writerows(all_metrics)

    with open("reports/model_comparison_metrics.json", "w", encoding="utf-8") as f:
        json.dump(all_metrics, f, ensure_ascii=False, indent=2)

    # Feature Importance Kaydet
    imp_rows = []
    for j, fname in enumerate(FEATURES_HOURLY):
        imp_rows.append({
            "feature": fname,
            "label_tr": FEATURE_LABELS_TR.get(fname, fname),
            "combined_importance_pct": round(combined_imp[j] * 100.0, 3),
        })
    imp_rows.sort(key=lambda r: r["combined_importance_pct"], reverse=True)

    with open("reports/feature_importance.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["feature", "label_tr", "combined_importance_pct"])
        writer.writeheader()
        writer.writerows(imp_rows)

    with open("models/trained_models.json", "w", encoding="utf-8") as f:
        json.dump(saved_models, f)

    # Grafikleri Üret
    render_model_benchmark_svg(all_metrics, "reports/figures/04_model_benchmark_comparison.svg")
    render_feature_importance_svg(imp_rows, "reports/figures/07_feature_importance_ranking.svg")

    # Test setinden örnek 1 haftalık kesit (Mecidiyeköy-Şişli, Ekim 2024 yağmurlu hafta)
    sample_indices = [
        i for i, r in enumerate(test_rows)
        if r["corridor"] == "MECIDIYEKOY_SISLI" and "2024-10-14" <= r["date"] <= "2024-10-21"
    ][:168]
    if sample_indices:
        ts_sub = [test_rows[i]["timestamp"] for i in sample_indices]
        rain_sub = [int(test_rows[i]["is_rainy"]) == 1 for i in sample_indices]

        yt_spd, yp_spd = test_preds_by_task["avg_speed"]
        render_actual_vs_pred_svg(
            ts_sub,
            [yt_spd[i] for i in sample_indices],
            [yp_spd[i] for i in sample_indices],
            rain_sub,
            "Mecidiyeköy-Şişli Koridoru: Gerçekleşen vs. Tahmin Edilen Saatlik Trafik Hızı (km/s) [Test Seti]",
            "Ortalama Hız (km/s)",
            "reports/figures/05_actual_vs_predicted_traffic_speed.svg",
        )

        yt_pax, yp_pax = test_preds_by_task["estimated_hourly_rail_passengers"]
        render_actual_vs_pred_svg(
            ts_sub,
            [yt_pax[i] for i in sample_indices],
            [yp_pax[i] for i in sample_indices],
            rain_sub,
            "Mecidiyeköy-Şişli Koridoru: Gerçekleşen vs. Tahmin Edilen Saatlik Raylı Sistem Yolcu Yoğunluğu [Test Seti]",
            "Saatlik Yolcu Sayısı",
            "reports/figures/06_actual_vs_predicted_public_transport.svg",
        )

    print(f"\n[OK] Tüm modeller eğitildi, değerlendirildi ve grafikler üretildi ({time.time() - t0:.1f} sn).")


if __name__ == "__main__":
    main()
