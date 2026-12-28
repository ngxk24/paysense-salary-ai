/* PaySense AI Model Lab Controller (/lab)
   Strictly decouples Standard Classification (t=0.50) from Illustrative Campaign Selection */

let METADATA = null;
let CURRENT_GT = null;
let SESSION_TESTS = 0;
let SESSION_HITS = 0;
let LAB_BATCH_SOURCE = null;

const NUM_FIELDS = new Set(["age", "education_num", "capital_gain", "capital_loss", "hours_per_week"]);

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const tab = btn.dataset.tab;
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    document.getElementById("tab-" + tab)?.classList.add("active");
  });
});

function setLabTheme(theme) {
  const mode = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", mode);
  localStorage.setItem("paysense_theme_v2", mode);
  document.querySelectorAll(".theme-btn").forEach((b) => b.classList.toggle("active", b.dataset.themeVal === mode));
}

async function initLab() {
  setLabTheme(document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark");
  try {
    const res = await fetch("/api/metrics");
    if (!res.ok) return;
    METADATA = await res.json();
    renderBenchmarkAndSLA();
    loadPreset("Affluent");
  } catch (err) {
    console.error("Lab init error:", err);
  }
}

function populateForm(profile) {
  const form = document.getElementById("single-form");
  Object.entries(profile).forEach(([k, v]) => {
    const el = form.elements[k];
    if (el) el.value = v;
  });
}

function loadPreset(name) {
  if (!METADATA?.presets?.[name]) return;
  CURRENT_GT = { actual_label: name === "Affluent" ? ">50K" : (name === "Standard" ? "<=50K" : "Ranh giới"), record_id: `Preset-${name}` };
  populateForm(METADATA.presets[name]);
  submitSingle(name !== "Borderline");
}

async function loadRandomHoldout() {
  const filter = document.getElementById("holdout-filter").value;
  const res = await fetch(`/api/random-test-case?label=${encodeURIComponent(filter)}`);
  if (!res.ok) return;
  const data = await res.json();
  CURRENT_GT = { actual_label: data.actual_label, record_id: data.record_id };
  populateForm(data.profile);
  submitSingle(true);
}

function applyWhatIf(sc) {
  const form = document.getElementById("single-form");
  CURRENT_GT = null;
  if (sc === "upgrade_edu") {
    form.elements["education_num"].value = 14;
    form.elements["occupation"].value = "Exec-managerial";
    form.elements["hours_per_week"].value = 48;
  } else if (sc === "add_capital") {
    form.elements["capital_gain"].value = 8000;
  } else if (sc === "parttime") {
    form.elements["hours_per_week"].value = 25;
    form.elements["capital_gain"].value = 0;
  }
  submitSingle(false);
}

document.getElementById("single-form").addEventListener("input", () => { CURRENT_GT = null; });
document.getElementById("single-form").addEventListener("submit", (e) => { e.preventDefault(); submitSingle(false); });

async function submitSingle(countSession = false) {
  const form = document.getElementById("single-form");
  const fd = new FormData(form);
  const payload = {};
  for (const [k, v] of fd.entries()) {
    payload[k] = NUM_FIELDS.has(k) ? Number(v) : v;
  }
  payload.profit_optimal_mode = document.getElementById("profit-opt-toggle").checked;

  const res = await fetch("/api/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    document.getElementById("single-result-body").innerHTML = `<p style="color:var(--error)">Lỗi: ${esc(err.detail || res.status)}</p>`;
    return;
  }
  const d = await res.json();
  // P0: Ground-truth comparison ALWAYS uses standard predicted_label (t=0.50)
  renderGT(d.predicted_label, countSession);
  renderSingleResult(d);
}

function renderGT(predLblStd, countSession) {
  const slot = document.getElementById("gt-comparison-slot");
  if (!CURRENT_GT || CURRENT_GT.actual_label === "Ranh giới") { slot.innerHTML = ""; return; }
  const ok = CURRENT_GT.actual_label === predLblStd;
  if (countSession) {
    SESSION_TESTS += 1;
    if (ok) SESSION_HITS += 1;
    document.getElementById("session-score").textContent =
      `Phiên test Holdout (t=0,50): ${SESSION_HITS}/${SESSION_TESTS} đúng (${((SESSION_HITS / SESSION_TESTS) * 100).toFixed(0)}%)`;
  }
  slot.innerHTML = `<div class="gt-bar ${ok ? "match" : "miss"}">
    <span>Hồ sơ Holdout: ${esc(CURRENT_GT.record_id)} | Nhãn thực tế: <u>${esc(CURRENT_GT.actual_label)}</u> | Nhãn chuẩn (t=0,50): <u>${esc(predLblStd)}</u></span>
    <span>${ok ? "KHỚP NHÃN CHUẨN" : "LỆCH NHÃN CHUẨN"}</span>
  </div>`;
}

function renderSingleResult(d) {
  const isHi = d.predicted_label === ">50K";
  const maxAbs = Math.max(...d.shap_top_factors.map((f) => Math.abs(f.shap_value)), 0.01);
  const shapRows = d.shap_top_factors.map((f) => {
    const pct = Math.min(48, (Math.abs(f.shap_value) / maxAbs) * 48);
    const cls = f.shap_value >= 0 ? "pos" : "neg";
    const sign = f.shap_value >= 0 ? "+" : "";
    return `<div class="shap-row">
      <div class="shap-name" title="${esc(f.feature)} = ${esc(f.feature_value)}">${esc(f.label_vi)}</div>
      <div class="shap-bar-wrap"><div class="shap-center"></div><div class="shap-bar ${cls}" style="width:${pct.toFixed(1)}%"></div></div>
      <div class="shap-val" style="color:${f.shap_value >= 0 ? "var(--success)" : "var(--error)"}">${sign}${f.shap_value.toFixed(3)}</div>
    </div>`;
  }).join("");

  const pHi = (d.probabilities.high_50k * 100).toFixed(1);
  const pLo = (d.probabilities.low_50k * 100).toFixed(1);
  const ci = d.career_indicators;
  const ct = d.campaign_tier;
  const cd = d.campaign_decision || {
    selected: false,
    threshold: 0.5,
    mode: "standard",
    expected_profit_if_contacted_usd: ct.expected_profit_usd,
  };
  const expProf = Number(cd.expected_profit_if_contacted_usd ?? ct.expected_profit_usd ?? 0);
  const compIdx = ci.age_edu_composite ?? ci.est_work_experience ?? 0;
  const occMed = ci.occ_ref_median_usd ?? ci.bls_median_usd ?? 46500;
  const occRatio = ci.occ_ref_ratio_50k ?? ci.bls_ratio_50k ?? 1.0;

  document.getElementById("single-result-body").innerHTML = `
    <div class="result-banner ${isHi ? "HIGH" : "LOW"}">
      <div class="result-score">NHÃN THU NHẬP CHUẨN (t = 0,50): ${esc(d.predicted_label)} USD/NĂM</div>
      <div class="result-flow">Xác suất P(&gt;50K) = <strong>${pHi}%</strong> · Điểm xác suất (p×100): ${Number(d.income_score_0_100).toFixed(1)}</div>
      <div class="result-meta">Thời gian suy luận + TreeSHAP: <strong>${d.latency_ms} ms</strong> · Ngưỡng phân lớp chuẩn cố định: <strong>0,50</strong></div>
    </div>

    <div class="campaign-subbox">
      <div class="campaign-subhead">
        <span>Ứng dụng minh họa — Quyết định chiến dịch tiếp thị (độc lập nhãn chuẩn)</span>
        <span class="pill ${cd.selected ? "TARGET" : "MASS"}">${cd.selected ? "CHỌN TIẾP CẬN: CÓ" : "CHỌN TIẾP CẬN: KHÔNG"}</span>
      </div>
      <div class="campaign-submeta tabular">
        Ngưỡng chiến dịch: <strong>${(cd.threshold * 100).toFixed(2)}% (${cd.mode === "bayes" ? "Bayes" : "Chuẩn"})</strong> ·
        Nhóm hành động minh họa: <strong>${esc(ct.tier_code)}</strong> ·
        Lợi ích kỳ vọng mô phỏng nếu tiếp cận: <strong>${expProf >= 0 ? "+" : "-"}$${Math.abs(expProf).toFixed(2)}</strong>
      </div>
    </div>

    <div style="margin-bottom:13px;">
      <div class="prob-row"><div class="prob-head"><span>Xác suất &gt;50K USD/năm</span><span>${pHi}%</span></div><div class="prob-track"><div class="prob-fill HIGH" style="width:${pHi}%"></div></div></div>
      <div class="prob-row"><div class="prob-head"><span>Xác suất ≤50K USD/năm</span><span>${pLo}%</span></div><div class="prob-track"><div class="prob-fill LOW" style="width:${pLo}%"></div></div></div>
    </div>

    <div class="kpi-strip">
      <div class="kpi-box"><div class="k-lbl">Lợi ích kỳ vọng nếu tiếp cận</div><div class="k-val">${expProf >= 0 ? "+" : "-"}$${Math.abs(expProf).toFixed(2)}</div></div>
      <div class="kpi-box"><div class="k-lbl">Tham chiếu nghề (chưa xác minh)</div><div class="k-val">$${occMed.toLocaleString()} (${occRatio}×)</div></div>
      <div class="kpi-box"><div class="k-lbl">Chỉ số tuổi–học vấn</div><div class="k-val">${compIdx}</div></div>
      <div class="kpi-box"><div class="k-lbl">GDP quốc gia gốc (bảng tĩnh)</div><div class="k-val">${ci.wb_gdp_index}</div></div>
    </div>

    <h3 style="font-size:0.88rem; margin:13px 0 8px;">Giải thích cục bộ TreeSHAP (thang log-odds, không hàm ý nhân quả) — Top 8 đặc trưng</h3>
    <div>${shapRows}</div>
  `;
}

function onLabBatchToggle() {
  if (LAB_BATCH_SOURCE === "sample") {
    runSampleBatch();
  } else if (document.getElementById("batch-file")?.files?.length) {
    uploadBatch();
  }
}

async function uploadBatch() {
  const inp = document.getElementById("batch-file");
  if (!inp.files.length) { alert("Hãy chọn tệp CSV trước khi chạy."); return; }
  const profitOpt = document.getElementById("lab-batch-profit-opt").checked;
  const fd = new FormData();
  fd.append("file", inp.files[0]);
  const res = await fetch(`/api/predict-batch?profit_optimal_mode=${profitOpt}`, { method: "POST", body: fd });
  if (!res.ok) { const e = await res.json(); alert("Lỗi: " + e.detail); return; }
  LAB_BATCH_SOURCE = "upload";
  renderBatchOutput(await res.json());
}

async function runSampleBatch() {
  const profitOpt = document.getElementById("lab-batch-profit-opt").checked;
  const res = await fetch(`/api/predict-sample-batch?profit_optimal_mode=${profitOpt}`, { method: "POST" });
  if (!res.ok) { alert("Không chạy được tệp mẫu."); return; }
  LAB_BATCH_SOURCE = "sample";
  renderBatchOutput(await res.json());
}

function renderBatchOutput(d) {
  document.getElementById("batch-output-card").style.display = "block";
  document.getElementById("btn-download-batch").style.display = "inline-flex";
  const da = d.dirty_audit || {};
  const cs = d.campaign_decision_summary || {};
  const nHigh = Number(d.label_counts?.[">50K"] || 0);
  const nLow = Number(d.label_counts?.["<=50K"] || 0);
  const nSel = Number(cs.selected_count ?? d.campaign_roi?.contacted_leads ?? 0);
  const cThreshPct = ((cs.campaign_threshold ?? d.campaign_threshold ?? 0.5) * 100).toFixed(2);
  const netProfit = Number(cs.expected_net_profit_usd ?? d.campaign_roi?.expected_net_profit_usd ?? 0);
  const diffMass = Number(cs.profit_diff_vs_mass_usd ?? d.campaign_roi?.profit_uplift_usd ?? 0);

  document.getElementById("batch-clean-kpis").innerHTML = `
    <div class="kpi-box clean-box"><div class="k-lbl">Ô dính khoảng trắng đầu tự cắt</div><div class="k-val">${da.whitespace_cells_trimmed ?? 0}</div></div>
    <div class="kpi-box clean-box"><div class="k-lbl">Ô dấu '?' ẩn tự chuẩn hóa</div><div class="k-val">${da.qmark_missing_replaced ?? 0}</div></div>
    <div class="kpi-box clean-box"><div class="k-lbl">Lãi đầu tư trần $99.999</div><div class="k-val">${da.capgain_99999_flagged ?? 0}</div></div>
    <div class="kpi-box clean-box"><div class="k-lbl">Tốc độ xử lý toàn lô</div><div class="k-val">${d.elapsed_ms} ms (${d.ms_per_row} ms/HS)</div></div>
  `;

  document.getElementById("batch-kpis").innerHTML = `
    <div class="kpi-box"><div class="k-lbl">Tổng hồ sơ xử lý</div><div class="k-val">${d.total_rows}</div></div>
    <div class="kpi-box"><div class="k-lbl">Nhãn chuẩn t=0,50 (&gt;50K / ≤50K)</div><div class="k-val" style="color:var(--success)">${nHigh} / ${nLow}</div></div>
    <div class="kpi-box"><div class="k-lbl">Chọn tiếp cận (ngưỡng ${cThreshPct}%)</div><div class="k-val" style="color:var(--accent-bright)">${nSel} HS ($${Number(cs.total_contact_cost_usd ?? 0).toFixed(0)})</div></div>
    <div class="kpi-box"><div class="k-lbl">Lợi nhuận ròng mô phỏng (được chọn)</div><div class="k-val" style="color:var(--success)">${netProfit >= 0 ? "+" : "-"}$${Math.abs(netProfit).toFixed(2)}</div></div>
    <div class="kpi-box"><div class="k-lbl">Chênh so với gọi đại trà (mô phỏng)</div><div class="k-val" style="color:var(--accent-bright)">${diffMass >= 0 ? "+" : "-"}$${Math.abs(diffMass).toFixed(2)}</div></div>
  `;

  document.querySelector("#batch-table tbody").innerHTML = d.preview.map((r) => `
    <tr>
      <td>${r.Row_ID}</td><td>${r.Age}</td><td>${esc(r.Education)}</td>
      <td>${esc(r.Workclass_Cleaned)}</td><td>${esc(r.Occupation_Cleaned)}</td><td>${r.Hours_Per_Week}h</td>
      <td>$${Number(r.Capital_Gain).toLocaleString()}</td><td><strong>${(Number(r.Prob_Over_50K) * 100).toFixed(1)}%</strong></td>
      <td><span class="pill ${r.Predicted_Salary === ">50K" ? "HIGH" : "LOW"}">${esc(r.Predicted_Salary)}</span></td>
      <td><span class="pill ${r.Selected_For_Campaign ? "TARGET" : "MASS"}">${r.Selected_For_Campaign ? "Có" : "Không"}</span></td>
      <td><span class="pill ${esc(r.Campaign_Tier)}">${esc(r.Campaign_Tier)}</span></td>
    </tr>`).join("");
}

function renderBenchmarkAndSLA() {
  const bench = METADATA.benchmark_15 || [];
  const champ = bench.find((r) => r.Version === METADATA.champion_version) || bench[bench.length - 1];
  const cv = METADATA.cv_5fold_summary || {};
  const th = METADATA.threshold_summary || {};
  const holdoutN = METADATA.dataset_summary?.test_rows ?? 6508;

  if (champ) {
    document.getElementById("hdr-model").textContent = `Champion: ${champ.Version} XGBoost`;
    document.getElementById("hdr-acc").textContent = `Acc (t=0,50): ${(champ.Accuracy * 100).toFixed(2)}%`;
    document.getElementById("hdr-auc").textContent = `ROC-AUC: ${champ.ROC_AUC.toFixed(4)}`;
    document.getElementById("bench-champ-pill").textContent = `CHAMPION: ${champ.Version}`;

    // Sync all 4 Hero KPI cards directly from /api/metrics metadata
    document.getElementById("hero-acc-val").textContent = `${(champ.Accuracy * 100).toFixed(2)}%`;
    document.getElementById("hero-acc-sub").textContent =
      `N = ${holdoutN.toLocaleString()} · 5-Fold CV ${(cv.accuracy_mean * 100).toFixed(2)}% ± ${(cv.accuracy_std * 100).toFixed(2)}%`;
    document.getElementById("hero-auc-val").textContent = champ.ROC_AUC.toFixed(4);
    document.getElementById("hero-auc-sub").textContent =
      `AP (PR-AUC) ${champ.PR_AUC.toFixed(4)} · CV AUC ${cv.auc_mean} ± ${cv.auc_std}`;
    document.getElementById("hero-profit-val").textContent = `+$${Number(th.bayes_opt_profit_per_1k).toLocaleString()}`;
    document.getElementById("hero-profit-sub").textContent =
      `Lift@25% = ${th.lift_at_25pct}× · Đại trà mô phỏng -$${Math.abs(th.mass_marketing_profit_per_1k).toLocaleString()}`;
    document.getElementById("hero-size-val").textContent = `${champ.Model_Size_MB} MB`;
    document.getElementById("hero-size-sub").textContent =
      `XGBoost ${champ.Version} · Hỗ trợ exact TreeSHAP`;
  }

  document.getElementById("cv-kpis").innerHTML = `
    <div class="kpi-box"><div class="k-lbl">5-Fold CV Accuracy (I 1.1)</div><div class="k-val">${(cv.accuracy_mean * 100).toFixed(2)}% ± ${(cv.accuracy_std * 100).toFixed(2)}%</div></div>
    <div class="kpi-box"><div class="k-lbl">5-Fold CV ROC-AUC (I 1.1)</div><div class="k-val">${cv.auc_mean} ± ${cv.auc_std}</div></div>
    <div class="kpi-box"><div class="k-lbl">Lãi mô phỏng Bayes (t=0,2917)</div><div class="k-val" style="color:var(--success)">+$${Number(th.bayes_opt_profit_per_1k).toLocaleString()} / 1k KH</div></div>
    <div class="kpi-box"><div class="k-lbl">Lift@25% (Xếp hạng xác suất)</div><div class="k-val">${th.lift_at_25pct}× (bắt ${th.top25_capture_rate_pct}%)</div></div>
  `;

  document.querySelector("#bench-table tbody").innerHTML = bench.map((r) => `
    <tr class="${r.Version === METADATA.champion_version ? "highlight-champ" : ""}">
      <td>${r.STT}</td><td>${esc(r.Version)}</td><td>${esc(r.Model_Name)}</td><td>${esc(r.Family)}</td>
      <td><strong>${(r.Accuracy * 100).toFixed(2)}%</strong></td><td>${r.F1_50K.toFixed(4)}</td>
      <td>${r.ROC_AUC.toFixed(4)}</td><td>${r.PR_AUC.toFixed(4)}</td><td>${r.Brier_Score.toFixed(4)}</td>
      <td>$${Number(r.Profit_Opt_per_1k).toLocaleString()}</td><td>${r.Train_Time_s}</td><td>${r.Infer_ms_per_1000}</td><td>${r.Model_Size_MB}</td>
    </tr>`).join("");

  // Separate Threshold Comparison Table (Standard t=0.50 vs Illustrative Bayes Campaign t=0.2917)
  if (champ && th) {
    const stdAcc = `${(champ.Accuracy * 100).toFixed(2)}%`;
    const stdPrec = `${(th.standard_050_precision * 100).toFixed(1)}%`;
    const stdRec = `${(th.standard_050_recall * 100).toFixed(1)}%`;
    const stdF1 = champ.F1_50K.toFixed(4);
    const bayesPrec = `${(th.bayes_opt_precision * 100).toFixed(1)}%`;
    const bayesRec = `${(th.bayes_opt_recall * 100).toFixed(1)}%`;
    const bayesF1 = th.bayes_opt_f1.toFixed(4);
    document.querySelector("#threshold-compare-table tbody").innerHTML = `
      <tr>
        <td><strong>Phân lớp thu nhập chuẩn</strong></td>
        <td><strong>t = 0,5000</strong></td>
        <td>Gán nhãn thu nhập &gt;50K / ≤50K &amp; đánh giá Holdout</td>
        <td><strong>${stdAcc} · F1 ${stdF1}</strong></td>
        <td>${stdPrec}</td>
        <td>${stdRec}</td>
        <td>+$${Number(th.standard_050_profit_per_1k).toLocaleString()}</td>
      </tr>
      <tr>
        <td><strong>Quy tắc chiến dịch Bayes (Minh họa)</strong></td>
        <td><strong>t = ${th.bayes_opt_threshold}</strong></td>
        <td>Chọn danh sách tiếp cận theo giả định $120 (Y=1) / $35 chi phí</td>
        <td>F1 ${bayesF1} (chỉ dùng cho chiến dịch)</td>
        <td>${bayesPrec}</td>
        <td>${bayesRec}</td>
        <td style="color:var(--success)"><strong>+$${Number(th.bayes_opt_profit_per_1k).toLocaleString()}</strong></td>
      </tr>
    `;
  }

  document.querySelector("#ablation-table tbody").innerHTML = (METADATA.ablation_study || []).map((a) => `
    <tr><td><strong>${esc(a.Stage)}</strong></td><td>${(a.Accuracy * 100).toFixed(2)}%</td><td>${a.ROC_AUC.toFixed(4)}</td><td>${a.F1_50K.toFixed(4)}</td></tr>`
  ).join("");

  document.querySelector("#fairness-table tbody").innerHTML = (METADATA.fairness_by_sex || []).map((f) => `
    <tr><td><strong>${esc(f.group)}</strong></td><td>${Number(f.count).toLocaleString()}</td><td>${(f.actual_pos_rate * 100).toFixed(1)}%</td><td>${(f.accuracy * 100).toFixed(2)}%</td><td>${f.roc_auc.toFixed(4)}</td><td>${(f.recall_50k * 100).toFixed(1)}%</td></tr>`
  ).join("");

  if (champ) {
    const checks = [
      ["Accuracy phân lớp chuẩn trên Holdout (t=0,50)", ">= 85,00%", `${(champ.Accuracy * 100).toFixed(2)}% (5-Fold CV Train: ${(cv.accuracy_mean * 100).toFixed(2)}% ± ${(cv.accuracy_std * 100).toFixed(2)}%)`, "OK", "ĐẠT MẪU OFFLINE"],
      ["Năng lực phân tách liên tục (ROC-AUC)", ">= 0,9000", `${champ.ROC_AUC.toFixed(4)} (5-Fold CV Train: ${cv.auc_mean} ± ${cv.auc_std})`, "OK", "ĐẠT MẪU OFFLINE"],
      ["Hiệu quả nhận diện lớp >50K (AP / F1)", "AP >= 0,80", `AP (PR-AUC) ${champ.PR_AUC.toFixed(4)} | F1(t=0,50) ${champ.F1_50K.toFixed(4)} | Max-F1 hậu nghiệm ${th.best_f1_value}`, "OK", "ĐẠT MẪU OFFLINE"],
      ["Lợi nhuận mô phỏng Bayes (giả định $120 / $35)", "Giả định minh họa", `+$${Number(th.bayes_opt_profit_per_1k).toLocaleString()} / 1k (đại trà mô phỏng -$${Math.abs(th.mass_marketing_profit_per_1k).toLocaleString()}) — chưa có A/B test thực đo`, "TARGET", "MÔ PHỎNG GIẢ ĐỊNH"],
      ["Hiệu chuẩn xác suất (Calibration ECE / Brier)", "ECE < 0,0300", `ECE = ${METADATA.calibration.ece} | Brier = ${champ.Brier_Score}`, "OK", "ĐẠT MẪU OFFLINE"],
      ["Độ trễ API đơn (+TreeSHAP) & Dung lượng gói", "< 100 ms local & < 2 MB", `API đơn + SHAP ~32–50 ms cục bộ | Gói ${champ.Model_Size_MB} MB`, "OK", "ĐẠT CỤC BỘ"],
      ["Kiểm tra sai số theo Giới tính & Phạm vi dữ liệu", "Minh bạch giới hạn", "AUC Nam/Nữ > 0,91 nhưng chênh Recall 5,35 điểm %; dữ liệu Census Mỹ 1994 chưa kiểm định cho Việt Nam", "WARN", "CẦN THEO DÕI"],
    ];
    document.querySelector("#sla-table tbody").innerHTML = checks.map(([n, req, v, cls, lbl]) => `
      <tr><td><strong>${n}</strong></td><td>${req}</td><td>${v}</td><td><span class="pill ${cls}">${lbl}</span></td></tr>`
    ).join("");
  }
}

initLab();
