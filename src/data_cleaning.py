"""
Multi-Source Data Cleaning & Feature Engineering Pipeline
Project: Nhóm 01 (Ngô Xuân Khoa — 20232893 & Nguyễn Kim Chi — 20232764)
Topic 02: Salary Prediction Classification (>50K vs <=50K USD/year)
Course: MI4064 — Khoa học dữ liệu ứng dụng (GVHD: TS. Trần Ngọc Thăng)

Data Sources & Provenance Notes:
  1. Primary labeled dataset: Kaggle Salary Prediction / UCI Adult Census 1994
     (https://www.kaggle.com/datasets/ayessa/salary-prediction-classification;
      original UCI repository: https://archive.ics.uci.edu/dataset/2/adult) — 32,561 rows, 15 cols.
  2. External reference table 1 (US BLS OEWS May 2023 occupational group median wage benchmarks,
     https://www.bls.gov/oes/): static lookup index mapped heuristically onto the 14 Census 1994
     occupation codes to provide a relative occupational wage scale. Caveat: reflects modern
     US occupational wage ranking rather than 1994 historical dollars.
  3. External reference table 2 (World Bank WDI GDP per capita PPP relative index,
     https://data.worldbank.org/indicator/NY.GDP.PCAP.PP.CD): static lookup index normalized
     relative to United-States = 1.00 across 41 native-country labels. Caveat: macro proxy with
     a time-gap relative to the 1994 Census survey.

Shared identically across training, validation, and FastAPI real-time/batch inference.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

DATA_SOURCE_PROVENANCE: dict[str, dict[str, str]] = {
    "primary_census": {
        "name": "Kaggle Salary Prediction / UCI Adult (US Census 1994)",
        "url": "https://archive.ics.uci.edu/dataset/2/adult",
        "kaggle_url": "https://www.kaggle.com/datasets/ayessa/salary-prediction-classification",
        "year": "1994",
        "note": "Nhãn nhị phân >50K vs <=50K USD/năm (32.561 bản ghi gốc, 32.537 sau khử 24 bản sao trùng).",
    },
    "bls_oews_ref": {
        "name": "US Bureau of Labor Statistics — OEWS Occupational Wage Reference Index",
        "url": "https://www.bls.gov/oes/",
        "year": "May 2023 (reference benchmark)",
        "note": "Bảng hằng số tham chiếu ngoại sinh ánh xạ ước lượng sang 14 nhóm nghề Census 1994 để xếp hạng mặt bằng thu nhập tương đối; có độ lệch thời điểm so với năm 1994.",
    },
    "world_bank_ref": {
        "name": "World Bank WDI — Relative GDP per Capita (PPP) Reference Index",
        "url": "https://data.worldbank.org/indicator/NY.GDP.PCAP.PP.CD",
        "year": "2023 (reference benchmark, US = 1.00)",
        "note": "Chỉ số tham chiếu ngoại sinh chuẩn hóa theo 41 quốc gia gốc (US = 1,00); dùng làm biến vĩ mô bổ trợ, có độ lệch thời điểm so với khảo sát 1994.",
    },
}

# Source 2: US BLS Occupational Wage Index (median annual salary benchmark in USD & ratio to $50K)
BLS_OCCUPATION_BENCHMARK: dict[str, dict[str, float]] = {
    "Exec-managerial":   {"bls_median_usd": 107360.0, "bls_skill_tier": 4.0},
    "Prof-specialty":    {"bls_median_usd": 96520.0,  "bls_skill_tier": 4.0},
    "Protective-serv":   {"bls_median_usd": 64200.0,  "bls_skill_tier": 3.0},
    "Tech-support":      {"bls_median_usd": 61800.0,  "bls_skill_tier": 3.0},
    "Sales":             {"bls_median_usd": 55400.0,  "bls_skill_tier": 3.0},
    "Craft-repair":      {"bls_median_usd": 56900.0,  "bls_skill_tier": 2.5},
    "Transport-moving":  {"bls_median_usd": 47200.0,  "bls_skill_tier": 2.0},
    "Armed-Forces":      {"bls_median_usd": 58000.0,  "bls_skill_tier": 3.0},
    "Adm-clerical":      {"bls_median_usd": 45600.0,  "bls_skill_tier": 2.0},
    "Machine-op-inspct": {"bls_median_usd": 43800.0,  "bls_skill_tier": 2.0},
    "Farming-fishing":   {"bls_median_usd": 36900.0,  "bls_skill_tier": 1.5},
    "Handlers-cleaners": {"bls_median_usd": 34800.0,  "bls_skill_tier": 1.0},
    "Other-service":     {"bls_median_usd": 33500.0,  "bls_skill_tier": 1.0},
    "Priv-house-serv":   {"bls_median_usd": 31200.0,  "bls_skill_tier": 1.0},
    "Unknown":           {"bls_median_usd": 46500.0,  "bls_skill_tier": 2.0},
}

# Source 3: World Bank Country Income Tier (1=Lower-Mid, 2=Upper-Mid, 3=High-Income) & Relative GDP Index
WB_HIGH_INCOME = {
    "United-States", "Canada", "England", "Germany", "Japan", "France", "Italy",
    "Taiwan", "Hong", "Ireland", "Scotland", "Holand-Netherlands", "Greece",
    "Portugal", "Poland", "Hungary", "Puerto-Rico", "Outlying-US(Guam-USVI-etc)",
}
WB_UPPER_MID = {
    "Mexico", "China", "Cuba", "Jamaica", "South", "Dominican-Republic",
    "Columbia", "Guatemala", "Peru", "Ecuador", "Thailand", "Yugoslavia",
    "Trinadad&Tobago", "Iran",
}
WB_GDP_INDEX: dict[str, float] = {
    "United-States": 1.00, "Canada": 0.72, "England": 0.68, "Germany": 0.73,
    "Japan": 0.64, "France": 0.65, "Italy": 0.56, "Taiwan": 0.54, "Hong": 0.78,
    "Ireland": 0.92, "Scotland": 0.67, "Holand-Netherlands": 0.79, "Greece": 0.36,
    "Portugal": 0.40, "Poland": 0.34, "Hungary": 0.32, "Puerto-Rico": 0.50,
    "Outlying-US(Guam-USVI-etc)": 0.48, "South": 0.49, "China": 0.24,
    "Mexico": 0.21, "Cuba": 0.17, "Jamaica": 0.12, "Dominican-Republic": 0.19,
    "Columbia": 0.14, "Guatemala": 0.10, "Peru": 0.14, "Ecuador": 0.12,
    "Thailand": 0.15, "Yugoslavia": 0.18, "Trinadad&Tobago": 0.28, "Iran": 0.13,
    "India": 0.08, "Philippines": 0.09, "Vietnam": 0.09, "El-Salvador": 0.10,
    "Haiti": 0.04, "Honduras": 0.06, "Nicaragua": 0.05, "Cambodia": 0.05, "Laos": 0.05,
    "Unknown": 0.50,
}

# Exact 1-to-1 education-num mapping (proves education <-> education-num collinearity)
EDUCATION_TO_NUM: dict[str, int] = {
    "Preschool": 1, "1st-4th": 2, "5th-6th": 3, "7th-8th": 4, "9th": 5,
    "10th": 6, "11th": 7, "12th": 8, "HS-grad": 9, "Some-college": 10,
    "Assoc-voc": 11, "Assoc-acdm": 12, "Bachelors": 13, "Masters": 14,
    "Prof-school": 15, "Doctorate": 16,
}

NUM_TO_EDUCATION: dict[int, str] = {v: k for k, v in EDUCATION_TO_NUM.items()}

REQUIRED_RAW_COLS = [
    "age", "workclass", "education-num", "marital-status",
    "occupation", "relationship", "sex", "capital-gain", "capital-loss", "hours-per-week",
]


def clean_salary_df(raw_df: pd.DataFrame, drop_duplicates: bool = True) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Clean raw Census Salary dataframe and return (clean_df, dirty_audit).
    Handles:
      - Stripping leading/trailing whitespace across 100% of string columns (32,561 rows!)
      - Replacing hidden '?' missing markers with semantic 'Unknown' + flagging Has_Missing_WorkInfo
      - Deduplicating exact duplicate records (24 rows) before train/test split (zero leakage!)
      - Syncing education <-> education-num 1-to-1 and cleaning numeric strings/outliers
      - Extracting clean binary label `salary_label` (1 = >50K, 0 = <=50K) if target exists
    """
    df = raw_df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    audit: dict[str, int] = {
        "rows_in": int(len(df)),
        "whitespace_cells_trimmed": 0,
        "qmark_missing_replaced": 0,
        "exact_duplicates_removed": 0,
        "dirty_numeric_fixed": 0,
        "outliers_clipped": 0,
        "capgain_99999_flagged": 0,
    }

    # 1. Trim whitespace on ALL string/object columns & count '?' hidden missing values
    cat_cols = [
        "workclass", "education", "marital-status", "occupation",
        "relationship", "race", "sex", "native-country", "salary",
    ]
    for col in cat_cols:
        if col not in df.columns:
            continue
        s_raw = df[col].astype(str)
        s_strip = s_raw.str.strip()
        audit["whitespace_cells_trimmed"] += int((s_raw != s_strip).sum())
        q_mask = s_strip.isin(["?", "", "nan", "None", "null"])
        if col != "salary":
            audit["qmark_missing_replaced"] += int(q_mask.sum())
            s_strip = s_strip.where(~q_mask, "Unknown")
        df[col] = s_strip

    # Fill absent optional categoricals with sensible defaults (for single/batch inference)
    defaults = {
        "workclass": "Private",
        "marital-status": "Married-civ-spouse",
        "occupation": "Prof-specialty",
        "relationship": "Husband",
        "race": "White",
        "sex": "Male",
        "native-country": "United-States",
    }
    for col, dval in defaults.items():
        if col not in df.columns:
            df[col] = dval

    # 2. Clean numeric columns robustly
    num_specs = [
        ("age", 17.0, 90.0, 37.0),
        ("education-num", 1.0, 16.0, 10.0),
        ("capital-gain", 0.0, 99999.0, 0.0),
        ("capital-loss", 0.0, 5000.0, 0.0),
        ("hours-per-week", 1.0, 99.0, 40.0),
    ]
    for col, lo, hi, fb in num_specs:
        if col not in df.columns:
            if col == "education-num" and "education" in df.columns:
                df[col] = df["education"].map(EDUCATION_TO_NUM).fillna(fb)
            else:
                df[col] = fb
            continue
        if df[col].dtype == object:
            sr = df[col].astype(str)
            dirty_m = sr.str.contains(r"[^0-9.\-]", regex=True, na=False)
            audit["dirty_numeric_fixed"] += int(dirty_m.sum())
            vals = pd.to_numeric(sr.str.replace(r"[^0-9.\-]", "", regex=True), errors="coerce")
        else:
            vals = pd.to_numeric(df[col], errors="coerce")
        vals = vals.fillna(fb)
        out_m = (vals < lo) | (vals > hi)
        audit["outliers_clipped"] += int(out_m.sum())
        df[col] = vals.clip(lo, hi)

    # Sync education label if missing
    if "education" not in df.columns:
        df["education"] = df["education-num"].round().astype(int).map(NUM_TO_EDUCATION).fillna("Some-college")

    # 3. Drop exact duplicates BEFORE split (prevents train-test duplicate leakage!)
    if drop_duplicates:
        before = len(df)
        df = df.drop_duplicates().reset_index(drop=True)
        audit["exact_duplicates_removed"] = int(before - len(df))

    # 4. Flag capital-gain == 99,999 cap
    audit["capgain_99999_flagged"] = int((df["capital-gain"] >= 99999).sum())

    # 5. Clean binary target if present
    if "salary" in df.columns:
        df["salary"] = df["salary"].str.replace(".", "", regex=False).str.strip()
        df["salary_label"] = (df["salary"] == ">50K").astype(int)

    audit["rows_out"] = int(len(df))
    audit["total_issues_auto_fixed"] = (
        audit["qmark_missing_replaced"]
        + audit["exact_duplicates_removed"]
        + audit["dirty_numeric_fixed"]
        + audit["outliers_clipped"]
        + audit["capgain_99999_flagged"]
    )
    return df, audit


