"""
PaySense AI — Packaged FastAPI Server for Personal Income Classification (>50K vs <=50K USD/year)
Project: Nhóm 01 (Ngô Xuân Khoa — 20232893 & Nguyễn Kim Chi — 20232764)
Course: MI4064 — Khoa học dữ liệu ứng dụng (GVHD: TS. Trần Ngọc Thăng)

Architecture & Contract (P0 Separation):
  - Standard Income Classification (`predicted_label`): ALWAYS evaluated on unrounded model
    probability `p` against fixed threshold `CLASSIFICATION_THRESHOLD = 0.50` (`>50K` iff `p >= 0.50`).
  - Illustrative Marketing Campaign Extension (`campaign_decision` & `campaign_tier`):
    Evaluated independently against `campaign_threshold` (`0.50` when standard mode,
    or `BAYES_OPT_THRESH = 0.2917` from bundle when Bayes campaign mode is enabled).
    Toggling `profit_optimal_mode` NEVER alters `p`, `shap_top_factors`, `predicted_label`,
    or `label_counts` — only the campaign threshold, `selected` flag, action tier, and
    selected-subset simulated profit.

Endpoints:
  - GET  /                         -> PaySense AI — Personal Income Classification Portal
  - GET  /lab                      -> 15-Model Benchmark, Calibration & Holdout Lab
  - GET  /docs                     -> OpenAPI / Swagger interactive API docs
  - GET  /api/health               -> Health check & packaged model diagnostics
  - GET  /api/metrics              -> 15-model benchmark, CV, ablation, fairness, presets
  - GET  /api/random-test-case     -> Random real Holdout profile with ground truth
  - POST /api/predict              -> Live XGBoost + TreeSHAP + Standard Label + Campaign Decision
  - POST /api/predict-batch        -> Dirty CSV cleaning + Standard Label + Campaign Selection CSV
  - POST /api/predict-sample-batch -> One-click 50 dirty Census rows demo
  - GET  /api/sample-batch         -> Download sample dirty 50-row CSV
  - GET  /api/download-last-batch  -> Export latest classified CSV (with independent standard & campaign columns)
"""

from __future__ import annotations

import io
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from data_cleaning import (  # noqa: E402
    BLS_OCCUPATION_BENCHMARK,
    FEATURE_LABELS_VI,
    NUM_TO_EDUCATION,
    WB_GDP_INDEX,
    clean_salary_df,
    engineer_salary_features,
)

BUNDLE_PATH = ROOT / "outputs" / "models" / "champion_bundle.joblib"
META_PATH = ROOT / "outputs" / "reports" / "model_metadata.json"
SAMPLE_CSV_PATH = ROOT / "outputs" / "reports" / "sample_dirty_50.csv"
STATIC_DIR = ROOT / "app" / "static"
FIG_DIR = ROOT / "outputs" / "figures"

