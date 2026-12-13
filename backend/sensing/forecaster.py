"""Anti-Leakage Quantile Demand Forecaster, Live Inference & Feature Attribution.

Trains and persists LightGBM Quantile Regressors (Q20, Q50, Q85) on historical
demand + weather covariates, and runs live multi-source inference combining
SKU inventory velocity, multi-day weather forecasts, holiday flags, and
unstructured operational alerts.
"""

from __future__ import annotations

import ctypes
from datetime import date as dt_date
import json
import logging
from pathlib import Path
import site
from typing import Any
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


logger = logging.getLogger(__name__)


def _import_lightgbm() -> Any:
    """Import LightGBM, preloading bundled libgomp from scikit-learn/scipy wheels on slim Linux containers."""
    try:
        import lightgbm as _lgb

        return _lgb
    except OSError:
        try:
            search_roots: list[Path] = []
            for sp in site.getsitepackages():
                search_roots.append(Path(sp))
            search_roots.append(Path(site.__file__).resolve().parent / "site-packages")
            for root in search_roots:
                for libs_dir in ("scikit_learn.libs", "scipy.libs", "lightgbm/.libs"):
                    candidate_dir = root / libs_dir
                    if not candidate_dir.exists():
                        continue
                    for so_path in sorted(candidate_dir.glob("libgomp*.so*")):
                        try:
                            ctypes.CDLL(str(so_path), mode=getattr(ctypes, "RTLD_GLOBAL", 0))
                            import lightgbm as _lgb

                            return _lgb
                        except OSError:
                            continue
        except Exception:
            pass
        return None
    except ImportError:
        return None


lgb = _import_lightgbm()


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_MODELS_DIR = ROOT_DIR / "data" / "processed" / "models"

FEATURE_COLS = [
    "lag_1",
    "lag_7",
    "lag_14",
    "roll_mean_7",
    "roll_std_14",
    "forecast_precip_mm",
    "forecast_temp_max_c",
    "is_weekend",
    "is_festival_window",
    "monsoon_intensity",
    "family_code",
]

FAMILY_CODES: dict[str, int] = {
    "RAIN_GEAR": 0,
    "MOSQUITO_CARE": 1,
    "HOT_BEVERAGES": 2,
    "INSTANT_NOODLES": 3,
    "FESTIVE_BISCUITS": 4,
    "BOTTLED_WATER": 5,
    "DRY_RATIONS": 6,
    "COLD_BEVERAGES": 7,
    "CHILLED_DAIRY": 8,
    "FRESH_PRODUCE": 9,
    "COOLING_APPLIANCES": 10,
    "SUN_AND_SKIN_CARE": 11,
    "COLD_AND_FLU_OTC": 12,
    "SCHOOL_STATIONERY": 13,
    "LAUNDRY_AND_CLEANING": 14,
    "COOKING_OILS_SPICES": 15,
    "FROZEN_MEATS_SEAFOOD": 16,
    "BABY_CARE": 17,
    "PERSONAL_HYGIENE": 18,
    "PACKAGING_AND_HARDWARE": 19,
}

