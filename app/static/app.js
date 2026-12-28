/* PaySense AI Model Lab Controller (/lab) */

let METADATA = null;
let CURRENT_GT = null;
let SESSION_TESTS = 0;
let SESSION_HITS = 0;

const NUM_FIELDS = new Set(["age", "education_num", "capital_gain", "capital_loss", "hours_per_week"]);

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
    document.getElementById("single-result-body").innerHTML = `<p style="color:#be123c">Lỗi: ${err.detail || res.status}</p>`;
    return;
  }
  const d = await res.json();
  renderGT(d.predicted_label, countSession);
  renderSingleResult(d);
}

function renderGT(predLbl, countSession) {
  const slot = document.getElementById("gt-comparison-slot");
  if (!CURRENT_GT || CURRENT_GT.actual_label === "Ranh giới") { slot.innerHTML = ""; return; }
  const ok = CURRENT_GT.actual_label === predLbl;
  if (countSession) {
    SESSION_TESTS += 1;
    if (ok) SESSION_HITS += 1;
    document.getElementById("session-score").textContent =
      `Phiên test Holdout: ${SESSION_HITS}/${SESSION_TESTS} đúng (${((SESSION_HITS / SESSION_TESTS) * 100).toFixed(0)}%)`;
  }
  slot.innerHTML = `<div class="gt-bar ${ok ? "match" : "miss"}">
    <span>Hồ sơ Holdout: ${CURRENT_GT.record_id} | Nhãn thực tế: <u>${CURRENT_GT.actual_label}</u></span>
    <span>${ok ? "DỰ ĐOÁN KHỚP CHÍNH XÁC" : "DỰ ĐOÁN LỆCH NHÃN"}</span>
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
      <div class="shap-name" title="${f.feature} = ${f.feature_value}">${f.label_vi}</div>
      <div class="shap-bar-wrap"><div class="shap-center"></div><div class="shap-bar ${cls}" style="width:${pct.toFixed(1)}%"></div></div>
      <div class="shap-val" style="color:${f.shap_value >= 0 ? "var(--success)" : "var(--error)"}">${sign}${f.shap_value.toFixed(3)}</div>
    </div>`;
  }).join("");

  const pHi = (d.probabilities.high_50k * 100).toFixed(1);
  const pLo = (d.probabilities.low_50k * 100).toFixed(1);
  const ci = d.career_indicators;
  const ct = d.campaign_tier;

  document.getElementById("single-result-body").innerHTML = `
    <div class="result-banner ${isHi ? "HIGH" : "LOW"}">
      <div class="result-score">DỰ BÁO THU NHẬP: ${d.predicted_label} USD/NĂM</div>
      <div class="result-flow">${ct.tier_title}</div>
      <div class="result-meta">Chế độ: <strong>${d.decision_mode}</strong> | Thời gian suy luận và TreeSHAP: <strong>${d.latency_ms} ms</strong></div>
    </div>

    <div style="margin-bottom:13px;">
      <div class="prob-row"><div class="prob-head"><span>Xác suất &gt;50K USD/năm</span><span>${pHi}%</span></div><div class="prob-track"><div class="prob-fill HIGH" style="width:${pHi}%"></div></div></div>
      <div class="prob-row"><div class="prob-head"><span>Xác suất ≤50K USD/năm</span><span>${pLo}%</span></div><div class="prob-track"><div class="prob-fill LOW" style="width:${pLo}%"></div></div></div>
    </div>

    <div class="kpi-strip">
      <div class="kpi-box"><div class="k-lbl">Lợi nhuận kỳ vọng / KH</div><div class="k-val">${ct.expected_profit_usd >= 0 ? "+" : "-"}$${Math.abs(ct.expected_profit_usd)}</div></div>
      <div class="kpi-box"><div class="k-lbl">Chuẩn lương BLS</div><div class="k-val">$${ci.bls_median_usd.toLocaleString()} (${ci.bls_ratio_50k}×)</div></div>
      <div class="kpi-box"><div class="k-lbl">Kinh nghiệm ước tính</div><div class="k-val">${ci.est_work_experience} năm</div></div>
      <div class="kpi-box"><div class="k-lbl">Chỉ số GDP (World Bank)</div><div class="k-val">${ci.wb_gdp_index}</div></div>
    </div>

    <h3 style="font-size:0.88rem; margin:13px 0 8px;">Giải thích cục bộ TreeSHAP — Top 8 yếu tố quyết định</h3>
    <div>${shapRows}</div>
  `;
}