app = FastAPI(
    title="PaySense AI — Phân lớp Thu nhập Cá nhân (>50K vs ≤50K USD/năm)",
    description=(
        "API phân lớp thu nhập cá nhân nhị phân (>50K vs ≤50K USD/năm) huấn luyện trên dữ liệu "
        "US Census 1994 (Adult), kèm giải thích TreeSHAP (log-odds) và khối ứng dụng chiến dịch "
        "tiếp thị minh họa tách biệt hoàn toàn với nhãn phân lớp chuẩn t=0,50. "
        "Nhóm 01 (Ngô Xuân Khoa & Nguyễn Kim Chi) · MI4064."
    ),
    version="2.0.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
if FIG_DIR.exists():
    app.mount("/figures", StaticFiles(directory=str(FIG_DIR)), name="figures")

BUNDLE = joblib.load(BUNDLE_PATH)
METADATA = json.loads(META_PATH.read_text(encoding="utf-8"))
PIPELINE = BUNDLE["pipeline"]
PREPROCESSOR = PIPELINE.named_steps["pre"]
XGB_MODEL = PIPELINE.named_steps["clf"]
FEAT_NAMES_OUT = list(PREPROCESSOR.get_feature_names_out())
FULL_CAT = list(BUNDLE["full_cat"])

CLASSIFICATION_THRESHOLD = 0.50
BAYES_OPT_THRESH = float(BUNDLE["bayes_opt_threshold"])
CAMPAIGN_COST = float(BUNDLE["campaign_cost"])
CAMPAIGN_GROSS = float(BUNDLE["campaign_gross_margin"])
SHAP_EXPLAINER = shap.TreeExplainer(XGB_MODEL)

LAST_BATCH_CSV: bytes | None = None


class SalaryProfileInput(BaseModel):
    age: int = Field(42, ge=17, le=90, description="Độ tuổi cá nhân (17–90)")
    workclass: str = Field("Private", description="Khu vực làm việc theo phân loại Census")
    education_num: int = Field(14, ge=1, le=16, description="Mã bậc học vấn thứ tự 1–16 (không phải số năm đi học)")
    marital_status: str = Field("Married-civ-spouse", description="Tình trạng hôn nhân")
    occupation: str = Field("Exec-managerial", description="Nhóm nghề nghiệp theo phân loại Census")
    relationship: str = Field("Husband", description="Vai trò trong hộ gia đình")
    race: str = Field("White", description="Nhóm nhân khẩu học trong mẫu Census (thuộc tính nhạy cảm)")
    sex: str = Field("Male", description="Giới tính trong mẫu Census (thuộc tính nhạy cảm)")
    capital_gain: int = Field(0, ge=0, le=99999, description="Lãi đầu tư tài sản khai báo trong năm (USD)")
    capital_loss: int = Field(0, ge=0, le=5000, description="Lỗ đầu tư tài sản khai báo trong năm (USD)")
    hours_per_week: int = Field(45, ge=1, le=99, description="Số giờ làm việc trung bình mỗi tuần")
    native_country: str = Field(
        "United-States",
        description="Quốc gia gốc của cá nhân trong khảo sát Mỹ (không thay đổi thị trường áp dụng của mô hình)",
    )
    profit_optimal_mode: bool = Field(
        False,
        description=(
            "Công tắc của phần ứng dụng chiến dịch minh họa: khi bật sẽ hạ ngưỡng chọn tiếp cận "
            "xuống ngưỡng Bayes trong bundle (0,2917). KHÔNG làm thay đổi xác suất p, SHAP hay nhãn thu nhập chuẩn t=0,50."
        ),
    )


def build_raw_row(inp: SalaryProfileInput) -> pd.DataFrame:
    return pd.DataFrame([{
        "age": inp.age,
        "workclass": inp.workclass,
        "education": NUM_TO_EDUCATION.get(inp.education_num, "Bachelors"),
        "education-num": inp.education_num,
        "marital-status": inp.marital_status,
        "occupation": inp.occupation,
        "relationship": inp.relationship,
        "race": inp.race,
        "sex": inp.sex,
        "capital-gain": inp.capital_gain,
        "capital-loss": inp.capital_loss,
        "hours-per-week": inp.hours_per_week,
        "native-country": inp.native_country,
    }])


def classify_income_standard(prob_high: float) -> str:
    """Standard binary income class evaluated on unrounded p at fixed t = 0.50."""
    return ">50K" if float(prob_high) >= CLASSIFICATION_THRESHOLD else "<=50K"


def evaluate_campaign_decision(prob_high: float, profit_optimal: bool) -> dict[str, Any]:
    """
    Illustrative marketing campaign selection rule, strictly decoupled from standard t=0.50 class.
    Uses unrounded `prob_high` for both threshold comparison and expected profit calculation.
    """
    p = float(prob_high)
    campaign_threshold = BAYES_OPT_THRESH if profit_optimal else CLASSIFICATION_THRESHOLD
    selected = bool(p >= campaign_threshold)
    expected_profit_if_contacted = round(p * CAMPAIGN_GROSS - CAMPAIGN_COST, 2)
    return {
        "selected": selected,
        "threshold": campaign_threshold,
        "mode": "bayes" if profit_optimal else "standard",
        "expected_profit_if_contacted_usd": expected_profit_if_contacted,
        "assumptions": {
            "expected_gross_if_high_usd": CAMPAIGN_GROSS,
            "expected_gross_if_low_usd": 0.0,
            "contact_cost_usd": CAMPAIGN_COST,
            "break_even_threshold": BAYES_OPT_THRESH,
            "note": (
                "Giả định minh họa: lợi ích trước chi phí kỳ vọng điều kiện Y=1 (>50K) là $120, "
                "điều kiện Y=0 (≤50K) là $0, chi phí tiếp cận $35/hồ sơ. "
                "Xác suất P(>50K) không phải xác suất mua hàng và đây không phải lợi nhuận thực đo."
            ),
        },
    }


def determine_campaign_tier(prob_high: float, profit_optimal: bool) -> dict[str, Any]:
    """
    Illustrative 4-tier marketing action grouping (NOT 4 income classes trained by the model).
    Kept for frontend/API compatibility; `threshold_used` strictly means `campaign_threshold`.
    """
    p = float(prob_high)
    decision = evaluate_campaign_decision(p, profit_optimal)
    campaign_threshold = decision["threshold"]
    expected_profit_usd = decision["expected_profit_if_contacted_usd"]
    selected = decision["selected"]

    if p >= max(0.60, campaign_threshold):
        return {
            "tier_code": "AFFLUENT",
            "tier_title": "Nhóm hành động minh họa: Ưu tiên tiếp cận cao (AFFLUENT)",
            "tier_action": (
                "Hồ sơ được chọn tiếp cận trong kịch bản chiến dịch minh họa do P(>50K) ≥ 60% "
                "(lợi ích kỳ vọng mô phỏng dương theo giả định $120 khi Y=1, $0 khi Y=0 và chi phí $35)."
            ),
            "selected": selected,
            "expected_profit_usd": expected_profit_usd,
            "threshold_used": campaign_threshold,
            "campaign_threshold": campaign_threshold,
            "is_illustrative_action_group": True,
            "recommended_channel": "Liên hệ ưu tiên 1-1 (minh họa)",
            "product_package": "Nhóm tiếp cận ưu tiên cao (minh họa)",
        }
    if p >= campaign_threshold:
        return {
            "tier_code": "TARGET",
            "tier_title": "Nhóm hành động minh họa: Chọn tiếp cận mục tiêu (TARGET)",
            "tier_action": (
                f"Xác suất vượt ngưỡng chiến dịch đang chọn ({campaign_threshold * 100:.2f}%) với lợi ích "
                f"kỳ vọng mô phỏng {expected_profit_usd:+.2f} USD nếu tiếp cận. "
                "Lưu ý: đây là quyết định chiến dịch minh họa, độc lập với nhãn thu nhập chuẩn t=0,50."
            ),
            "selected": selected,
            "expected_profit_usd": expected_profit_usd,
            "threshold_used": campaign_threshold,
            "campaign_threshold": campaign_threshold,
            "is_illustrative_action_group": True,
            "recommended_channel": "Liên hệ đa kênh / Telesales (minh họa)",
            "product_package": "Nhóm tiếp cận mục tiêu (minh họa)",
        }
    if p >= BAYES_OPT_THRESH and not profit_optimal:
        return {
            "tier_code": "NURTURE",
            "tier_title": "Vùng ranh giới chiến dịch — Chưa chọn ở ngưỡng 50% (NURTURE)",
            "tier_action": (
                f"Xác suất vượt mốc hòa vốn mô phỏng Bayes ({BAYES_OPT_THRESH * 100:.2f}%) với lợi ích kỳ vọng "
                f"{expected_profit_usd:+.2f} USD nếu tiếp cận, nhưng chưa đạt ngưỡng chiến dịch 50,0% đang bật. "
                "Bật công tắc Bayes để chọn tiếp cận hồ sơ này mà không thay đổi nhãn thu nhập chuẩn t=0,50."
            ),
            "selected": selected,
            "expected_profit_usd": expected_profit_usd,
            "threshold_used": campaign_threshold,
            "campaign_threshold": campaign_threshold,
            "is_illustrative_action_group": True,
            "recommended_channel": "Chưa chọn gọi ở 50% (cân nhắc Bayes)",
            "product_package": "Nhóm theo dõi ranh giới (minh họa)",
        }
    if p >= 0.18:
        return {
            "tier_code": "NURTURE",
            "tier_title": "Nhóm hành động minh họa: Theo dõi chi phí thấp (NURTURE)",
            "tier_action": (
                f"Xác suất dưới mốc hòa vốn mô phỏng ({BAYES_OPT_THRESH * 100:.2f}%); lợi ích kỳ vọng nếu chi "
                "$35 tiếp cận trực tiếp là âm, nên kịch bản minh họa không chọn tiếp cận trực tiếp."
            ),
            "selected": selected,
            "expected_profit_usd": expected_profit_usd,
            "threshold_used": campaign_threshold,
            "campaign_threshold": campaign_threshold,
            "is_illustrative_action_group": True,
            "recommended_channel": "Kênh tự động chi phí thấp (minh họa)",
            "product_package": "Nhóm theo dõi chi phí thấp (minh họa)",
        }
    return {
        "tier_code": "MASS",
        "tier_title": "Nhóm hành động minh họa: Không chọn tiếp cận trực tiếp (MASS)",
        "tier_action": (
            "Xác suất P(>50K) rất thấp so với mốc hòa vốn mô phỏng; kịch bản chiến dịch không phân bổ "
            "chi phí tiếp cận $35 cho hồ sơ này."
        ),
        "selected": selected,
        "expected_profit_usd": expected_profit_usd,
        "threshold_used": campaign_threshold,
        "campaign_threshold": campaign_threshold,
        "is_illustrative_action_group": True,
        "recommended_channel": "Không gọi trực tiếp (tự phục vụ số)",
        "product_package": "Nhóm phổ thông (minh họa)",
    }


def build_profile_interpretations(inp: SalaryProfileInput, prob_high: float) -> list[str]:
    """Observational profile interpretations from US Census 1994 patterns (strictly non-causal)."""
    notes: list[str] = []
    if inp.education_num < 13:
        notes.append(
            "Quan sát mẫu Census 1994: nhóm có mã bậc học từ Đại học trở lên (mã ≥ 13) có tỷ lệ >50K "
            "cao khoảng 3 lần nhóm dưới Đại học (quan hệ tương quan thống kê, không chứng minh tác động nhân quả)."
        )
    else:
        notes.append(
            f"Hồ sơ có mã bậc học {inp.education_num}/16 (từ Đại học trở lên), thuộc nhóm có tỷ lệ quan sát >50K cao trong mẫu Census 1994."
        )
    if inp.occupation not in ("Exec-managerial", "Prof-specialty", "Tech-support", "Protective-serv"):
        notes.append(
            f"Nhóm nghề '{inp.occupation}' có chỉ số tham chiếu nghề thấp hơn nhóm quản lý/chuyên môn sâu trong bảng tra cứu tĩnh của mô hình."
        )
    if inp.hours_per_week < 40:
        notes.append(
            f"Trong mẫu Census 1994, nhóm làm việc toàn thời gian (40–45 giờ/tuần) có tỷ lệ quan sát >50K cao hơn mức {inp.hours_per_week} giờ/tuần."
        )
    elif inp.hours_per_week > 40:
        notes.append(
            f"Mức {inp.hours_per_week} giờ/tuần nằm trong vùng làm việc cường độ cao (>40 giờ/tuần), tương ứng tỷ lệ >50K cao hơn trung bình mẫu."
        )
    if inp.capital_gain == 0:
        notes.append(
            "Hồ sơ không ghi nhận lãi đầu tư vốn (Capital Gain = 0); trong mẫu Census, 8,3% hồ sơ có Capital Gain > 0 đạt tỷ lệ quan sát >50K cao hơn rõ rệt (tín hiệu tương quan mạnh, không phải lời khuyên đầu tư)."
        )
    else:
        notes.append(
            f"Hồ sơ ghi nhận Capital Gain = ${inp.capital_gain:,}; trong mẫu Census 1994 đây là đặc trưng có tương quan rất mạnh với lớp >50K."
        )
    if prob_high >= CLASSIFICATION_THRESHOLD:
        notes.append(
            "Kết quả phân lớp chuẩn (t = 0,50) xếp hồ sơ vào nhóm >50K USD/năm theo dữ liệu khảo sát Mỹ 1994 — không dự đoán số tiền lương cụ thể."
        )
    else:
        notes.append(
            "Kết quả phân lớp chuẩn (t = 0,50) xếp hồ sơ vào nhóm ≤50K USD/năm; nếu dùng cho chiến dịch tiếp thị minh họa, quyết định chọn tiếp cận được tách riêng theo ngưỡng chiến dịch."
        )
    return notes[:4]


def compute_local_shap(X_feat: pd.DataFrame) -> list[dict[str, Any]]:
    X_enc = PREPROCESSOR.transform(X_feat)
    sv = SHAP_EXPLAINER.shap_values(X_enc)
    if isinstance(sv, list):
        sv_row = np.asarray(sv[-1])[0]
    else:
        sv_arr = np.asarray(sv)
        sv_row = sv_arr[0] if sv_arr.ndim == 2 else sv_arr[0, :, -1]

    grouped: dict[str, float] = {}
    for fn, val in zip(FEAT_NAMES_OUT, sv_row):
        clean_fn = fn.replace("num__", "").replace("cat__", "")
        base = clean_fn
        for c in FULL_CAT:
            if clean_fn.startswith(c + "_"):
                base = c
                break
        grouped[base] = grouped.get(base, 0.0) + float(val)

    ranked = sorted(grouped.items(), key=lambda kv: abs(kv[1]), reverse=True)[:8]
    out = []
    for feat, val in ranked:
        raw_val = X_feat.iloc[0].get(feat, "")
        if isinstance(raw_val, (float, np.floating)):
            raw_val = round(float(raw_val), 2)
        elif isinstance(raw_val, (int, np.integer)):
            raw_val = int(raw_val)
        out.append({
            "feature": feat,
            "label_vi": FEATURE_LABELS_VI.get(feat, feat),
            "feature_value": raw_val,
            "shap_value": round(float(val), 4),
        })
    return out


@app.get("/")
def serve_portal() -> FileResponse:
    return FileResponse(STATIC_DIR / "portal.html")


@app.get("/lab")
def serve_lab() -> FileResponse:
    return FileResponse(STATIC_DIR / "lab.html")


@app.get("/favicon.ico")
def favicon() -> Response:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="14" fill="#0F4C3A"/>'
        '<path d="M16 44L26 26L36 34L48 18" fill="none" stroke="#B58328" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="48" cy="18" r="4.5" fill="#99D3BA"/>'
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": "PaySense AI — Phân lớp thu nhập cá nhân (>50K vs <=50K)",
        "model_version": BUNDLE["model_version"],
        "num_features_out": len(FEAT_NAMES_OUT),
        "classification_threshold": CLASSIFICATION_THRESHOLD,
        "bayes_opt_threshold": BAYES_OPT_THRESH,
    }