# Calm baseline daily family volume used as lag context for live forward inference
DEFAULT_FAMILY_LAGS: dict[str, dict[str, float]] = {
    "RAIN_GEAR": {"lag_1": 42.0, "lag_7": 40.0, "lag_14": 41.0, "roll_mean_7": 41.0, "roll_std_14": 4.2},
    "MOSQUITO_CARE": {"lag_1": 65.0, "lag_7": 64.0, "lag_14": 63.0, "roll_mean_7": 64.5, "roll_std_14": 5.5},
    "HOT_BEVERAGES": {"lag_1": 95.0, "lag_7": 94.0, "lag_14": 93.0, "roll_mean_7": 94.5, "roll_std_14": 7.1},
    "INSTANT_NOODLES": {"lag_1": 115.0, "lag_7": 112.0, "lag_14": 114.0, "roll_mean_7": 113.5, "roll_std_14": 8.4},
    "FESTIVE_BISCUITS": {"lag_1": 160.0, "lag_7": 158.0, "lag_14": 156.0, "roll_mean_7": 158.0, "roll_std_14": 11.2},
    "BOTTLED_WATER": {"lag_1": 240.0, "lag_7": 236.0, "lag_14": 238.0, "roll_mean_7": 238.0, "roll_std_14": 14.0},
    "DRY_RATIONS": {"lag_1": 310.0, "lag_7": 308.0, "lag_14": 305.0, "roll_mean_7": 308.0, "roll_std_14": 16.5},
    "COLD_BEVERAGES": {"lag_1": 140.0, "lag_7": 138.0, "lag_14": 141.0, "roll_mean_7": 139.5, "roll_std_14": 9.8},
    "CHILLED_DAIRY": {"lag_1": 175.0, "lag_7": 172.0, "lag_14": 174.0, "roll_mean_7": 173.5, "roll_std_14": 10.5},
    "FRESH_PRODUCE": {"lag_1": 150.0, "lag_7": 148.0, "lag_14": 149.0, "roll_mean_7": 149.0, "roll_std_14": 9.2},
    "COOLING_APPLIANCES": {"lag_1": 28.0, "lag_7": 27.0, "lag_14": 28.0, "roll_mean_7": 27.5, "roll_std_14": 3.4},
    "SUN_AND_SKIN_CARE": {"lag_1": 54.0, "lag_7": 52.0, "lag_14": 53.0, "roll_mean_7": 53.0, "roll_std_14": 4.8},
    "COLD_AND_FLU_OTC": {"lag_1": 62.0, "lag_7": 60.0, "lag_14": 61.0, "roll_mean_7": 61.0, "roll_std_14": 5.2},
    "SCHOOL_STATIONERY": {"lag_1": 74.0, "lag_7": 72.0, "lag_14": 73.0, "roll_mean_7": 73.0, "roll_std_14": 6.4},
    "LAUNDRY_AND_CLEANING": {"lag_1": 125.0, "lag_7": 122.0, "lag_14": 124.0, "roll_mean_7": 124.0, "roll_std_14": 8.8},
    "COOKING_OILS_SPICES": {"lag_1": 190.0, "lag_7": 186.0, "lag_14": 188.0, "roll_mean_7": 188.0, "roll_std_14": 11.4},
    "FROZEN_MEATS_SEAFOOD": {"lag_1": 118.0, "lag_7": 115.0, "lag_14": 116.0, "roll_mean_7": 116.5, "roll_std_14": 8.6},
    "BABY_CARE": {"lag_1": 105.0, "lag_7": 103.0, "lag_14": 104.0, "roll_mean_7": 104.0, "roll_std_14": 6.2},
    "PERSONAL_HYGIENE": {"lag_1": 165.0, "lag_7": 162.0, "lag_14": 164.0, "roll_mean_7": 163.5, "roll_std_14": 9.1},
    "PACKAGING_AND_HARDWARE": {"lag_1": 48.0, "lag_7": 47.0, "lag_14": 48.0, "roll_mean_7": 47.5, "roll_std_14": 4.5},
}


def pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, quantile: float) -> float:
    err = y_true - y_pred
    return float(np.mean(np.maximum(quantile * err, (quantile - 1.0) * err)))