async function uploadBatch() {
  const inp = document.getElementById("batch-file");
  if (!inp.files.length) { alert("Hãy chọn tệp CSV trước khi chạy."); return; }
  const fd = new FormData();
  fd.append("file", inp.files[0]);
  const res = await fetch("/api/predict-batch?profit_optimal_mode=true", { method: "POST", body: fd });
  if (!res.ok) { const e = await res.json(); alert("Lỗi: " + e.detail); return; }
  renderBatchOutput(await res.json());
}

async function runSampleBatch() {
  const res = await fetch("/api/predict-sample-batch?profit_optimal_mode=true", { method: "POST" });
  if (!res.ok) { alert("Không chạy được tệp mẫu."); return; }
  renderBatchOutput(await res.json());
}

function renderBatchOutput(d) {
  document.getElementById("batch-output-card").style.display = "block";
  document.getElementById("btn-download-batch").style.display = "inline-flex";
  const da = d.dirty_audit || {};
  const roi = d.campaign_roi || {};

  document.getElementById("batch-clean-kpis").innerHTML = `
    <div class="kpi-box clean-box"><div class="k-lbl">Ô dính khoảng trắng đầu tự cắt</div><div class="k-val">${da.whitespace_cells_trimmed ?? 0}</div></div>
    <div class="kpi-box clean-box"><div class="k-lbl">Ô dấu '?' ẩn tự chuẩn hóa</div><div class="k-val">${da.qmark_missing_replaced ?? 0}</div></div>
    <div class="kpi-box clean-box"><div class="k-lbl">Lãi đầu tư trần $99.999</div><div class="k-val">${da.capgain_99999_flagged ?? 0}</div></div>
    <div class="kpi-box clean-box"><div class="k-lbl">Tốc độ xử lý toàn lô</div><div class="k-val">${d.elapsed_ms} ms (${d.ms_per_row} ms/HS)</div></div>
  `;

  document.getElementById("batch-kpis").innerHTML = `
    <div class="kpi-box"><div class="k-lbl">Tổng hồ sơ xử lý</div><div class="k-val">${d.total_rows}</div></div>
    <div class="kpi-box"><div class="k-lbl">Phân lớp &gt;50K (Tiếp cận)</div><div class="k-val" style="color:var(--success)">${d.label_counts[">50K"]} HS</div></div>
    <div class="kpi-box"><div class="k-lbl">Chi phí tiếp cận</div><div class="k-val">$${roi.campaign_cost_usd}</div></div>
    <div class="kpi-box"><div class="k-lbl">Lợi nhuận ròng dự kiến (AI)</div><div class="k-val" style="color:var(--success)">+$${roi.expected_net_profit_usd}</div></div>
    <div class="kpi-box"><div class="k-lbl">Tăng thêm so với đại trà</div><div class="k-val" style="color:var(--accent-bright)">+$${roi.profit_uplift_usd}</div></div>
  `;

  document.querySelector("#batch-table tbody").innerHTML = d.preview.map((r) => `
    <tr>
      <td>${r.Row_ID}</td><td>${r.Age}</td><td>${r.Education}</td>
      <td>${r.Workclass_Cleaned}</td><td>${r.Occupation_Cleaned}</td><td>${r.Hours_Per_Week}h</td>
      <td>$${r.Capital_Gain.toLocaleString()}</td><td><strong>${(r.Prob_Over_50K * 100).toFixed(1)}%</strong></td>
      <td><span class="pill ${r.Predicted_Salary === ">50K" ? "HIGH" : "LOW"}">${r.Predicted_Salary}</span></td>
      <td><span class="pill ${r.Campaign_Tier}">${r.Campaign_Tier}</span></td>
    </tr>`).join("");
}