@app.get("/api/metrics")
def get_metrics() -> JSONResponse:
    return JSONResponse(content=METADATA)


@app.get("/api/random-test-case")
def random_test_case(label: str = Query("ALL", description="ALL, >50K, or <=50K")) -> dict[str, Any]:
    pool = METADATA.get("holdout_pool", [])
    if label in (">50K", "<=50K"):
        filtered = [x for x in pool if x["actual_label"] == label]
        if filtered:
            pool = filtered
    return random.choice(pool)


@app.post(
    "/api/predict",
    summary="Phân lớp thu nhập cá nhân (>50K vs <=50K) + TreeSHAP + Quyết định chiến dịch tách biệt",
)
def predict_single(inp: SalaryProfileInput) -> dict[str, Any]:
    t0 = time.perf_counter()
    raw_df = build_raw_row(inp)
    clean_df, _ = clean_salary_df(raw_df, drop_duplicates=False)
    X_feat = engineer_salary_features(clean_df)

    X_enc = PREPROCESSOR.transform(X_feat)
    prob_high = float(XGB_MODEL.predict_proba(X_enc)[0, 1])
    prob_low = round(1.0 - prob_high, 4)

    # P0 STRICT SEPARATION:
    # 1. Standard income classification ALWAYS uses unrounded prob_high >= 0.50
    predicted_label = classify_income_standard(prob_high)
    # 2. Illustrative campaign decision uses campaign_threshold (0.50 or BAYES_OPT_THRESH)
    campaign_decision = evaluate_campaign_decision(prob_high, inp.profit_optimal_mode)
    tier_info = determine_campaign_tier(prob_high, inp.profit_optimal_mode)

    shap_factors = compute_local_shap(X_feat)
    interpretations = build_profile_interpretations(inp, prob_high)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    occ_ref = BLS_OCCUPATION_BENCHMARK.get(inp.occupation, BLS_OCCUPATION_BENCHMARK["Unknown"])
    wb_gdp = WB_GDP_INDEX.get(inp.native_country, 0.25)
    age_edu_comp = int(X_feat.iloc[0]["est_work_experience"])

    return {
        "predicted_label": predicted_label,
        "classification_threshold": CLASSIFICATION_THRESHOLD,
        "probabilities": {"high_50k": round(prob_high, 4), "low_50k": prob_low},
        "probability_raw": prob_high,
        "income_score_0_100": round(prob_high * 100.0, 1),
        "campaign_decision": campaign_decision,
        "decision_mode": (
            f"Nhãn chuẩn t=0,50 · Chiến dịch Bayes (t_campaign={BAYES_OPT_THRESH})"
            if inp.profit_optimal_mode
            else "Nhãn chuẩn t=0,50 · Chiến dịch chuẩn (t_campaign=0,50)"
        ),
        "campaign_tier": tier_info,
        "career_indicators": {
            "education_label": NUM_TO_EDUCATION.get(inp.education_num, "Bachelors"),
            "age_edu_composite": age_edu_comp,
            "est_work_experience": age_edu_comp,  # legacy alias — UI must NOT display with "năm" unit
            "occ_ref_median_usd": int(occ_ref["bls_median_usd"]),
            "occ_ref_ratio_50k": round(occ_ref["bls_median_usd"] / 50000.0, 2),
            "bls_median_usd": int(occ_ref["bls_median_usd"]),  # legacy alias
            "bls_ratio_50k": round(occ_ref["bls_median_usd"] / 50000.0, 2),  # legacy alias
            "wb_gdp_index": round(wb_gdp, 2),
            "net_capital_usd": int(inp.capital_gain - inp.capital_loss),
        },
        "shap_top_factors": shap_factors,
        "profile_interpretations": interpretations,
        "recommendations": interpretations,  # legacy alias
        "latency_ms": latency_ms,
        "model_version": BUNDLE["model_version"],
    }