def bootstrap_ci(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    metric_fn: Any,
    n_boot: int = 200,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Compute point estimate and 95% bootstrap confidence interval."""
    rng = np.random.default_rng(seed)
    n = len(y_true)
    point = float(metric_fn(y_true, y_pred))
    if n < 5:
        return point, point, point
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        vals.append(float(metric_fn(y_true[idx], y_pred[idx])))
    low, high = np.percentile(vals, [2.5, 97.5])
    return round(point, 4), round(float(low), 4), round(float(high), 4)


def _mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def _wape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    denom = float(np.sum(np.abs(y_true)))
    return float(np.sum(np.abs(y_true - y_pred)) / max(denom, 1e-6))


def train_and_audit_models(
    history_df: pd.DataFrame,
    audit_output_path: Path | None = None,
    models_dir: Path | None = DEFAULT_MODELS_DIR,
) -> dict[str, Any]:
    """Train Seasonal Naive, Ridge, and LightGBM Quantiles with zero data leakage."""
    df = history_df.sort_values(["date", "family"]).reset_index(drop=True)

    missing_audit = {
        col: int(df[col].isna().sum())
        for col in FEATURE_COLS + ["units"]
        if col in df.columns
    }
    df = df.dropna(subset=["units"]).reset_index(drop=True)

    # Strict chronological split: 65% Train, 15% Validation, 20% Test
    unique_dates = sorted(df["date"].unique())
    n_dates = len(unique_dates)
    train_end_idx = int(n_dates * 0.65)
    val_end_idx = int(n_dates * 0.80)

    train_dates = set(unique_dates[:train_end_idx])
    val_dates = set(unique_dates[train_end_idx:val_end_idx])
    test_dates = set(unique_dates[val_end_idx:])

    train_df = df[df["date"].isin(train_dates)].copy()
    val_df = df[df["date"].isin(val_dates)].copy()
    test_df = df[df["date"].isin(test_dates)].copy()

    X_train = train_df[FEATURE_COLS]
    y_train = train_df["units"].to_numpy(dtype=float)
    y_train_log = np.log1p(np.maximum(0.0, y_train))

    X_val = val_df[FEATURE_COLS]
    X_test = test_df[FEATURE_COLS]
    y_test = test_df["units"].to_numpy(dtype=float)

    imputer = SimpleImputer(strategy="median")
    X_train_imp = pd.DataFrame(imputer.fit_transform(X_train), columns=FEATURE_COLS)
    X_val_imp = pd.DataFrame(imputer.transform(X_val), columns=FEATURE_COLS)
    X_test_imp = pd.DataFrame(imputer.transform(X_test), columns=FEATURE_COLS)

    y_val = val_df["units"].to_numpy(dtype=float)
    y_val_log = np.log1p(np.maximum(0.0, y_val))

    naive_test_pred = np.maximum(0.0, test_df["lag_7"].fillna(0.0).to_numpy(dtype=float))
    ma7_test_pred = np.maximum(0.0, test_df["roll_mean_7"].fillna(test_df["lag_7"].fillna(0.0)).to_numpy(dtype=float))

    ridge_pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("ridge", Ridge(alpha=5.0, random_state=42)),
        ]
    )
    ridge_pipe.fit(X_train_imp, y_train_log)
    ridge_test_pred = np.maximum(0.0, np.expm1(ridge_pipe.predict(X_test_imp)))

    quantiles = {0.20: "q20", 0.50: "q50", 0.85: "q85"}
    lgb_models: dict[str, lgb.LGBMRegressor] = {}
    lgb_test_preds: dict[str, np.ndarray] = {}
    best_params: dict[str, dict[str, Any]] = {}
    calibration_scales: dict[str, float] = {}

    param_grid = [
        {"num_leaves": nl, "learning_rate": lr, "min_child_samples": mcs, "reg_alpha": ra, "reg_lambda": rl}
        for nl in (15, 23, 31)
        for lr in (0.04, 0.06)
        for mcs in (8, 12)
        for ra, rl in ((0.0, 0.2), (0.2, 1.0))
    ]

    for alpha, name in quantiles.items():
        best_val_loss = float("inf")
        best_model: lgb.LGBMRegressor | None = None
        best_cfg: dict[str, Any] = {}
        best_val_pred: np.ndarray | None = None

        for cfg in param_grid:
            cand = lgb.LGBMRegressor(
                objective="quantile",
                alpha=alpha,
                n_estimators=260,
                subsample=0.85,
                subsample_freq=1,
                colsample_bytree=0.85,
                random_state=42,
                verbose=-1,
                **cfg,
            )
            cand.fit(
                X_train_imp,
                y_train_log,
                eval_set=[(X_val_imp, y_val_log)],
                callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
            )
            val_pred = np.maximum(0.0, np.expm1(cand.predict(X_val_imp)))
            v_loss = pinball_loss(y_val, val_pred, alpha)
            if v_loss < best_val_loss:
                best_val_loss = v_loss
                best_model = cand
                best_val_pred = val_pred
                best_cfg = {
                    **cfg,
                    "best_iteration": int(getattr(cand, "best_iteration_", 0) or cand.n_estimators),
                    "val_pinball_loss": round(v_loss, 4),
                }

        assert best_model is not None and best_val_pred is not None
        # Leakage-free conformal multiplicative calibration strictly on validation split
        ratios = y_val / np.maximum(best_val_pred, 1e-3)
        scale = float(np.clip(np.quantile(ratios, alpha), 0.88, 1.15))

        lgb_models[name] = best_model
        best_params[name] = best_cfg
        calibration_scales[name] = round(scale, 4)
        raw_test = np.maximum(0.0, np.expm1(best_model.predict(X_test_imp)))
        lgb_test_preds[name] = np.maximum(0.0, raw_test * scale)

    # Persist trained models, imputer & validation conformal calibration
    if models_dir is not None:
        models_dir.mkdir(parents=True, exist_ok=True)
        joblib.dump(imputer, models_dir / "imputer.joblib")
        for name, model in lgb_models.items():
            joblib.dump(model, models_dir / f"lgb_{name}.joblib")
        (models_dir / "calibration.json").write_text(
            json.dumps({"scales": calibration_scales, "best_params": best_params}, indent=2),
            encoding="utf-8",
        )
        _MODEL_CACHE.clear()

    q20_t = np.minimum(lgb_test_preds["q20"], lgb_test_preds["q50"])
    q50_t = lgb_test_preds["q50"]
    q85_t = np.maximum(lgb_test_preds["q85"], lgb_test_preds["q50"])

    shap_features: list[dict[str, Any]] = []
    try:
        import shap

        explainer = shap.TreeExplainer(lgb_models["q50"])
        shap_sample = X_test_imp.iloc[: min(300, len(X_test_imp))]
        shap_vals = explainer.shap_values(shap_sample)
        mean_abs_shap = np.mean(np.abs(shap_vals), axis=0)
        total_shap = float(np.sum(mean_abs_shap)) or 1.0
        shap_features = [
            {
                "feature": col,
                "mean_abs_shap": round(float(val), 4),
                "share_pct": round(100.0 * float(val) / total_shap, 1),
            }
            for col, val in sorted(zip(FEATURE_COLS, mean_abs_shap), key=lambda x: x[1], reverse=True)
        ]
    except ImportError:
        pass

    models_benchmark = []
    for label, preds in [
        ("Seasonal Naive (Lag-7)", naive_test_pred),
        ("7-Day Moving Average", ma7_test_pred),
        ("Ridge GLM (Log-Linear)", ridge_test_pred),
        ("LightGBM Q50 (MycoSlot)", q50_t),
    ]:
        mae_pt, mae_lo, mae_hi = bootstrap_ci(y_test, preds, _mae)
        wape_pt, wape_lo, wape_hi = bootstrap_ci(y_test, preds, _wape)
        models_benchmark.append(
            {
                "model": label,
                "mae": mae_pt,
                "mae_ci95": [mae_lo, mae_hi],
                "wape_pct": round(wape_pt * 100.0, 2),
                "wape_ci95_pct": [round(wape_lo * 100.0, 2), round(wape_hi * 100.0, 2)],
            }
        )

    cov_q20 = float(np.mean(y_test <= q20_t))
    cov_q50 = float(np.mean(y_test <= q50_t))
    cov_q85 = float(np.mean(y_test <= q85_t))

    rain_mask = test_df["family"] == "RAIN_GEAR"
    if not rain_mask.any():
        rain_mask = pd.Series([True] * len(test_df), index=test_df.index)
    rain_df = test_df[rain_mask].copy()
    rain_df["q20"] = q20_t[rain_mask.to_numpy()]
    rain_df["q50"] = q50_t[rain_mask.to_numpy()]
    rain_df["q85"] = q85_t[rain_mask.to_numpy()]
    rain_df["naive"] = naive_test_pred[rain_mask.to_numpy()]
    fan_series = [
        {
            "date": str(r["date"]),
            "actual": round(float(r["units"]), 1),
            "q20": round(float(r["q20"]), 1),
            "q50": round(float(r["q50"]), 1),
            "q85": round(float(r["q85"]), 1),
            "naive": round(float(r["naive"]), 1),
        }
        for _, r in rain_df.sort_values("date").tail(35).iterrows()
    ]

    audit_payload = {
        "split_protocol": {
            "method": "Strict Chronological Split (Fit Imputers/Scalers on Train Only)",
            "train_dates": f"{min(train_dates)} to {max(train_dates)} ({len(train_dates)} days)",
            "val_dates": f"{min(val_dates)} to {max(val_dates)} ({len(val_dates)} days)",
            "test_dates": f"{min(test_dates)} to {max(test_dates)} ({len(test_dates)} days)",
            "train_rows": int(len(train_df)),
            "val_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
        },
        "missing_value_audit": missing_audit,
        "models_benchmark": models_benchmark,
        "quantile_calibration": {
            "pinball_q20": round(pinball_loss(y_test, q20_t, 0.20), 4),
            "pinball_q50": round(pinball_loss(y_test, q50_t, 0.50), 4),
            "pinball_q85": round(pinball_loss(y_test, q85_t, 0.85), 4),
            "empirical_coverage": {
                "q20_target_20pct": round(cov_q20 * 100.0, 1),
                "q50_target_50pct": round(cov_q50 * 100.0, 1),
                "q85_target_85pct": round(cov_q85 * 100.0, 1),
            },
            "validation_calibration_scales": calibration_scales,
        },
        "selected_hyperparameters": best_params,
        "shap_feature_importance": shap_features,
        "fan_chart_rain_gear": fan_series,
    }

    if audit_output_path is not None:
        audit_output_path.parent.mkdir(parents=True, exist_ok=True)
        audit_output_path.write_text(json.dumps(audit_payload, indent=2), encoding="utf-8")

    return audit_payload


_MODEL_CACHE: dict[str, Any] = {}


def load_trained_forecasters(models_dir: Path = DEFAULT_MODELS_DIR) -> dict[str, Any]:
    """Load persisted LightGBM Quantile models, imputer & calibration cleanly into memory."""
    key = str(models_dir.resolve())
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    cal_path = models_dir / "calibration.json"
    scales = {"q20": 1.0, "q50": 1.0, "q85": 1.0}
    if cal_path.exists():
        try:
            cal_data = json.loads(cal_path.read_text(encoding="utf-8"))
            for k in scales:
                scales[k] = float(cal_data.get("scales", {}).get(k, 1.0))
        except Exception:
            pass
    if lgb is None:
        bundle = {"fallback": True, "scales": scales}
        _MODEL_CACHE[key] = bundle
        return bundle
    try:
        imputer = joblib.load(models_dir / "imputer.joblib")
        trained_sk = getattr(imputer, "_sklearn_version", None)
        if trained_sk and trained_sk != sklearn.__version__:
            logger.warning(
                "Model bundle sklearn version %s differs from runtime %s — monitor predictions.",
                trained_sk,
                sklearn.__version__,
            )
        bundle = {
            "fallback": False,
            "imputer": imputer,
            "q20": joblib.load(models_dir / "lgb_q20.joblib"),
            "q50": joblib.load(models_dir / "lgb_q50.joblib"),
            "q85": joblib.load(models_dir / "lgb_q85.joblib"),
            "scales": scales,
        }
    except Exception as exc:
        logger.warning("Could not load LightGBM bundle (%s); using statistical quantile fallback.", exc.__class__.__name__)
        bundle = {"fallback": True, "scales": scales}
    _MODEL_CACHE[key] = bundle
    return bundle


def predict_live_family_forecasts(
    daily_weather: list[dict[str, Any]],
    horizon_analysis: dict[str, Any] | None = None,
    festival_active: bool = False,
    b2b_promo_families: list[str] | None = None,
    active_news_signals: list[dict[str, Any]] | None = None,
    shock_direction: str = "NEUTRAL",
    shock_families: list[str] | None = None,
    shock_confidence: float = 0.0,
    min_payback_days: int = 4,
    models_dir: Path = DEFAULT_MODELS_DIR,
    live_family_lags: dict[str, dict[str, float]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Run live LightGBM Quantile inference over the FORWARD horizon (Days +1..+13).

    Enforces Forward-Horizon Persistence Gating:
    - Evaluates upcoming days (Days +1..+10) rather than Day 0 (Today), so a
      passing 1-day rainstorm today does NOT trigger unnecessary rack moves.
    - Combines multi-day weather persistence with non-weather signals (local
      news RSS alerts, B2B retail promos, and holiday calendars).
    """
    bundle = load_trained_forecasters(models_dir)
    # Evaluate LightGBM specifically on future Days +1..+10 (skip Day 0 today so 1-day rain doesn't bias!)
    future_days = daily_weather[1:11] if len(daily_weather) > 1 else daily_weather
    if not future_days:
        future_days = [{"date": "Day+1", "precip_mm": 5.0, "temp_max_c": 30.0}]

    shock_fam_set = set(shock_families or [])
    promo_fam_set = set(b2b_promo_families or [])

    # Aggregate active news RSS signal effects per family
    news_fam_days: dict[str, int] = {}
    news_fam_reasons: dict[str, str] = {}
    for sig in active_news_signals or []:
        p_days = int(sig.get("persists_days", 0))
        for f_name in sig.get("affected_families", []):
            if p_days > news_fam_days.get(f_name, 0):
                news_fam_days[f_name] = p_days
                news_fam_reasons[f_name] = f"{sig.get('factor_label', 'News Signal')} ({p_days}d)"

    rows: list[dict[str, Any]] = []
    meta_rows: list[tuple[str, float, float]] = []
    for day_idx, wx in enumerate(future_days):
        precip = float(wx.get("precip_mm", 5.0))
        temp_c = float(wx.get("temp_max_c", 30.0))
        monsoon_intensity = round(float(min(1.0, precip / 60.0)), 3)
        raw_date = str(wx.get("date", ""))[:10]
        try:
            is_wknd = 1 if dt_date.fromisoformat(raw_date).weekday() in {5, 6} else 0
        except ValueError:
            is_wknd = 1 if ((day_idx + 1) % 7 in {5, 6}) else 0
        is_fest = 1 if festival_active else 0

        for fam, fam_code in FAMILY_CODES.items():
            lags = (live_family_lags or {}).get(fam) or DEFAULT_FAMILY_LAGS[fam]
            rows.append(
                {
                    "lag_1": lags["lag_1"],
                    "lag_7": lags["lag_7"],
                    "lag_14": lags["lag_14"],
                    "roll_mean_7": lags["roll_mean_7"],
                    "roll_std_14": lags["roll_std_14"],
                    "forecast_precip_mm": precip,
                    "forecast_temp_max_c": temp_c,
                    "is_weekend": is_wknd,
                    "is_festival_window": is_fest,
                    "monsoon_intensity": monsoon_intensity,
                    "family_code": fam_code,
                }
            )
            meta_rows.append((fam, precip, temp_c))

    X_live = pd.DataFrame(rows, columns=FEATURE_COLS)
    scales = bundle.get("scales", {"q20": 1.0, "q50": 1.0, "q85": 1.0})

    if bundle.get("fallback"):
        mean_arr = X_live["roll_mean_7"].to_numpy(dtype=float)
        std_arr = X_live["roll_std_14"].to_numpy(dtype=float)
        q20_pred = np.maximum(1.0, mean_arr - 0.84 * std_arr)
        q50_pred = np.maximum(1.0, mean_arr)
        q85_pred = np.maximum(q50_pred, mean_arr + 1.04 * std_arr)
    else:
        X_live_imp = pd.DataFrame(bundle["imputer"].transform(X_live), columns=FEATURE_COLS)
        q20_pred = np.maximum(0.0, np.expm1(bundle["q20"].predict(X_live_imp)) * float(scales.get("q20", 1.0)))
        q50_pred = np.maximum(0.0, np.expm1(bundle["q50"].predict(X_live_imp)) * float(scales.get("q50", 1.0)))
        q85_pred = np.maximum(0.0, np.expm1(bundle["q85"].predict(X_live_imp)) * float(scales.get("q85", 1.0)))

    q20_pred = np.minimum(q20_pred, q50_pred)
    q85_pred = np.maximum(q85_pred, q50_pred)

    fam_accum: dict[str, dict[str, Any]] = {
        fam: {"q20_sum": 0.0, "q50_sum": 0.0, "q85_sum": 0.0, "days": 0}
        for fam in FAMILY_CODES
    }
    for (fam, _p, _t), v20, v50, v85 in zip(meta_rows, q20_pred, q50_pred, q85_pred):
        fam_accum[fam]["q20_sum"] += float(v20)
        fam_accum[fam]["q50_sum"] += float(v50)
        fam_accum[fam]["q85_sum"] += float(v85)
        fam_accum[fam]["days"] += 1

    avg_fwd_precip = float(np.mean([float(d.get("precip_mm", 5.0)) for d in future_days]))
    avg_fwd_temp = float(np.mean([float(d.get("temp_max_c", 30.0)) for d in future_days]))
    wet_days_fwd = (
        int(horizon_analysis.get("forward_wet_days_count", 0))
        if horizon_analysis
        else sum(1 for d in future_days if float(d.get("precip_mm", 0.0)) >= 18.0)
    )
    hot_days_fwd = (
        int(horizon_analysis.get("forward_hot_days_count", 0))
        if horizon_analysis
        else sum(1 for d in future_days if float(d.get("temp_max_c", 30.0)) >= 33.0 and float(d.get("precip_mm", 0.0)) < 5.0)
    )
    regime_label = horizon_analysis.get("regime_label", "STEADY_NORMAL") if horizon_analysis else "STEADY_NORMAL"

    results: dict[str, dict[str, Any]] = {}
    for fam, acc in fam_accum.items():
        n_d = max(1, acc["days"])
        fam_lags = (live_family_lags or {}).get(fam) or DEFAULT_FAMILY_LAGS[fam]
        base_daily = float(fam_lags["roll_mean_7"])
        q20_daily = acc["q20_sum"] / n_d
        q50_daily = acc["q50_sum"] / n_d
        q85_daily = acc["q85_sum"] / n_d

        weather_reason = "Steady baseline demand ahead"
        extra_mult = 1.0
        sustained_future_days = 0

        if fam in {"RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES", "COLD_AND_FLU_OTC", "LAUNDRY_AND_CLEANING", "PACKAGING_AND_HARDWARE"}:
            if wet_days_fwd >= min_payback_days:
                rain_lift = 1.0 + min(0.85, (avg_fwd_precip - 15.0) / 45.0)
                if fam in {"COLD_AND_FLU_OTC", "PACKAGING_AND_HARDWARE"}:
                    rain_lift = max(1.30, rain_lift * 0.92)
                elif fam == "LAUNDRY_AND_CLEANING":
                    rain_lift = max(1.22, rain_lift * 0.85)
                extra_mult *= max(1.15, rain_lift)
                sustained_future_days = max(sustained_future_days, wet_days_fwd)
                weather_reason = f"Sustained {wet_days_fwd} wet days ahead ({avg_fwd_precip:.0f}mm/d) — stage & stock proactively"
            elif regime_label == "TRANSIENT_1DAY_RAIN":
                q20_daily = base_daily * 0.90
                q50_daily = base_daily * 1.04
                q85_daily = base_daily * 1.15
                sustained_future_days = 1
                weather_reason = "Rained today only (dry Days +2..+14) — layout move suppressed"
            elif fam == "RAIN_GEAR" and wet_days_fwd == 0 and avg_fwd_precip < 3.5:
                extra_mult *= 0.48
                sustained_future_days = max(sustained_future_days, max(4, hot_days_fwd))
                weather_reason = f"Dry sunny stretch ahead ({avg_fwd_precip:.1f}mm/d) — decrease umbrella & rain-gear intake"
            elif fam == "COLD_AND_FLU_OTC" and hot_days_fwd >= min_payback_days:
                extra_mult *= 0.66
                sustained_future_days = max(sustained_future_days, hot_days_fwd)
                weather_reason = f"Sustained warm dry weather ({avg_fwd_temp:.1f}°C) — lower cold & flu restock"
            elif fam == "HOT_BEVERAGES" and hot_days_fwd >= min_payback_days:
                extra_mult *= 0.75
                sustained_future_days = max(sustained_future_days, hot_days_fwd)
                weather_reason = f"Sustained hot weather ({avg_fwd_temp:.1f}°C) — lower hot beverage restock"
            elif fam == "PACKAGING_AND_HARDWARE" and hot_days_fwd >= min_payback_days:
                extra_mult *= 0.80
                sustained_future_days = max(sustained_future_days, hot_days_fwd)
                weather_reason = "Clear dry forecast — reduce emergency storm torch & tarpaulin intake"

        elif fam in {"BOTTLED_WATER", "COLD_BEVERAGES", "CHILLED_DAIRY", "FRESH_PRODUCE", "COOLING_APPLIANCES", "SUN_AND_SKIN_CARE", "FROZEN_MEATS_SEAFOOD"}:
            if hot_days_fwd >= min_payback_days:
                heat_mult = 1.52 if fam == "COOLING_APPLIANCES" else (1.46 if fam == "SUN_AND_SKIN_CARE" else 1.35)
                extra_mult *= heat_mult
                sustained_future_days = max(sustained_future_days, hot_days_fwd)
                weather_reason = f"Sustained {hot_days_fwd} hot days ({avg_fwd_temp:.1f}°C) ahead — heat/cooling surge"
            elif wet_days_fwd >= min_payback_days and fam in {"COOLING_APPLIANCES", "SUN_AND_SKIN_CARE"}:
                extra_mult *= 0.54
                sustained_future_days = max(sustained_future_days, wet_days_fwd)
                weather_reason = f"Sustained wet monsoon ({wet_days_fwd} wet days) — cut fan & sun-care intake"
            elif wet_days_fwd >= min_payback_days and avg_fwd_temp <= 26.5:
                extra_mult *= 0.62
                sustained_future_days = max(sustained_future_days, wet_days_fwd)
                weather_reason = f"Sustained cool damp forecast ({avg_fwd_temp:.1f}°C) slows chilled turnover"

        # Non-weather demand factors: Holiday calendar, B2B retail promos, and Live News RSS signals
        if festival_active and fam in {
            "FESTIVE_BISCUITS",
            "BOTTLED_WATER",
            "DRY_RATIONS",
            "HOT_BEVERAGES",
            "COOKING_OILS_SPICES",
            "FROZEN_MEATS_SEAFOOD",
            "CHILLED_DAIRY",
        }:
            extra_mult *= 1.40
            sustained_future_days = max(sustained_future_days, 5)
            weather_reason = "Multi-day Holiday / Poya / Festive cycle (+5d)"

        if fam == "SCHOOL_STATIONERY" and regime_label != "TRANSIENT_1DAY_RAIN":
            # Detect Sri Lankan Back-to-School term windows (Dec/Jan & Aug/Sep) from forecast dates
            first_date = str(future_days[0].get("date", ""))
            month_num = int(first_date[5:7]) if len(first_date) >= 7 and first_date[5:7].isdigit() else 0
            if month_num in {12, 1, 8, 9}:
                extra_mult *= 1.48
                sustained_future_days = max(sustained_future_days, 7)
                weather_reason = "Sri Lankan Back-to-School term window — boost stationery & school bags"
            elif month_num in {5, 6, 7}:
                extra_mult *= 0.72
                weather_reason = "Mid-term quiet school cycle — trim stationery intake"

        if fam in promo_fam_set:
            extra_mult *= 1.45
            sustained_future_days = max(sustained_future_days, 7)
            weather_reason = "Scheduled 7-day B2B Supermarket Promo"

        if fam in news_fam_days and news_fam_days[fam] >= min_payback_days:
            extra_mult *= 1.28
            sustained_future_days = max(sustained_future_days, news_fam_days[fam])
            weather_reason = news_fam_reasons[fam]

        if fam in shock_fam_set and shock_confidence >= 0.50:
            if shock_direction == "UPWARD":
                extra_mult *= 1.0 + 0.40 * shock_confidence
                sustained_future_days = max(sustained_future_days, 6)
                weather_reason = f"Operational bulletin ({shock_confidence:.0%} signal)"
            elif shock_direction == "DOWNWARD":
                extra_mult *= max(0.55, 1.0 - 0.35 * shock_confidence)
                sustained_future_days = max(sustained_future_days, 5)
                weather_reason = f"Downward demand notice ({shock_confidence:.0%} signal)"

        q20_adj = round(q20_daily * extra_mult, 2)
        q50_adj = round(q50_daily * extra_mult, 2)
        q85_adj = round(max(q50_adj * 1.08, q85_daily * extra_mult), 2)
        surge_ratio = round(q50_adj / max(base_daily, 1.0), 2)

        spread_ratio = (q85_adj - q20_adj) / max(q50_adj, 1.0)
        model_conf = max(0.32, min(0.94, 0.90 - 0.45 * spread_ratio))
        if fam in shock_fam_set and shock_confidence > 0.0:
            calibrated_p = round(0.55 * model_conf + 0.45 * shock_confidence, 3)
        else:
            calibrated_p = round(model_conf, 3)

        relocation_eligible = (surge_ratio >= 1.20) and (sustained_future_days >= min_payback_days)

        results[fam] = {
            "family": fam,
            "baseline_daily_units": round(base_daily, 1),
            "q20_daily_units": q20_adj,
            "q50_daily_units": q50_adj,
            "q85_daily_units": q85_adj,
            "seven_day_total_q50": round(q50_adj * 7.0, 0),
            "seven_day_total_q85": round(q85_adj * 7.0, 0),
            "surge_ratio": surge_ratio,
            "confidence_p": calibrated_p,
            "sustained_future_days": sustained_future_days,
            "relocation_eligible": relocation_eligible,
            "driver_reason": weather_reason,
        }

    return results


def forecast_cold_start_sku(
    sku_record: dict[str, Any],
    horizon_analysis: dict[str, Any] | None = None,
    min_payback_days: int = 4,
) -> dict[str, Any]:
    """Single-period exponential blend fallback for cold-start/custom SKUs."""
    alpha = 0.35
    base = max(0.5, float(sku_record.get("base_daily_demand", 8.0)))
    raw_scanned_out = sku_record.get("scanned_out_today", 0)
    scanned_out = max(0.0, float(raw_scanned_out or 0.0))
    # Blend symmetrically when live scan telemetry exists rather than max() upward-only ratcheting
    if scanned_out > 0:
        ewma_base = (1.0 - alpha) * base + alpha * scanned_out
    else:
        ewma_base = base

    fam = str(sku_record.get("family", "")).upper()
    hz = horizon_analysis or {}
    wet_days = int(hz.get("forward_wet_days_count", 0))
    hot_days = int(hz.get("forward_hot_days_count", 0))
    avg_rain = float(hz.get("forward_rain_total_mm", 0.0)) / 13.0

    mult = 1.0
    reason = "Exponential Smoothing baseline (no prior ML history for this item)"
    if fam in {"RAIN_GEAR", "COLD_AND_FLU_OTC", "PACKAGING_AND_HARDWARE"}:
        if wet_days == 0 and avg_rain < 3.5:
            mult = 0.48 if fam == "RAIN_GEAR" else 0.70
            reason = "Algorithmic EWMA: Dry stretch ahead — reduce rain/seasonal intake"
        elif wet_days >= min_payback_days:
            mult = 1.45
            reason = f"Algorithmic EWMA: {wet_days} wet days ahead — boost monsoon buffer"
    elif fam in {"BOTTLED_WATER", "COLD_BEVERAGES", "COOLING_APPLIANCES", "SUN_AND_SKIN_CARE"}:
        if hot_days >= min_payback_days:
            mult = 1.42 if fam in {"COOLING_APPLIANCES", "SUN_AND_SKIN_CARE"} else 1.32
            reason = f"Algorithmic EWMA: {hot_days} hot days ahead — lift heat/cooling cover"
        elif wet_days >= min_payback_days and fam in {"COOLING_APPLIANCES", "SUN_AND_SKIN_CARE"}:
            mult = 0.55
            reason = "Algorithmic EWMA: Wet weather slows cooling/sun-care sales — cut intake"

    q50_daily = round(ewma_base * mult, 2)
    q85_daily = round(q50_daily * 1.22, 2)
    return {
        "q50_daily": q50_daily,
        "q85_daily": q85_daily,
        "multiplier": mult,
        "forecast_method": "ALGORITHMIC_EWMA",
        "driver_reason": reason,
    }
