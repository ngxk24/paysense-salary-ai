"""
Automated Verification Suite for PaySense AI — Personal Income Classification (>50K vs <=50K)
Covers:
  1. Pure P0 Decision Unit Tests (exact probability boundaries: 0.38, 0.10, 0.70, 0.50,
     BAYES_OPT_THRESH, unrounded vs displayed 29.2% boundary).
  2. Live Local End-to-End API Tests:
     - /, /lab, /favicon.ico, /api/health, /api/metrics, /api/random-test-case
     - /api/predict on Affluent, Standard, and Borderline (Bayes OFF vs Bayes ON invariance of
       p, SHAP, predicted_label == '<=50K', and expected_profit_if_contacted_usd)
     - /api/predict-sample-batch (50 dirty rows) Bayes OFF vs Bayes ON invariance of
       Predicted_Salary & label_counts while Selected_For_Campaign & Campaign_Threshold change
     - /api/download-last-batch CSV parity with preview (Predicted_Salary + Selected_For_Campaign)
     - Invalid CSV schema HTTP 400 rejection, 6 diagnostic figures, /docs Swagger UI.
"""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
BASE_URL = "http://127.0.0.1:8777"


def run_p0_unit_tests() -> None:
    """Direct unit tests of classification & campaign decision rules at exact boundaries."""
    from app.main import (
        BAYES_OPT_THRESH,
        CAMPAIGN_COST,
        CAMPAIGN_GROSS,
        CLASSIFICATION_THRESHOLD,
        classify_income_standard,
        determine_campaign_tier,
        evaluate_campaign_decision,
    )

    assert CLASSIFICATION_THRESHOLD == 0.50

    # 1. Borderline p = 0.38 -> standard label ALWAYS <=50K; selected flips False -> True; profit ALWAYS +$10.60
    assert classify_income_standard(0.38) == "<=50K"
    d38_off = evaluate_campaign_decision(0.38, False)
    d38_on = evaluate_campaign_decision(0.38, True)
    assert d38_off["selected"] is False and d38_off["threshold"] == 0.50 and d38_off["mode"] == "standard"
    assert d38_on["selected"] is True and d38_on["threshold"] == BAYES_OPT_THRESH and d38_on["mode"] == "bayes"
    assert d38_off["expected_profit_if_contacted_usd"] == 10.6
    assert d38_on["expected_profit_if_contacted_usd"] == 10.6
    t38_off = determine_campaign_tier(0.38, False)
    t38_on = determine_campaign_tier(0.38, True)
    assert t38_off["selected"] is False and t38_off["threshold_used"] == 0.50 and t38_off["tier_code"] == "NURTURE"
    assert t38_on["selected"] is True and t38_on["threshold_used"] == BAYES_OPT_THRESH and t38_on["tier_code"] == "TARGET"
    print("[PASS P0-UNIT] p=0.38 -> std <=50K in both modes | selected False->True | expected_profit=+$10.60")

    # 2. Low p = 0.10 -> <=50K, not selected in BOTH modes
    assert classify_income_standard(0.10) == "<=50K"
    assert evaluate_campaign_decision(0.10, False)["selected"] is False
    assert evaluate_campaign_decision(0.10, True)["selected"] is False
    print("[PASS P0-UNIT] p=0.10 -> std <=50K | selected=False in both modes")

    # 3. High p = 0.70 -> >50K, selected in BOTH modes
    assert classify_income_standard(0.70) == ">50K"
    assert evaluate_campaign_decision(0.70, False)["selected"] is True
    assert evaluate_campaign_decision(0.70, True)["selected"] is True
    print("[PASS P0-UNIT] p=0.70 -> std >50K | selected=True in both modes")

    # 4. Exact boundaries using >=
    assert classify_income_standard(0.50) == ">50K"
    assert classify_income_standard(0.499999) == "<=50K"
    assert evaluate_campaign_decision(0.50, False)["selected"] is True
    assert evaluate_campaign_decision(BAYES_OPT_THRESH, True)["selected"] is True
    print(f"[PASS P0-UNIT] Exact >= boundaries verified (0.50 -> >50K; {BAYES_OPT_THRESH} -> selected=True)")

    # 5. Unrounded probability vs displayed rounding (e.g., 0.29166 displays as '29.2%' but < 0.2917!)
    p_just_below = BAYES_OPT_THRESH - 0.00004  # 0.29166 -> rounds to 29.2% on 1-decimal display
    assert f"{p_just_below * 100:.1f}%" == "29.2%"
    d_below = evaluate_campaign_decision(p_just_below, True)
    assert d_below["selected"] is False, "Decision must use unrounded probability, NOT displayed 29.2%!"
    assert d_below["expected_profit_if_contacted_usd"] == round(p_just_below * CAMPAIGN_GROSS - CAMPAIGN_COST, 2)
    print(f"[PASS P0-UNIT] Unrounded p={p_just_below:.5f} (displays '29.2%') < {BAYES_OPT_THRESH} -> selected=False")