def _run_batch_df(raw_df: pd.DataFrame, profit_optimal_mode: bool) -> dict[str, Any]:
    global LAST_BATCH_CSV
    t0 = time.perf_counter()

    # Validate minimum required schema cleanly (HTTP 400, never 500!)
    stripped_cols = {str(c).strip() for c in raw_df.columns}
    must_have = {"age", "occupation", "hours-per-week"}
    missing = sorted(must_have - stripped_cols)
    if missing:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Tệp CSV thiếu cột bắt buộc: {', '.join(missing)}. "
                "Cần có các cột dữ liệu Census Salary chuẩn (age, workclass, education-num, marital-status, occupation, hours-per-week...)."
            ),
        )

    clean_df, audit = clean_salary_df(raw_df, drop_duplicates=False)
    X_feat = engineer_salary_features(clean_df)
    probs = XGB_MODEL.predict_proba(PREPROCESSOR.transform(X_feat))[:, 1].astype(float)

    # P0 STRICT SEPARATION ON UNROUNDED PROBABILITIES:
    # 1. Standard classification labels ALWAYS use t = 0.50
    preds_std = np.where(probs >= CLASSIFICATION_THRESHOLD, ">50K", "<=50K")

    # 2. Campaign selection uses campaign_threshold (0.50 or BAYES_OPT_THRESH)
    campaign_threshold = BAYES_OPT_THRESH if profit_optimal_mode else CLASSIFICATION_THRESHOLD
    selected_mask = probs >= campaign_threshold
    expected_profit_per_row = np.round(probs * CAMPAIGN_GROSS - CAMPAIGN_COST, 2)

    tier_objs = [determine_campaign_tier(float(p), profit_optimal_mode) for p in probs]
    tiers = [t["tier_code"] for t in tier_objs]
    channels = [t["recommended_channel"] for t in tier_objs]

    # Simulated campaign economics strictly on selected rows using unrounded probs
    n_selected = int(selected_mask.sum())
    expected_cost = round(n_selected * CAMPAIGN_COST, 2)
    expected_gross = float(probs[selected_mask].sum() * CAMPAIGN_GROSS)
    expected_net_profit = round(expected_gross - n_selected * CAMPAIGN_COST, 2)
    mass_net_profit = round(float(probs.sum() * CAMPAIGN_GROSS - len(probs) * CAMPAIGN_COST), 2)
    profit_uplift = round(expected_net_profit - mass_net_profit, 2)

    out_df = pd.DataFrame({
        "Row_ID": np.arange(1, len(clean_df) + 1),
        "Age": clean_df["age"].astype(int),
        "Education": clean_df["education"].astype(str),
        "Workclass_Cleaned": clean_df["workclass"].astype(str),
        "Occupation_Cleaned": clean_df["occupation"].astype(str),
        "Marital_Status": clean_df["marital-status"].astype(str),
        "Hours_Per_Week": clean_df["hours-per-week"].astype(int),
        "Capital_Gain": clean_df["capital-gain"].astype(int),
        "Prob_Over_50K": np.round(probs, 4),
        "Predicted_Salary": preds_std,
        "Classification_Threshold": CLASSIFICATION_THRESHOLD,
        "Selected_For_Campaign": selected_mask.astype(bool),
        "Campaign_Threshold": campaign_threshold,
        "Expected_Profit_If_Contacted_USD": expected_profit_per_row,
        "Campaign_Tier": tiers,
        "Recommended_Channel": channels,
    })

    buf = io.StringIO()
    out_df.to_csv(buf, index=False, encoding="utf-8-sig")
    LAST_BATCH_CSV = buf.getvalue().encode("utf-8-sig")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    tier_counts = {
        "AFFLUENT": int(sum(1 for t in tiers if t == "AFFLUENT")),
        "TARGET": int(sum(1 for t in tiers if t == "TARGET")),
        "NURTURE": int(sum(1 for t in tiers if t == "NURTURE")),
        "MASS": int(sum(1 for t in tiers if t == "MASS")),
    }
    label_counts = {
        ">50K": int(np.sum(preds_std == ">50K")),
        "<=50K": int(np.sum(preds_std == "<=50K")),
    }
    return {
        "total_rows": int(len(clean_df)),
        "elapsed_ms": elapsed_ms,
        "ms_per_row": round(elapsed_ms / max(len(clean_df), 1), 2),
        "classification_threshold": CLASSIFICATION_THRESHOLD,
        "campaign_threshold": campaign_threshold,
        "threshold_used": campaign_threshold,  # legacy alias — explicitly campaign threshold
        "decision_mode": (
            f"Nhãn chuẩn t=0,50 · Chiến dịch Bayes (t_campaign={BAYES_OPT_THRESH})"
            if profit_optimal_mode
            else "Nhãn chuẩn t=0,50 · Chiến dịch chuẩn (t_campaign=0,50)"
        ),
        "dirty_audit": audit,
        "label_counts": label_counts,
        "campaign_decision_summary": {
            "mode": "bayes" if profit_optimal_mode else "standard",
            "campaign_threshold": campaign_threshold,
            "selected_count": n_selected,
            "not_selected_count": int(len(probs) - n_selected),
            "total_contact_cost_usd": expected_cost,
            "expected_net_profit_usd": expected_net_profit,
            "mass_contact_net_profit_usd": mass_net_profit,
            "profit_diff_vs_mass_usd": profit_uplift,
        },
        "tier_counts": tier_counts,
        "campaign_roi": {
            "contacted_leads": n_selected,
            "campaign_cost_usd": expected_cost,
            "expected_net_profit_usd": expected_net_profit,
            "mass_marketing_net_usd": mass_net_profit,
            "profit_uplift_usd": profit_uplift,
        },
        "preview": out_df.head(50).to_dict(orient="records"),
    }