def engineer_salary_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Create domain-driven + multi-source (BLS + World Bank) features.
    Strictly drops `fnlwgt` (census sampling noise) and redundant `education` string
    (1-to-1 collinear with ordered `education-num`).
    """
    out = pd.DataFrame(index=df.index)

    age = df["age"].astype(float)
    edu_num = df["education-num"].astype(float)
    cap_gain = df["capital-gain"].astype(float)
    cap_loss = df["capital-loss"].astype(float)
    hours = df["hours-per-week"].astype(float)

    # 1. Core human-capital numeric features
    out["age"] = age
    out["education_num"] = edu_num
    out["hours_per_week"] = hours
    out["capital_gain"] = cap_gain
    out["capital_loss"] = cap_loss

    # 2. Investment & Capital wealth engineering (handles 91.7% zeros + 99,999 cap!)
    net_cap = cap_gain - cap_loss
    out["net_capital"] = net_cap
    out["log_capital_gain"] = np.log1p(cap_gain)
    out["log_capital_loss"] = np.log1p(cap_loss)
    out["has_capital_gain"] = (cap_gain > 0).astype(int)
    out["has_capital_loss"] = (cap_loss > 0).astype(int)
    out["has_any_investment"] = ((cap_gain > 0) | (cap_loss > 0)).astype(int)
    out["is_capgain_capped_99999"] = (cap_gain >= 99999).astype(int)

    # 3. Career experience, work intensity & non-linear interaction features
    est_exp = np.clip(age - edu_num - 6.0, 0.0, 70.0)
    out["est_work_experience"] = est_exp
    out["age_sq_scaled"] = (age / 10.0) ** 2
    out["edu_x_hours"] = edu_num * hours
    out["age_x_edu"] = age * edu_num
    out["exp_x_edu"] = est_exp * edu_num
    out["is_overtime"] = (hours > 40).astype(int)
    out["is_parttime"] = (hours < 35).astype(int)
    out["is_peak_earning_age"] = ((age >= 35) & (age <= 58)).astype(int)
    out["is_college_plus"] = (edu_num >= 13).astype(int)
    out["is_postgrad"] = (edu_num >= 14).astype(int)

    # 4. Household & marital economic stability
    is_married_civ = df["marital-status"].isin(["Married-civ-spouse", "Married-AF-spouse"]).astype(int)
    out["is_married_civ"] = is_married_civ
    out["married_x_edu"] = is_married_civ * edu_num
    out["married_x_age"] = is_married_civ * age
    out["has_missing_work_info"] = (
        (df["workclass"] == "Unknown") | (df["occupation"] == "Unknown")
    ).astype(int)

    # 5. Multi-source Source 2: US BLS Occupation Wage Benchmark
    occ = df["occupation"].astype(str)
    bls_med = occ.map(lambda x: BLS_OCCUPATION_BENCHMARK.get(x, BLS_OCCUPATION_BENCHMARK["Unknown"])["bls_median_usd"]).astype(float)
    bls_tier = occ.map(lambda x: BLS_OCCUPATION_BENCHMARK.get(x, BLS_OCCUPATION_BENCHMARK["Unknown"])["bls_skill_tier"]).astype(float)
    out["bls_occ_wage_ratio_50k"] = bls_med / 50000.0
    out["bls_occ_skill_tier"] = bls_tier
    out["bls_wage_x_hours"] = (bls_med / 50000.0) * (hours / 40.0)
    out["bls_wage_x_edu"] = (bls_med / 50000.0) * (edu_num / 13.0)

    # 6. Multi-source Source 3: World Bank Country Income Tier & GDP Index
    country = df["native-country"].astype(str)
    out["wb_gdp_index"] = country.map(lambda c: WB_GDP_INDEX.get(c, 0.25)).astype(float)
    out["is_us_native"] = (country == "United-States").astype(int)
    out["wb_country_tier"] = country.map(
        lambda c: "High-Income" if c in WB_HIGH_INCOME else ("Upper-Mid" if c in WB_UPPER_MID else "Lower-Mid")
    )

    # 7. Clean categorical columns (no redundant `education` string, no `fnlwgt`)
    out["workclass"] = df["workclass"].astype(str)
    out["marital_status"] = df["marital-status"].astype(str)
    out["occupation"] = occ
    out["relationship"] = df["relationship"].astype(str)
    out["race"] = df["race"].astype(str)
    out["sex"] = df["sex"].astype(str)
    out["education_group"] = pd.cut(
        edu_num,
        bins=[0, 8, 9, 12, 13, 16],
        labels=["Below_HS", "HS_Grad", "College_Assoc", "Bachelors", "Postgrad"],
    ).astype(str)

    return out


FEATURE_LABELS_VI: dict[str, str] = {
    "age": "Độ tuổi (Age)",
    "education_num": "Mã bậc học vấn thứ tự (1–16)",
    "hours_per_week": "Số giờ làm việc / tuần",
    "capital_gain": "Lãi đầu tư tài sản (Capital Gain)",
    "capital_loss": "Lỗ đầu tư tài sản (Capital Loss)",
    "net_capital": "Lợi nhuận vốn ròng (Gain − Loss)",
    "log_capital_gain": "Log(Lãi đầu tư tài sản)",
    "log_capital_loss": "Log(Lỗ đầu tư tài sản)",
    "has_capital_gain": "Có phát sinh lãi đầu tư",
    "has_capital_loss": "Có phát sinh lỗ đầu tư",
    "has_any_investment": "Có hoạt động đầu tư tài chính",
    "is_capgain_capped_99999": "Lãi đầu tư chạm trần $99.999",
    "est_work_experience": "Chỉ số tổng hợp tuổi–học vấn (age − edu_num − 6)",
    "age_sq_scaled": "Tuổi bình phương (độ cong theo tuổi)",
    "edu_x_hours": "Tương tác Mã học vấn × Giờ làm",
    "age_x_edu": "Tương tác Tuổi × Mã học vấn",
    "exp_x_edu": "Tương tác Chỉ số tuổi–học vấn × Mã học vấn",
    "is_overtime": "Làm thêm giờ (> 40h/tuần)",
    "is_parttime": "Làm bán thời gian (< 35h/tuần)",
    "is_peak_earning_age": "Nhóm tuổi 35–58 (tỷ lệ >50K cao trong mẫu)",
    "is_college_plus": "Bậc Đại học trở lên (mã ≥ 13)",
    "is_postgrad": "Bậc Sau Đại học (mã ≥ 14)",
    "is_married_civ": "Đã kết hôn (Married-civ-spouse)",
    "married_x_edu": "Tương tác Kết hôn × Mã học vấn",
    "married_x_age": "Tương tác Kết hôn × Độ tuổi",
    "has_missing_work_info": "Thiếu thông tin nghề/khu vực ('?')",
    "bls_occ_wage_ratio_50k": "Chỉ số tham chiếu nghề / $50K (bảng tĩnh)",
    "bls_occ_skill_tier": "Bậc kỹ năng tham chiếu nghề (bảng tĩnh)",
    "bls_wage_x_hours": "Chỉ số tham chiếu nghề × Giờ làm",
    "bls_wage_x_edu": "Chỉ số tham chiếu nghề × Mã học vấn",
    "wb_gdp_index": "Chỉ số GDP tham chiếu quốc gia gốc (bảng tĩnh)",
    "is_us_native": "Quốc gia gốc là Hoa Kỳ (trong mẫu Mỹ)",
    "wb_country_tier": "Nhóm thu nhập quốc gia gốc (bảng tĩnh)",
    "workclass": "Khu vực làm việc (Workclass)",
    "marital_status": "Tình trạng hôn nhân",
    "occupation": "Nhóm nghề nghiệp (Occupation)",
    "relationship": "Vai trò trong hộ gia đình",
    "race": "Chủng tộc (Thuộc tính nhạy cảm)",
    "sex": "Giới tính (Thuộc tính nhạy cảm)",
    "education_group": "Nhóm trình độ học vấn",
}