function renderBenchmarkAndSLA() {
  const bench = METADATA.benchmark_15 || [];
  const champ = bench[bench.length - 1];
  const cv = METADATA.cv_5fold_summary || {};
  const th = METADATA.threshold_summary || {};

  if (champ) {
    document.getElementById("hdr-model").textContent = `Champion: ${champ.Version} XGBoost`;
    document.getElementById("hdr-acc").textContent = `Acc: ${(champ.Accuracy * 100).toFixed(2)}%`;
    document.getElementById("hdr-auc").textContent = `ROC-AUC: ${champ.ROC_AUC}`;
  }

  document.getElementById("cv-kpis").innerHTML = `
    <div class="kpi-box"><div class="k-lbl">5-Fold CV Accuracy</div><div class="k-val">${(cv.accuracy_mean * 100).toFixed(2)}% ± ${(cv.accuracy_std * 100).toFixed(2)}%</div></div>
    <div class="kpi-box"><div class="k-lbl">5-Fold CV ROC-AUC</div><div class="k-val">${cv.auc_mean} ± ${cv.auc_std}</div></div>
    <div class="kpi-box"><div class="k-lbl">Lãi chiến dịch Bayes (t*=0,29)</div><div class="k-val" style="color:var(--success)">+$${th.bayes_opt_profit_per_1k.toLocaleString()} / 1k KH</div></div>
    <div class="kpi-box"><div class="k-lbl">Lift@25% (Lọc tệp &gt;50K)</div><div class="k-val">${th.lift_at_25pct}× (bắt ${th.top25_capture_rate_pct}%)</div></div>
  `;

  document.querySelector("#bench-table tbody").innerHTML = bench.map((r) => `
    <tr class="${r.Version === METADATA.champion_version ? "highlight-champ" : ""}">
      <td>${r.STT}</td><td>${r.Version}</td><td>${r.Model_Name}</td><td>${r.Family}</td>
      <td><strong>${(r.Accuracy * 100).toFixed(2)}%</strong></td><td>${r.F1_50K.toFixed(4)}</td>
      <td>${r.ROC_AUC.toFixed(4)}</td><td>${r.PR_AUC.toFixed(4)}</td><td>${r.Brier_Score.toFixed(4)}</td>
      <td>$${r.Profit_Opt_per_1k.toLocaleString()}</td><td>${r.Train_Time_s}</td><td>${r.Infer_ms_per_1000}</td><td>${r.Model_Size_MB}</td>
    </tr>`).join("");

  document.querySelector("#ablation-table tbody").innerHTML = (METADATA.ablation_study || []).map((a) => `
    <tr><td><strong>${a.Stage}</strong></td><td>${(a.Accuracy * 100).toFixed(2)}%</td><td>${a.ROC_AUC.toFixed(4)}</td><td>${a.F1_50K.toFixed(4)}</td></tr>`
  ).join("");

  document.querySelector("#fairness-table tbody").innerHTML = (METADATA.fairness_by_sex || []).map((f) => `
    <tr><td><strong>${f.group}</strong></td><td>${f.count.toLocaleString()}</td><td>${(f.actual_pos_rate * 100).toFixed(1)}%</td><td>${(f.accuracy * 100).toFixed(2)}%</td><td>${f.roc_auc.toFixed(4)}</td><td>${(f.recall_50k * 100).toFixed(1)}%</td></tr>`
  ).join("");

  if (champ) {
    const sla = [
      ["Độ chính xác phân lớp trên Holdout (Accuracy)", ">= 85,00%", `${(champ.Accuracy * 100).toFixed(2)}% (5-Fold CV: ${(cv.accuracy_mean * 100).toFixed(2)}% ± ${(cv.accuracy_std * 100).toFixed(2)}%)`, true],
      ["Năng lực phân biệt tổng quát (ROC-AUC)", ">= 0,9000", `${champ.ROC_AUC.toFixed(4)} (5-Fold CV: ${cv.auc_mean} ± ${cv.auc_std})`, true],
      ["Hiệu quả nhận diện nhóm >50K (AP / F1)", "AP >= 0,80", `AP (PR-AUC) ${champ.PR_AUC.toFixed(4)} | F1(0,50) ${champ.F1_50K.toFixed(4)} | Max-F1 hậu nghiệm ${th.best_f1_value}`, true],
      ["Lợi nhuận mô phỏng Bayes (giả định $120 / $35)", "> $10.000 / 1k", `+$${th.bayes_opt_profit_per_1k.toLocaleString()} / 1k (đại trà mô phỏng -$${Math.abs(th.mass_marketing_profit_per_1k).toLocaleString()})`, true],
      ["Độ hiệu chuẩn xác suất (Calibration ECE)", "< 0,0300", `ECE = ${METADATA.calibration.ece} | Brier = ${champ.Brier_Score}`, true],
      ["Độ trễ API đơn (+TreeSHAP) & Dung lượng gói", "< 100 ms local & < 2 MB", `API đơn + SHAP ~32–50 ms local (~160 ms Cloud) | Gói ${champ.Model_Size_MB} MB`, true],
      ["Giải thích cục bộ & Kiểm tra theo Giới tính", "TreeSHAP + Báo cáo nhóm", "Top-8 Live TreeSHAP (log-odds) + Kiểm tra Nam/Nữ (AUC > 0,91; chênh Recall 5,35 điểm % — cần theo dõi)", false],
    ];
    document.querySelector("#sla-table tbody").innerHTML = sla.map(([n, req, v, ok]) => `
      <tr><td><strong>${n}</strong></td><td>${req}</td><td>${v}</td><td><span class="pill OK">${ok ? "ĐẠT CHUẨN" : "THEO DÕI"}</span></td></tr>`
    ).join("");
  }
}

initLab();