@app.post(
    "/api/predict-batch",
    summary="Phân lớp thu nhập hàng loạt từ CSV (nhãn chuẩn t=0,50 tách biệt với chọn tiếp cận)",
)
async def predict_batch(
    file: UploadFile = File(...),
    profit_optimal_mode: bool = Query(
        False,
        description="Áp dụng ngưỡng Bayes cho cột Selected_For_Campaign (không thay đổi Predicted_Salary t=0,50)",
    ),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không đọc được tệp CSV: {exc}")
    return _run_batch_df(df, profit_optimal_mode)


@app.post(
    "/api/predict-sample-batch",
    summary="Chạy thử 50 hồ sơ Census bẩn mẫu (nhãn chuẩn t=0,50 + quyết định chiến dịch tách biệt)",
)
def predict_sample_batch(profit_optimal_mode: bool = Query(False)) -> dict[str, Any]:
    if not SAMPLE_CSV_PATH.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp mẫu 50 hồ sơ.")
    df = pd.read_csv(SAMPLE_CSV_PATH)
    return _run_batch_df(df, profit_optimal_mode)


@app.get("/api/sample-batch")
def download_sample_batch() -> FileResponse:
    return FileResponse(SAMPLE_CSV_PATH, media_type="text/csv", filename="paysense_sample_dirty_50.csv")


@app.get("/api/download-last-batch")
def download_last_batch() -> StreamingResponse:
    if LAST_BATCH_CSV is None:
        raise HTTPException(status_code=404, detail="Chưa có kết quả chấm lô nào để tải.")
    return StreamingResponse(
        io.BytesIO(LAST_BATCH_CSV),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=paysense_income_classification_batch.csv"},
    )