def http_get(path: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(BASE_URL + path, timeout=30) as resp:
        return resp.status, resp.read()


def http_post_json(path: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else b""
    req = urllib.request.Request(
        BASE_URL + path, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main() -> None:
    run_p0_unit_tests()

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8777"],
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(30):
            try:
                code, html = http_get("/")
                if code == 200 and b"PaySense AI" in html:
                    break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("PaySense AI server did not start in time.")

        assert b"Ph\xc3\xa2n l\xe1\xbb\x9bp thu nh\xe1\xba\xadp c\xc3\xa1 nh\xc3\xa2n" in html
        print("[PASS] GET / -> 200 OK (PaySense AI Personal Income Classification Portal loaded)")

        code, lab_html = http_get("/lab")
        assert code == 200 and b"PaySense AI Model Lab" in lab_html
        print("[PASS] GET /lab -> 200 OK (15-Model Academic Lab loaded)")

        code, fav = http_get("/favicon.ico")
        assert code == 200 and b"<svg" in fav
        print("[PASS] GET /favicon.ico -> 200 OK")

        code, raw_h = http_get("/api/health")
        h = json.loads(raw_h.decode("utf-8"))
        assert code == 200 and h["status"] == "ok" and h["classification_threshold"] == 0.5
        print(f"[PASS] GET /api/health -> {h}")

        code, raw_m = http_get("/api/metrics")
        m = json.loads(raw_m.decode("utf-8"))
        assert code == 200 and len(m["benchmark_15"]) == 15
        print(f"[PASS] GET /api/metrics -> 15 models loaded, champion={m['champion_version']}")

        # Random Holdout test
        code, raw_tc = http_get("/api/random-test-case?label=>50K")
        tc = json.loads(raw_tc.decode("utf-8"))
        assert code == 200 and tc["actual_label"] == ">50K"
        p_tc = dict(tc["profile"]); p_tc["profit_optimal_mode"] = False
        code, res_tc = http_post_json("/api/predict", p_tc)
        assert code == 200 and len(res_tc["shap_top_factors"]) == 8 and res_tc["classification_threshold"] == 0.5
        print(f"[PASS] Holdout {tc['record_id']} actual={tc['actual_label']} pred(0.50)={res_tc['predicted_label']} ({res_tc['income_score_0_100']}%) | {res_tc['latency_ms']}ms")

        # Affluent & Standard presets
        for key, exp_lbl, exp_sel in [("Affluent", ">50K", True), ("Standard", "<=50K", False)]:
            for mode in (False, True):
                pl = dict(m["presets"][key]); pl["profit_optimal_mode"] = mode
                code, r = http_post_json("/api/predict", pl)
                assert code == 200 and r["predicted_label"] == exp_lbl
                assert r["campaign_decision"]["selected"] is exp_sel
            print(f"[PASS] Preset {key} -> std={exp_lbl}, selected={exp_sel} in both Bayes OFF/ON")

        # Integration test on Borderline preset: Bayes OFF vs Bayes ON
        pl_b_off = dict(m["presets"]["Borderline"]); pl_b_off["profit_optimal_mode"] = False
        pl_b_on = dict(m["presets"]["Borderline"]); pl_b_on["profit_optimal_mode"] = True
        code1, rb_off = http_post_json("/api/predict", pl_b_off)
        code2, rb_on = http_post_json("/api/predict", pl_b_on)
        assert code1 == 200 and code2 == 200
        # P0 invariants: p, SHAP, standard predicted_label, and expected_profit_if_contacted MUST match!
        assert rb_off["probabilities"] == rb_on["probabilities"]
        assert rb_off["probability_raw"] == rb_on["probability_raw"]
        assert rb_off["shap_top_factors"] == rb_on["shap_top_factors"]
        assert rb_off["predicted_label"] == "<=50K" and rb_on["predicted_label"] == "<=50K"
        assert rb_off["classification_threshold"] == 0.5 and rb_on["classification_threshold"] == 0.5
        assert rb_off["campaign_decision"]["selected"] is False
        assert rb_on["campaign_decision"]["selected"] is True
        assert rb_off["campaign_decision"]["threshold"] == 0.5
        assert rb_on["campaign_decision"]["threshold"] == h["bayes_opt_threshold"]
        assert (
            rb_off["campaign_decision"]["expected_profit_if_contacted_usd"]
            == rb_on["campaign_decision"]["expected_profit_if_contacted_usd"]
        )
        print(
            f"[PASS] Borderline P0 Integration: p={rb_off['income_score_0_100']}% | "
            f"std={rb_off['predicted_label']} (OFF) == {rb_on['predicted_label']} (ON) | "
            f"selected={rb_off['campaign_decision']['selected']}->{rb_on['campaign_decision']['selected']} | "
            f"exp_profit=${rb_off['campaign_decision']['expected_profit_if_contacted_usd']:+.2f}"
        )

        # Batch sample 50 dirty rows: Bayes OFF vs Bayes ON invariance + CSV parity
        c_off, b_off = http_post_json("/api/predict-sample-batch?profit_optimal_mode=false")
        c_on, b_on = http_post_json("/api/predict-sample-batch?profit_optimal_mode=true")
        assert c_off == 200 and c_on == 200
        assert b_off["total_rows"] == 50 and b_on["total_rows"] == 50
        assert b_off["label_counts"][">50K"] + b_off["label_counts"]["<=50K"] == 50
        assert b_on["label_counts"] == b_off["label_counts"], "Standard label_counts MUST NOT change when toggling Bayes!"
        assert [r["Prob_Over_50K"] for r in b_off["preview"]] == [r["Prob_Over_50K"] for r in b_on["preview"]]
        assert [r["Predicted_Salary"] for r in b_off["preview"]] == [r["Predicted_Salary"] for r in b_on["preview"]]

        sel_off = b_off["campaign_decision_summary"]["selected_count"]
        sel_on = b_on["campaign_decision_summary"]["selected_count"]
        assert sel_off == b_off["label_counts"][">50K"]
        assert sel_on > sel_off, "Bayes threshold should select additional borderline rows without changing Predicted_Salary!"
        assert sel_on == sum(1 for r in b_on["preview"] if r["Selected_For_Campaign"] is True)
        assert b_on["campaign_decision_summary"]["total_contact_cost_usd"] == round(sel_on * 35.0, 2)
        print(
            f"[PASS] Sample Batch 50 rows P0: label_counts={b_on['label_counts']} (invariant!) | "
            f"selected_off={sel_off} -> selected_on={sel_on} | "
            f"cost=${b_on['campaign_decision_summary']['total_contact_cost_usd']} | "
            f"net_profit=${b_on['campaign_decision_summary']['expected_net_profit_usd']}"
        )

        # Download CSV (from latest run = Bayes ON) & verify exact row-by-row parity with preview
        code, csv_b = http_get("/api/download-last-batch")
        assert code == 200
        csv_text = csv_b.decode("utf-8-sig")
        reader = list(csv.DictReader(io.StringIO(csv_text)))
        assert len(reader) == 50
        for col in ("Predicted_Salary", "Classification_Threshold", "Selected_For_Campaign", "Campaign_Threshold"):
            assert col in reader[0], f"Missing required CSV column: {col}"
        for idx, (csv_row, prev_row) in enumerate(zip(reader, b_on["preview"])):
            assert csv_row["Predicted_Salary"] == prev_row["Predicted_Salary"], f"Row {idx} label mismatch"
            assert (csv_row["Selected_For_Campaign"] == "True") == bool(prev_row["Selected_For_Campaign"]), f"Row {idx} selected mismatch"
            assert float(csv_row["Campaign_Threshold"]) == float(prev_row["Campaign_Threshold"])
        print(f"[PASS] GET /api/download-last-batch -> {len(csv_b):,} bytes, 50/50 rows match preview & contain independent columns")

        # Invalid CSV schema -> HTTP 400
        boundary = "----PaySenseTestBoundary"
        bad_csv = b"foo,bar\n1,2\n"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"bad.csv\"\r\n"
            f"Content-Type: text/csv\r\n\r\n"
        ).encode("utf-8") + bad_csv + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(BASE_URL + "/api/predict-batch", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
        try:
            urllib.request.urlopen(req, timeout=15)
            raise AssertionError("Expected HTTP 400")
        except urllib.error.HTTPError as e:
            assert e.code == 400
            print("[PASS] Invalid CSV schema properly rejected with HTTP 400")

        for fig in [
            "05_benchmark_15_models.png", "06_roc_and_confusion_threshold.png",
            "07_lift_and_profit_threshold.png", "08_shap_global_importance.png",
            "09_error_and_fairness_audit.png", "10_ablation_and_calibration.png",
        ]:
            code, img = http_get(f"/figures/{fig}")
            assert code == 200 and len(img) > 30000
        print("[PASS] All 6 diagnostic charts served with HTTP 200")

        code, docs = http_get("/docs")
        assert code == 200 and b"swagger-ui" in docs.lower()
        print("[PASS] GET /docs -> Swagger UI active")
        print("\nALL PAYSENSE AI P0 & P1 LOCAL VERIFICATION CHECKS PASSED 100%!")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
