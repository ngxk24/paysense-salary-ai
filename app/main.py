"""
PaySense AI — Packaged FastAPI Production Server for Salary Prediction (>50K vs <=50K)
Project: Nhóm 01 (Ngô Xuân Khoa — 20232893 & Nguyễn Kim Chi — 20232764)
Course: MI4064 — Khoa học dữ liệu ứng dụng (GVHD: TS. Trần Ngọc Thăng)

Endpoints:
  - GET  /                         -> PaySense AI Wealth & Income Targeting Portal
  - GET  /lab                      -> 15-Model Benchmark, Fairness & Holdout Lab
  - GET  /docs                     -> OpenAPI / Swagger interactive API docs
  - GET  /api/health               -> Health check & packaged model diagnostics
  - GET  /api/metrics              -> 15-model benchmark, CV, ablation, fairness, presets
  - GET  /api/random-test-case     -> Random real Holdout profile with ground truth
  - POST /api/predict              -> Live XGBoost + TreeSHAP + Profit-Optimal Threshold
  - POST /api/predict-batch        -> Dirty CSV auto-cleaning + Campaign ROI batch scoring
  - POST /api/predict-sample-batch -> One-click 50 dirty Census rows campaign demo
  - GET  /api/sample-batch         -> Download sample dirty 50-row CSV
  - GET  /api/download-last-batch  -> Export latest scored campaign CSV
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
    title="PaySense AI — Salary Prediction & Wealth Targeting API",
    description="Hệ thống Phân lớp Thu nhập (>50K vs <=50K USD/năm) — Nhóm 01 (Ngô Xuân Khoa & Nguyễn Kim Chi) · MI4064",
    version="1.0.0",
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
BAYES_OPT_THRESH = float(BUNDLE["bayes_opt_threshold"])
CAMPAIGN_COST = float(BUNDLE["campaign_cost"])
CAMPAIGN_GROSS = float(BUNDLE["campaign_gross_margin"])
SHAP_EXPLAINER = shap.TreeExplainer(XGB_MODEL)

LAST_BATCH_CSV: bytes | None = None


class SalaryProfileInput(BaseModel):
    age: int = Field(42, ge=17, le=90)
    workclass: str = Field("Private")
    education_num: int = Field(14, ge=1, le=16)
    marital_status: str = Field("Married-civ-spouse")
    occupation: str = Field("Exec-managerial")
    relationship: str = Field("Husband")
    race: str = Field("White")
    sex: str = Field("Male")
    capital_gain: int = Field(0, ge=0, le=99999)
    capital_loss: int = Field(0, ge=0, le=5000)
    hours_per_week: int = Field(45, ge=1, le=99)
    native_country: str = Field("United-States")
    profit_optimal_mode: bool = Field(False, description="Bật ngưỡng tối ưu lợi nhuận Bayes t*=0.2917")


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


def determine_campaign_tier(prob_high: float, profit_optimal: bool) -> dict[str, Any]:
    threshold = BAYES_OPT_THRESH if profit_optimal else 0.50
    expected_roi_usd = round(prob_high * CAMPAIGN_GROSS - CAMPAIGN_COST, 1)

    if prob_high >= max(0.60, threshold):
        return {
            "tier_code": "AFFLUENT",
            "tier_title": "Nhóm Ưu tiên Cao — Tư vấn Tài sản 1-1 (Affluent)",
            "tier_action": "Xác suất >50K rất cao; phân bổ Chuyên viên Wealth Advisor liên hệ trực tiếp (lợi nhuận mô phỏng kỳ vọng dương theo giả định biên $120 / chi phí $35).",
            "expected_profit_usd": expected_roi_usd,
            "threshold_used": threshold,
            "recommended_channel": "Tư vấn Chuyên viên 1-1",
            "product_package": "Gói Wealth Advisory & Đầu tư Cao cấp",
        }
    if prob_high >= threshold:
        return {
            "tier_code": "TARGET",
            "tier_title": "Nhóm Đạt ngưỡng Chiến dịch — Chăm sóc Mục tiêu",
            "tier_action": "Vượt ngưỡng quyết định đang chọn với lợi nhuận mô phỏng kỳ vọng dương; triển khai ưu đãi bán chéo đa kênh & gọi xác nhận nhu cầu.",
            "expected_profit_usd": expected_roi_usd,
            "threshold_used": threshold,
            "recommended_channel": "Telesales Ưu tiên + Email cá nhân hóa",
            "product_package": "Gói Tích lũy Linh hoạt & Thẻ Ưu đãi",
        }
    if prob_high >= BAYES_OPT_THRESH and not profit_optimal:
        return {
            "tier_code": "NURTURE",
            "tier_title": "Vùng Ranh giới — Vượt hòa vốn Bayes, dưới ngưỡng chặt 50%",
            "tier_action": (
                f"Xác suất đã vượt điểm hòa vốn Bayes (29,2%) với lãi mô phỏng kỳ vọng +${expected_roi_usd:.1f}/KH, "
                "nhưng chưa đạt ngưỡng chặt 50% đang chọn. Bật công tắc Bayes (t*=0,29) để mở rộng tiếp cận nhóm TARGET."
            ),
            "expected_profit_usd": expected_roi_usd,
            "threshold_used": threshold,
            "recommended_channel": "Cân nhắc bật Bayes t*=0,29 / Digital",
            "product_package": "Gói Tích lũy & Nuôi dưỡng Tiềm năng",
        }
    if prob_high >= 0.18:
        return {
            "tier_code": "NURTURE",
            "tier_title": "Nhóm Tiềm năng Trung gian — Nuôi dưỡng Tự động",
            "tier_action": "Chưa đạt điểm hòa vốn Bayes (29,2%) để gọi tư vấn 1-1; ưu tiên nuôi dưỡng tự động qua App/Email chi phí thấp.",
            "expected_profit_usd": expected_roi_usd,
            "threshold_used": threshold,
            "recommended_channel": "Digital Marketing Tự động (Chi phí thấp)",
            "product_package": "Gói Tiết kiệm Định kỳ & Tích sản",
        }
    return {
        "tier_code": "MASS",
        "tier_title": "Nhóm Phổ thông — Không chi ngân sách tư vấn 1-1",
        "tier_action": "Xác suất >50K rất thấp; phục vụ bằng sản phẩm bán lẻ tự phục vụ trên ứng dụng để bảo toàn ngân sách tiếp thị.",
        "expected_profit_usd": expected_roi_usd,
        "threshold_used": threshold,
        "recommended_channel": "Tự phục vụ trên Ứng dụng số",
        "product_package": "Tài khoản & Tiện ích Phổ thông",
    }


def build_recommendations(inp: SalaryProfileInput, prob_high: float) -> list[str]:
    recs: list[str] = []
    if inp.education_num < 13:
        recs.append("Ghi nhận từ mẫu Census: nhóm có bậc học Đại học trở lên (mã ≥ 13) có tỷ lệ >50K cao gấp ~3 lần nhóm dưới Đại học (tương quan quan sát, không hàm ý nhân quả cho từng cá nhân).")
    if inp.occupation not in ("Exec-managerial", "Prof-specialty", "Tech-support", "Protective-serv"):
        recs.append(f"Nhóm nghề hiện tại ({inp.occupation}) có chỉ số lương tham chiếu BLS thấp hơn nhóm chuyên môn sâu/quản lý; có thể thử kịch bản nghề nghiệp ở tab Mô phỏng.")
    if inp.hours_per_week < 40:
        recs.append(f"Trong tập mẫu Census, nhóm làm việc toàn thời gian (40–45h/tuần) có tỷ lệ quan sát >50K cao hơn đáng kể nhóm bán thời gian ({inp.hours_per_week}h/tuần).")
    if inp.capital_gain == 0:
        recs.append("Trong mẫu dữ liệu, nhóm có phát sinh lãi đầu tư (Capital Gain > 0) gắn liền với tỷ lệ quan sát >50K cao gấp ~3 lần (tín hiệu tương quan mạnh của mô hình).")
    if prob_high >= 0.60:
        recs.append("Hồ sơ có xác suất dự báo vượt $50K rất cao — ưu tiên phân bổ chuyên viên Wealth Advisor thẩm định nhu cầu thực tế trước khi chào gói sản phẩm.")
    if not recs:
        recs.append("Hồ sơ cân bằng ở nhiều trụ cột quan sát; kết hợp thêm trao đổi nhu cầu thực tế của chuyên viên trước khi tư vấn sản phẩm.")
    return recs[:4]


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
        "app": "PaySense AI — Salary Prediction",
        "model_version": BUNDLE["model_version"],
        "num_features_out": len(FEAT_NAMES_OUT),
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


@app.post("/api/predict")
def predict_single(inp: SalaryProfileInput) -> dict[str, Any]:
    t0 = time.perf_counter()
    raw_df = build_raw_row(inp)
    clean_df, _ = clean_salary_df(raw_df, drop_duplicates=False)
    X_feat = engineer_salary_features(clean_df)

    X_enc = PREPROCESSOR.transform(X_feat)
    prob_high = float(XGB_MODEL.predict_proba(X_enc)[0, 1])
    prob_low = round(1.0 - prob_high, 4)
    threshold = BAYES_OPT_THRESH if inp.profit_optimal_mode else 0.50
    predicted_label = ">50K" if prob_high >= threshold else "<=50K"

    shap_factors = compute_local_shap(X_feat)
    tier_info = determine_campaign_tier(prob_high, inp.profit_optimal_mode)
    recs = build_recommendations(inp, prob_high)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    bls_info = BLS_OCCUPATION_BENCHMARK.get(inp.occupation, BLS_OCCUPATION_BENCHMARK["Unknown"])
    wb_gdp = WB_GDP_INDEX.get(inp.native_country, 0.25)

    return {
        "predicted_label": predicted_label,
        "decision_mode": "Tối ưu Lợi nhuận Bayes (t*=0,29)" if inp.profit_optimal_mode else "Chuẩn phân lớp (t=0,50)",
        "probabilities": {"high_50k": round(prob_high, 4), "low_50k": prob_low},
        "income_score_0_100": round(prob_high * 100.0, 1),
        "campaign_tier": tier_info,
        "career_indicators": {
            "education_label": NUM_TO_EDUCATION.get(inp.education_num, "Bachelors"),
            "est_work_experience": int(X_feat.iloc[0]["est_work_experience"]),
            "bls_median_usd": int(bls_info["bls_median_usd"]),
            "bls_ratio_50k": round(bls_info["bls_median_usd"] / 50000.0, 2),
            "wb_gdp_index": round(wb_gdp, 2),
            "net_capital_usd": int(inp.capital_gain - inp.capital_loss),
        },
        "shap_top_factors": shap_factors,
        "recommendations": recs,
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
            detail=f"Tệp CSV thiếu cột bắt buộc: {', '.join(missing)}. Cần có các cột dữ liệu Census Salary chuẩn (age, workclass, education-num, marital-status, occupation, hours-per-week...).",
        )

    clean_df, audit = clean_salary_df(raw_df, drop_duplicates=False)
    X_feat = engineer_salary_features(clean_df)
    probs = XGB_MODEL.predict_proba(PREPROCESSOR.transform(X_feat))[:, 1]
    threshold = BAYES_OPT_THRESH if profit_optimal_mode else 0.50
    preds = np.where(probs >= threshold, ">50K", "<=50K")

    tiers = [determine_campaign_tier(float(p), profit_optimal_mode)["tier_code"] for p in probs]
    channels = [determine_campaign_tier(float(p), profit_optimal_mode)["recommended_channel"] for p in probs]

    # Campaign economics on the scored batch
    contacted_mask = probs >= threshold
    n_contacted = int(contacted_mask.sum())
    expected_cost = round(n_contacted * CAMPAIGN_COST, 1)
    expected_gross = round(float(probs[contacted_mask].sum() * CAMPAIGN_GROSS), 1)
    expected_net_profit = round(expected_gross - expected_cost, 1)
    mass_net_profit = round(float(probs.sum() * CAMPAIGN_GROSS - len(probs) * CAMPAIGN_COST), 1)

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
        "Predicted_Salary": preds,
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
    return {
        "total_rows": int(len(clean_df)),
        "elapsed_ms": elapsed_ms,
        "ms_per_row": round(elapsed_ms / max(len(clean_df), 1), 2),
        "decision_mode": "Tối ưu Lợi nhuận Bayes" if profit_optimal_mode else "Chuẩn phân lớp (0,50)",
        "threshold_used": threshold,
        "dirty_audit": audit,
        "label_counts": {">50K": int(np.sum(preds == ">50K")), "<=50K": int(np.sum(preds == "<=50K"))},
        "tier_counts": tier_counts,
        "campaign_roi": {
            "contacted_leads": n_contacted,
            "campaign_cost_usd": expected_cost,
            "expected_net_profit_usd": expected_net_profit,
            "mass_marketing_net_usd": mass_net_profit,
            "profit_uplift_usd": round(expected_net_profit - mass_net_profit, 1),
        },
        "preview": out_df.head(50).to_dict(orient="records"),
    }


@app.post("/api/predict-batch")
async def predict_batch(
    file: UploadFile = File(...),
    profit_optimal_mode: bool = Query(False),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không đọc được tệp CSV: {exc}")
    return _run_batch_df(df, profit_optimal_mode)


@app.post("/api/predict-sample-batch")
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
        headers={"Content-Disposition": "attachment; filename=paysense_campaign_scored.csv"},
    )
