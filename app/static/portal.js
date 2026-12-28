/* ==========================================================================
   PaySense AI — Client Controller
   Strict P0 Separation: Standard Classification (t=0.50) vs Illustrative Campaign Decision
   ========================================================================== */

let PORTAL_META = null;
let CURRENT_PROFILE = null;
let CURRENT_RESULT = null;
let CURRENT_NAME = "Trần Hải Đăng";
let CURRENT_IS_DEMO_NAME = true;
let CURRENT_NOTE = "Mẫu >50K";
let CURRENCY = "USD";
const VND_RATE = 25000;
let SIM_TIMER = null;
let LAST_SIM_PROFILE = null;
let LAST_BATCH_SOURCE = null; // "sample" | null
let LAST_BATCH_DATA = null;

// Versioned history key (v2 stores explicit t=0.50 standard label + separate campaign selection)
const HISTORY_STORAGE_KEY = "paysense_history_v2";
let HISTORY = loadHistorySafe();

function loadHistorySafe() {
  try {
    const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((h) => h && h.label_std && h.profile) : [];
  } catch {
    return [];
  }
}

const NUM_FIELDS = new Set(["age", "education_num", "capital_gain", "capital_loss", "hours_per_week"]);

const EDU_VI = {
  16: "Tiến sĩ (mã 16)", 15: "Chuyên ngành (mã 15)", 14: "Thạc sĩ (mã 14)", 13: "Đại học (mã 13)",
  12: "CĐ Học thuật (mã 12)", 11: "CĐ Nghề (mã 11)", 10: "Đang học ĐH (mã 10)", 9: "THPT (mã 9)",
  8: "Lớp 12 (mã 8)", 7: "Lớp 11 (mã 7)", 6: "Lớp 10 (mã 6)", 5: "Lớp 9 (mã 5)",
};

const OCC_VI = {
  "Exec-managerial": "Quản lý điều hành",
  "Prof-specialty": "Chuyên gia / Kỹ sư",
  "Tech-support": "Hỗ trợ kỹ thuật",
  "Protective-serv": "Dịch vụ an ninh",
  "Sales": "Kinh doanh / Bán hàng",
  "Craft-repair": "Kỹ thuật sửa chữa",
  "Transport-moving": "Vận tải / Logistics",
  "Adm-clerical": "Hành chính văn phòng",
  "Machine-op-inspct": "Vận hành máy móc",
  "Farming-fishing": "Nông lâm ngư nghiệp",
  "Handlers-cleaners": "Bốc xếp / Vệ sinh",
  "Other-service": "Dịch vụ phổ thông",
  "Priv-house-serv": "Giúp việc gia đình",
  "Armed-Forces": "Quân đội",
  "Unknown": "Chưa khai báo",
};

const MAR_VI = {
  "Married-civ-spouse": "Đã kết hôn",
  "Married-AF-spouse": "Kết hôn (Quân đội)",
  "Never-married": "Độc thân",
  "Divorced": "Đã ly hôn",
  "Separated": "Ly thân",
  "Widowed": "Góa",
  "Married-spouse-absent": "Kết hôn sống xa",
};

const CHECK_SVG = `<svg class="ico ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`;

function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function fmtMoney(usd, showSign = false, decimals = 0) {
  const n = Number(usd) || 0;
  const sign = showSign ? (n >= 0 ? "+" : "-") : (n < 0 ? "-" : "");
  const abs = Math.abs(n);
  if (CURRENCY === "VND") {
    const vnd = Math.round(abs * VND_RATE);
    if (vnd >= 1_000_000_000) return `${sign}${(vnd / 1e9).toFixed(2)} tỷ VND`;
    if (vnd >= 1_000_000) return `${sign}${(vnd / 1e6).toFixed(1)} tr VND`;
    return `${sign}${vnd.toLocaleString("vi-VN")} VND`;
  }
  return `${sign}$${abs.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

function setCurrency(curr) {
  CURRENCY = curr;
  document.querySelectorAll(".curr-btn").forEach((b) => b.classList.toggle("active", b.dataset.curr === curr));
  if (CURRENT_PROFILE && CURRENT_RESULT) {
    renderOverview(CURRENT_PROFILE, CURRENT_RESULT);
    updateSimLabels();
    if (LAST_SIM_PROFILE) runSimulation();
  }
  if (LAST_BATCH_DATA) {
    renderPortalBatch(LAST_BATCH_DATA);
  }
}

function getTheme() {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

function setTheme(theme) {
  const mode = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", mode);
  localStorage.setItem("paysense_theme_v2", mode);
  document.querySelectorAll(".theme-btn").forEach((b) => b.classList.toggle("active", b.dataset.themeVal === mode));
  if (CURRENT_PROFILE && CURRENT_RESULT) {
    renderOverview(CURRENT_PROFILE, CURRENT_RESULT);
  }
}

function switchView(name) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  const el = document.getElementById("view-" + name);
  if (el) el.classList.add("active");
  if (name === "simulator") syncSimulatorFromCurrent();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function togglePillar(btn) {
  btn.setAttribute("aria-expanded", String(btn.getAttribute("aria-expanded") !== "true"));
}

function goStep(step) {
  document.querySelectorAll(".step-tab").forEach((t) => t.classList.toggle("active", Number(t.dataset.step) === step));
  document.querySelectorAll(".step-pane").forEach((p, idx) => p.classList.toggle("active", idx + 1 === step));
}

function syncProfitMode(checked) {
  const a = document.getElementById("ov-profit-opt");
  const b = document.getElementById("assess-profit-opt");
  if (a) a.checked = checked;
  if (b) b.checked = checked;
}

async function toggleProfitMode() {
  const checked = document.getElementById("ov-profit-opt").checked;
  syncProfitMode(checked);
  if (CURRENT_PROFILE) {
    await runPredictAndRender(CURRENT_PROFILE, CURRENT_NAME, CURRENT_NOTE, false, CURRENT_IS_DEMO_NAME);
  }
}

/* ==========================================================================
   INIT & PRESETS
   ========================================================================== */
async function initPortal() {
  setTheme(getTheme());
  renderHistoryTable();
  const form = document.getElementById("salary-form");
  form.addEventListener("input", () => { updateLiveSummary(); hideAssessError(); });
  form.addEventListener("submit", onAssessSubmit);

  try {
    const res = await fetch("/api/metrics");
    if (!res.ok) return;
    PORTAL_META = await res.json();
    const bench = PORTAL_META.benchmark_15 || [];
    const champ = bench.find((b) => b.Version === PORTAL_META.champion_version) || bench[bench.length - 1];
    const pill = document.getElementById("sidebar-model-pill");
    if (pill && champ) {
      pill.innerHTML = `<span class="live-dot" aria-hidden="true"></span><span>XGBoost ${escapeHtml(champ.Version)} · ${(champ.Accuracy * 100).toFixed(2)}%</span>`;
    }
    await loadQuickPreset("Affluent", false);
  } catch (err) {
    console.error("Init error:", err);
  }
}

function setActivePreset(key) {
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.preset === key));
}

function populateForm(profile, displayName) {
  const form = document.getElementById("salary-form");
  form.elements["Customer_Name"].value = displayName;
  Object.entries(profile).forEach(([k, v]) => {
    const el = form.elements[k];
    if (el) el.value = v;
  });
  updateLiveSummary();
}

function readFormProfile() {
  const form = document.getElementById("salary-form");
  const fd = new FormData(form);
  const prof = {};
  for (const [k, v] of fd.entries()) {
    if (k === "Customer_Name") continue;
    prof[k] = NUM_FIELDS.has(k) ? Number(v) : v;
  }
  return { name: (form.elements["Customer_Name"].value || "Hồ sơ đầu vào").trim(), profile: prof };
}

function updateLiveSummary() {
  const { profile } = readFormProfile();
  const comp = Math.max(0, (profile.age || 30) - (profile.education_num || 10) - 6);
  const netCap = (profile.capital_gain || 0) - (profile.capital_loss || 0);
  document.getElementById("live-exp").textContent = `${comp}`;
  document.getElementById("live-hrs").textContent = `${profile.hours_per_week || 40} giờ`;
  document.getElementById("live-cap").textContent = fmtMoney(netCap, netCap !== 0);
  document.getElementById("live-mar").textContent = MAR_VI[profile.marital_status] || profile.marital_status;
}

async function loadQuickPreset(key, saveHist = true) {
  if (!PORTAL_META?.presets?.[key]) return;
  const names = { Affluent: "Trần Hải Đăng", Borderline: "Phạm Minh Châu", Standard: "Lê Anh Tuấn" };
  const notes = {
    Affluent: "Hồ sơ mẫu — Nhóm >50K",
    Borderline: "Hồ sơ mẫu — Vùng ranh giới (p≈38%)",
    Standard: "Hồ sơ mẫu — Nhóm ≤50K",
  };
  setActivePreset(key);
  const prof = { ...PORTAL_META.presets[key] };
  populateForm(prof, names[key]);
  await runPredictAndRender(prof, names[key], notes[key], saveHist, true);
}

async function loadRandomCustomer() {
  setActivePreset("Random");
  try {
    const res = await fetch("/api/random-test-case?label=ALL");
    if (!res.ok) return;
    const data = await res.json();
    const nm = `Hồ sơ Holdout ${data.record_id}`;
    const note = `Tập Holdout US Census 1994 · Nhãn thực tế: ${data.actual_label}`;
    populateForm(data.profile, nm);
    await runPredictAndRender(data.profile, nm, note, true, false);
  } catch (err) {
    console.error("Random customer failed:", err);
  }
}

/* ==========================================================================
   VALIDATION & API CALL
   ========================================================================== */
function showAssessError(msg) {
  const b = document.getElementById("assess-error");
  b.textContent = msg;
  b.className = "alert-banner error";
}
function hideAssessError() {
  const b = document.getElementById("assess-error");
  b.textContent = "";
  b.className = "alert-banner";
  document.querySelectorAll("#salary-form .input-invalid").forEach((el) => el.classList.remove("input-invalid"));
}

function validateForm() {
  const form = document.getElementById("salary-form");
  const checks = [
    { name: "age", min: 17, max: 90, step: 1, msg: "Độ tuổi phải từ 17 đến 90" },
    { name: "hours_per_week", min: 1, max: 99, step: 2, msg: "Số giờ làm/tuần phải từ 1 đến 99" },
    { name: "capital_gain", min: 0, max: 99999, step: 3, msg: "Lãi đầu tư phải từ 0 đến 99.999 USD" },
    { name: "capital_loss", min: 0, max: 5000, step: 3, msg: "Lỗ đầu tư phải từ 0 đến 5.000 USD" },
  ];
  hideAssessError();
  for (const c of checks) {
    const el = form.elements[c.name];
    const v = Number(el?.value);
    if (!el || el.value === "" || Number.isNaN(v) || v < c.min || v > c.max) {
      goStep(c.step);
      if (el) { el.classList.add("input-invalid"); el.focus(); }
      showAssessError(`Dữ liệu chưa hợp lệ ở Bước ${c.step}: ${c.msg}.`);
      return false;
    }
  }
  return true;
}

async function callPredictAPI(profile, profitOpt) {
  const res = await fetch("/api/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...profile, profit_optimal_mode: profitOpt }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(typeof err.detail === "string" ? err.detail : `HTTP ${res.status}`);
  }
  return await res.json();
}

async function onAssessSubmit(e) {
  e.preventDefault();
  if (!validateForm()) return;
  const btn = document.getElementById("btn-submit-assess");
  btn.disabled = true;
  btn.textContent = "Đang phân lớp...";
  const { name, profile } = readFormProfile();
  setActivePreset("");
  try {
    const ok = await runPredictAndRender(profile, name, "Hồ sơ nhập trực tiếp", true, true);
    if (ok) switchView("overview");
  } finally {
    btn.disabled = false;
    btn.textContent = "Dự đoán nhóm thu nhập";
  }
}

async function runPredictAndRender(profile, displayName, sourceNote, saveHist = true, isDemoName = true) {
  const profitOpt = document.getElementById("ov-profit-opt").checked;
  try {
    const res = await callPredictAPI(profile, profitOpt);
    CURRENT_PROFILE = { ...profile };
    CURRENT_RESULT = res;
    CURRENT_NAME = displayName;
    CURRENT_IS_DEMO_NAME = isDemoName;
    CURRENT_NOTE = sourceNote;

    renderOverview(profile, res);

    if (saveHist) {
      const cd = res.campaign_decision || {};
      HISTORY.unshift({
        time: new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
        name: displayName,
        prob: res.income_score_0_100,
        label_std: res.predicted_label,
        campaign_selected: Boolean(cd.selected),
        campaign_mode: cd.mode || (profitOpt ? "bayes" : "standard"),
        tier: res.campaign_tier?.tier_code || "MASS",
        profile: { ...profile },
      });
      HISTORY = HISTORY.slice(0, 12);
      localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(HISTORY));
      renderHistoryTable();
    }
    return true;
  } catch (err) {
    showAssessError(`Không thể dự đoán: ${err.message}`);
    return false;
  }
}

/* ==========================================================================
   RENDER OVERVIEW (STRICTLY DECOUPLED STANDARD LABEL VS CAMPAIGN DECISION)
   ========================================================================== */
function renderOverview(p, res) {
  const prob = res.probabilities.high_50k;
  const pct = (prob * 100).toFixed(1);
  const lowPct = (res.probabilities.low_50k * 100).toFixed(1);
  // P0: predicted_label ALWAYS uses standard t = 0.50
  const isHighStd = res.predicted_label === ">50K";
  const cd = res.campaign_decision || {
    selected: false,
    threshold: 0.5,
    mode: "standard",
    expected_profit_if_contacted_usd: res.campaign_tier?.expected_profit_usd ?? 0,
  };

  document.getElementById("ctx-name").textContent = CURRENT_NAME;
  const demoPill = document.getElementById("ctx-demo-note");
  if (demoPill) {
    demoPill.textContent = CURRENT_IS_DEMO_NAME ? "Tên hiển thị minh họa" : "Mã hồ sơ Holdout";
  }
  const avEl = document.getElementById("ctx-avatar");
  if (avEl) {
    const words = String(CURRENT_NAME || "P").trim().split(/\s+/);
    avEl.textContent = (words[words.length - 1] || "P").charAt(0).toUpperCase();
  }
  const stdBadge = document.getElementById("ctx-std-badge");
  if (stdBadge) {
    stdBadge.textContent = `Nhãn chuẩn (t=0,50): ${res.predicted_label}`;
    stdBadge.className = `std-class-badge ${isHighStd ? "HIGH" : "LOW"}`;
  }
  document.getElementById("ctx-meta").textContent =
    `${p.age} tuổi · ${OCC_VI[p.occupation] || p.occupation} · ${EDU_VI[p.education_num] || "Mã " + p.education_num} · ${MAR_VI[p.marital_status] || p.marital_status} · ${CURRENT_NOTE}`;
  document.getElementById("ov-latency").textContent = `Phản hồi ${res.latency_ms} ms`;

  // Precision SVG Dial — ALWAYS reflects fixed t=0.50 standard classification
  const isDark = getTheme() === "dark";
  const arcLen = 377;
  const offset = (arcLen * (1 - prob)).toFixed(1);
  const arcColor = isHighStd
    ? (isDark ? "#99d3ba" : "#003426")
    : (isDark ? "#8a938d" : "#65716b");
  const arcEl = document.getElementById("gauge-arc");
  arcEl.setAttribute("stroke-dashoffset", offset);
  arcEl.style.strokeDashoffset = offset;
  arcEl.setAttribute("stroke", arcColor);
  arcEl.style.stroke = arcColor;

  const theta = Math.PI * (1 - prob);
  const dx = (150 + 120 * Math.cos(theta)).toFixed(1);
  const dy = (148 - 120 * Math.sin(theta)).toFixed(1);
  const dotEl = document.getElementById("gauge-dot");
  dotEl.setAttribute("cx", dx);
  dotEl.setAttribute("cy", dy);
  dotEl.setAttribute("stroke", arcColor);

  document.getElementById("ov-prob-num").textContent = `${pct}%`;
  const lblEl = document.getElementById("ov-label-txt");
  lblEl.textContent = isHighStd ? "Nhãn chuẩn (t=0,50): >50K USD/năm" : "Nhãn chuẩn (t=0,50): ≤50K USD/năm";
  lblEl.setAttribute("fill", arcColor);

  const chip = document.getElementById("ov-tier-chip");
  chip.className = `tier-chip ${isHighStd ? "HIGH" : "LOW"}`;
  chip.textContent = isHighStd ? "Kết quả phân lớp (t=0,50): >50K USD/năm" : "Kết quả phân lớp (t=0,50): ≤50K USD/năm";

  document.getElementById("ov-mode-chip").textContent = `Ngưỡng chuẩn ${(res.classification_threshold ?? 0.5).toFixed(2).replace(".", ",")}`;
  document.getElementById("ov-score-100").textContent = `${Number(res.income_score_0_100).toFixed(1)} / 100`;

  document.getElementById("pb-high").style.width = `${pct}%`;
  document.getElementById("pb-low").style.width = `${lowPct}%`;
  document.getElementById("p-high-val").textContent = `${pct}%`;
  document.getElementById("p-low-val").textContent = `${lowPct}%`;

  // Col 3: Illustrative Campaign Extension (changes independently when toggling Bayes!)
  const ct = res.campaign_tier;
  const ci = res.career_indicators;
  const decPanel = document.getElementById("decision-panel");
  decPanel.className = `decision-card col-decision ${ct.tier_code}`;

  const selPill = document.getElementById("dec-selected-pill");
  selPill.className = `dec-decision-pill ${cd.selected ? "YES" : "NO"}`;
  selPill.textContent = cd.selected ? "Chọn tiếp cận: Có" : "Chọn tiếp cận: Không";

  document.getElementById("dec-tier-code").textContent = ct.tier_code;
  document.getElementById("dec-title").textContent = cd.selected
    ? `Được chọn tiếp cận (${ct.tier_code})`
    : `Không chọn tiếp cận ở ngưỡng này (${ct.tier_code})`;
  document.getElementById("dec-desc").textContent = ct.tier_action;

  const cThreshPct = (cd.threshold * 100).toFixed(2).replace(".", ",");
  document.getElementById("dec-thresh").textContent =
    cd.mode === "bayes" ? `${cThreshPct}% (Bayes)` : `${cThreshPct}% (Chuẩn)`;
  document.getElementById("dec-roi-val").textContent =
    `${fmtMoney(cd.expected_profit_if_contacted_usd, true, 2)} / KH`;
  document.getElementById("dec-channel").textContent = ct.recommended_channel;
  const occMed = ci.occ_ref_median_usd ?? ci.bls_median_usd;
  const occRatio = ci.occ_ref_ratio_50k ?? ci.bls_ratio_50k;
  document.getElementById("dec-bls").textContent = `${fmtMoney(occMed)} (${occRatio}×)`;

  // Col 2: Live TreeSHAP split (invariant to Bayes toggle)
  renderShapSplit(res.shap_top_factors || []);

  // Row 2: 6 Feature Groups
  renderPillars(p, ci);

  // Row 3: Observational Profile Interpretations
  const notes = res.profile_interpretations || res.recommendations || [];
  document.getElementById("ov-rec-list").innerHTML = notes
    .map((r) => `<li><span class="rec-ico" aria-hidden="true">${CHECK_SVG}</span><span>${escapeHtml(r)}</span></li>`)
    .join("");
}

function renderShapSplit(factors) {
  const up = factors.filter((f) => f.shap_value >= 0).sort((a, b) => b.shap_value - a.shap_value).slice(0, 4);
  const down = factors.filter((f) => f.shap_value < 0).sort((a, b) => a.shap_value - b.shap_value).slice(0, 4);
  const maxAbs = Math.max(...factors.map((f) => Math.abs(f.shap_value)), 0.05);

  const mkCol = (items, dir) => {
    if (!items.length) return `<p style="font-size:0.77rem; color:var(--muted);">Không có đặc trưng nổi bật ở chiều này.</p>`;
    return items.map((f) => {
      const w = Math.min(100, (Math.abs(f.shap_value) / maxAbs) * 100);
      const sign = f.shap_value >= 0 ? "+" : "";
      return `<div class="driver-row">
        <div class="driver-head">
          <span class="driver-name" title="${escapeHtml(f.label_vi)}">${escapeHtml(f.label_vi)}</span>
          <span class="driver-val ${dir} tabular">${sign}${f.shap_value.toFixed(2)}</span>
        </div>
        <div class="driver-track"><div class="driver-fill ${dir}" style="width:${w.toFixed(0)}%"></div></div>
      </div>`;
    }).join("");
  };
  document.getElementById("shap-helping").innerHTML = mkCol(up, "up");
  document.getElementById("shap-hurting").innerHTML = mkCol(down, "down");
}

function setPillar(id, val, stTxt, stCls, barPct, sub, tip) {
  document.getElementById(`pm-${id}-val`).textContent = val;
  const st = document.getElementById(`pm-${id}-st`);
  st.textContent = stTxt; st.className = `st-pill ${stCls}`;
  const bar = document.getElementById(`pm-${id}-bar`);
  bar.style.width = `${Math.max(10, Math.min(100, barPct))}%`; bar.className = `pc-bar-fill ${stCls}`;
  document.getElementById(`pm-${id}-sub`).textContent = sub;
  document.getElementById(`pm-${id}-tip`).textContent = tip;
}

function renderPillars(p, ci) {
  const edu = Number(p.education_num) || 10;
  const eduSt = edu >= 13 ? ["Nhóm mã cao", "high"] : edu >= 10 ? ["Trung bình", "mid"] : ["Nhóm mã thấp", "low"];
  setPillar("edu", EDU_VI[edu] || `Mã ${edu}`, eduSt[0], eduSt[1], (edu / 16) * 100, `Mã bậc học thứ tự ${edu}/16`,
    "education-num là mã bậc học thứ tự từ 1 đến 16 (không đồng nhất số năm đi học). Trong mẫu US Census 1994, nhóm mã ≥ 13 có tỷ lệ quan sát >50K là 48,5% so với 16,1% ở nhóm mã < 13.");

  const isMar = p.marital_status === "Married-civ-spouse" || p.marital_status === "Married-AF-spouse";
  setPillar("mar", MAR_VI[p.marital_status] || p.marital_status, isMar ? "Tỷ lệ >50K cao" : "Nhóm khác", isMar ? "high" : "low", isMar ? 88 : 34,
    `Vai trò hộ: ${p.relationship}`,
    "Tương tác Hôn nhân × Mã học vấn và Hôn nhân × Độ tuổi đóng góp mạnh nhất theo TreeSHAP: nhóm đã kết hôn trong mẫu Census 1994 có tỷ lệ >50K là 44,7% (tương quan quan sát, không phải nhân quả).");

  const occRatio = ci.occ_ref_ratio_50k ?? ci.bls_ratio_50k ?? 1.0;
  const occMed = ci.occ_ref_median_usd ?? ci.bls_median_usd ?? 46500;
  const occSt = occRatio >= 1.5 ? ["Tham chiếu cao", "high"] : occRatio >= 1.0 ? ["≥ $50K tham chiếu", "mid"] : ["< $50K tham chiếu", "low"];
  setPillar("occ", `${occRatio}× $50K`, occSt[0], occSt[1], Math.min(100, occRatio * 45),
    `${OCC_VI[p.occupation] || p.occupation} (${fmtMoney(occMed)})`,
    "Mức tham chiếu nghề — chưa xác minh nguồn: đây là bảng hằng số tham chiếu tĩnh ánh xạ theo 14 nhóm nghề Census 1994, không phải dự báo mức lương cá nhân.");

  const cg = Number(p.capital_gain) || 0;
  const cl = Number(p.capital_loss) || 0;
  const capSt = cg >= 5000 ? ["Capital Gain cao", "high"] : (cg > 0 || cl > 0) ? ["Có phát sinh", "mid"] : ["Bằng 0", "low"];
  setPillar("cap", fmtMoney(cg - cl, cg - cl !== 0), capSt[0], capSt[1], cg > 0 ? Math.min(100, 35 + Math.log10(cg + 1) * 14) : 12,
    `Gain: ${fmtMoney(cg)} · Loss: ${fmtMoney(cl)}`,
    "Trong mẫu Census 1994, nhóm có Capital Gain > 0 đạt tỷ lệ quan sát >50K là 61,8% (chạm trần $99.999 đạt 100%). Đây là đặc trưng quan sát của mô hình, không phải lời khuyên đầu tư.");

  const hrs = Number(p.hours_per_week) || 40;
  const hrsSt = hrs >= 45 ? [">45 giờ/tuần", "high"] : hrs >= 38 ? ["Toàn thời gian", "mid"] : ["Bán thời gian", "low"];
  setPillar("hrs", `${hrs} giờ/tuần`, hrsSt[0], hrsSt[1], Math.min(100, (hrs / 60) * 100),
    hrs > 40 ? "Trên 40 giờ/tuần" : (hrs < 35 ? "Dưới 35 giờ/tuần" : "35–40 giờ/tuần"),
    "Trong mẫu Census 1994, nhóm >50K có trung bình 45,5 giờ/tuần so với 38,8 giờ/tuần ở nhóm ≤50K.");

  const comp = ci.age_edu_composite ?? ci.est_work_experience ?? 0;
  const gdp = ci.wb_gdp_index || 0.5;
  const compSt = comp >= 15 ? ["Chỉ số cao", "high"] : comp >= 7 ? ["Trung bình", "mid"] : ["Chỉ số thấp", "low"];
  setPillar("exp", `${comp}`, compSt[0], compSt[1], Math.min(100, (comp / 35) * 100),
    `${p.native_country} (GDP tham chiếu: ${gdp})`,
    "Chỉ số tổng hợp tuổi–học vấn (tuổi − mã học vấn − 6, không phải số năm kinh nghiệm) kết hợp quốc gia gốc của cá nhân trong khảo sát Mỹ (chọn Vietnam không chuyển mô hình sang thị trường Việt Nam).");
}

/* ==========================================================================
   HISTORY (V2 — STRICTLY SEPARATES STANDARD LABEL & CAMPAIGN SELECTION)
   ========================================================================== */
function renderHistoryTable() {
  const tb = document.getElementById("history-tbody");
  if (!HISTORY.length) {
    tb.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--muted); padding:18px;">Chưa có lịch sử đánh giá.</td></tr>`;
    return;
  }
  tb.innerHTML = HISTORY.map((h, i) => `
    <tr class="hist-row" onclick="restoreHistory(${i})">
      <td class="tabular">${escapeHtml(h.time)}</td>
      <td><strong>${escapeHtml(h.name)}</strong></td>
      <td class="tabular"><strong>${Number(h.prob).toFixed(1)}%</strong></td>
      <td><span class="tag ${h.label_std === ">50K" ? "HIGH" : "LOW"}">${escapeHtml(h.label_std)}</span></td>
      <td><span class="tag ${h.campaign_selected ? "TARGET" : "MASS"}">${h.campaign_selected ? "Có" : "Không"} (${h.campaign_mode === "bayes" ? "Bayes" : "0,50"})</span></td>
    </tr>`).join("");
}

async function restoreHistory(i) {
  const h = HISTORY[i];
  if (!h) return;
  populateForm(h.profile, h.name);
  await runPredictAndRender(h.profile, h.name, `Khôi phục lúc ${h.time}`, false, true);
}

function clearHistory() {
  HISTORY = [];
  localStorage.removeItem(HISTORY_STORAGE_KEY);
  localStorage.removeItem("paysense_history_v1");
  renderHistoryTable();
}

/* ==========================================================================
   WHAT-IF INPUT EXPLORER (THỬ THAY ĐỔI HỒ SƠ)
   ========================================================================== */
function syncSimulatorFromCurrent() {
  if (!CURRENT_PROFILE || !CURRENT_RESULT) return;
  const p = CURRENT_PROFILE;
  document.getElementById("sim-age").value = Math.min(75, Math.max(18, p.age));
  document.getElementById("sim-edu").value = Math.min(16, Math.max(5, p.education_num));
  document.getElementById("sim-hrs").value = Math.min(75, Math.max(15, p.hours_per_week));
  document.getElementById("sim-cg").value = Math.min(25000, p.capital_gain || 0);
  const occSel = document.getElementById("sim-occ");
  occSel.value = Array.from(occSel.options).some((o) => o.value === p.occupation) ? p.occupation : "Prof-specialty";

  updateSimLabels();
  const pct = CURRENT_RESULT.income_score_0_100.toFixed(1) + "%";
  document.getElementById("sim-cur-prob").textContent = pct;
  document.getElementById("sim-new-prob").textContent = pct;
  const isHi = CURRENT_RESULT.predicted_label === ">50K";
  const curL = document.getElementById("sim-cur-lbl");
  curL.textContent = CURRENT_RESULT.predicted_label; curL.className = `tag ${isHi ? "HIGH" : "LOW"}`;
  const newL = document.getElementById("sim-new-lbl");
  newL.textContent = CURRENT_RESULT.predicted_label; newL.className = `tag ${isHi ? "HIGH" : "LOW"}`;

  const cd = CURRENT_RESULT.campaign_decision || {};
  document.getElementById("sim-selected").textContent = cd.selected ? "Có (Chọn tiếp cận)" : "Không";
  document.getElementById("sim-roi").textContent = fmtMoney(cd.expected_profit_if_contacted_usd ?? 0, true, 2);
  document.getElementById("sim-tier").textContent = CURRENT_RESULT.campaign_tier?.tier_code || "--";
  document.getElementById("sim-cthresh").textContent =
    cd.mode === "bayes" ? `${(cd.threshold * 100).toFixed(2)}% (Bayes)` : "50,00% (Chuẩn)";

  const b = document.getElementById("sim-delta-banner");
  b.className = "sim-delta";
  b.textContent = "Kéo thanh trượt hoặc chọn một tổ hợp thử nghiệm để xem xác suất P(>50K) thay đổi theo điểm phần trăm.";
  LAST_SIM_PROFILE = { ...CURRENT_PROFILE };
}

function updateSimLabels() {
  document.getElementById("sim-age-val").textContent = `${document.getElementById("sim-age").value} tuổi`;
  const eduV = Number(document.getElementById("sim-edu").value);
  document.getElementById("sim-edu-val").textContent = EDU_VI[eduV] || `Mã ${eduV}`;
  document.getElementById("sim-hrs-val").textContent = `${document.getElementById("sim-hrs").value} giờ/tuần`;
  document.getElementById("sim-cg-val").textContent = fmtMoney(document.getElementById("sim-cg").value);
  const occV = document.getElementById("sim-occ").value;
  document.getElementById("sim-occ-val").textContent = OCC_VI[occV] || occV;
}

function applySimScenario(sc) {
  if (!CURRENT_PROFILE) return;
  if (sc === "masters") {
    document.getElementById("sim-edu").value = 14;
  } else if (sc === "manager") {
    document.getElementById("sim-occ").value = "Exec-managerial";
  } else if (sc === "overtime") {
    document.getElementById("sim-hrs").value = 50;
  } else if (sc === "invest") {
    document.getElementById("sim-cg").value = 7500;
  }
  onSimChange();
}

function onSimChange() {
  updateSimLabels();
  clearTimeout(SIM_TIMER);
  SIM_TIMER = setTimeout(runSimulation, 220);
}

async function runSimulation() {
  if (!CURRENT_PROFILE || !CURRENT_RESULT) return;
  const simProf = {
    ...CURRENT_PROFILE,
    age: Number(document.getElementById("sim-age").value),
    education_num: Number(document.getElementById("sim-edu").value),
    hours_per_week: Number(document.getElementById("sim-hrs").value),
    capital_gain: Number(document.getElementById("sim-cg").value),
    occupation: document.getElementById("sim-occ").value,
  };
  LAST_SIM_PROFILE = simProf;
  const profitOpt = document.getElementById("ov-profit-opt").checked;

  try {
    const res = await callPredictAPI(simProf, profitOpt);
    const oldP = CURRENT_RESULT.income_score_0_100;
    const newP = res.income_score_0_100;
    const delta = newP - oldP;

    document.getElementById("sim-new-prob").textContent = `${newP.toFixed(1)}%`;
    const newL = document.getElementById("sim-new-lbl");
    newL.textContent = res.predicted_label;
    newL.className = `tag ${res.predicted_label === ">50K" ? "HIGH" : "LOW"}`;

    const cd = res.campaign_decision || {};
    document.getElementById("sim-selected").textContent = cd.selected ? "Có (Chọn tiếp cận)" : "Không";
    document.getElementById("sim-roi").textContent = fmtMoney(cd.expected_profit_if_contacted_usd ?? 0, true, 2);
    document.getElementById("sim-tier").textContent = res.campaign_tier?.tier_code || "--";
    document.getElementById("sim-cthresh").textContent =
      cd.mode === "bayes" ? `${(cd.threshold * 100).toFixed(2)}% (Bayes)` : "50,00% (Chuẩn)";

    const b = document.getElementById("sim-delta-banner");
    if (delta > 0.05) {
      b.className = "sim-delta up";
      b.textContent = `Xác suất P(>50K) tăng +${delta.toFixed(1)} điểm phần trăm (từ ${oldP.toFixed(1)}% lên ${newP.toFixed(1)}%) · Nhãn chuẩn (t=0,50): ${res.predicted_label}.`;
    } else if (delta < -0.05) {
      b.className = "sim-delta down";
      b.textContent = `Xác suất P(>50K) giảm ${delta.toFixed(1)} điểm phần trăm (từ ${oldP.toFixed(1)}% xuống ${newP.toFixed(1)}%) · Nhãn chuẩn (t=0,50): ${res.predicted_label}.`;
    } else {
      b.className = "sim-delta";
      b.textContent = `Xác suất P(>50K) giữ ổn định quanh mức ${newP.toFixed(1)}% · Nhãn chuẩn (t=0,50): ${res.predicted_label}.`;
    }
  } catch (err) {
    console.error("Sim failed:", err);
  }
}

function resetSimulator() { syncSimulatorFromCurrent(); }

async function applySimToProfile() {
  if (!LAST_SIM_PROFILE) return;
  populateForm(LAST_SIM_PROFILE, CURRENT_NAME);
  await runPredictAndRender(LAST_SIM_PROFILE, CURRENT_NAME, "Cập nhật từ thử thay đổi hồ sơ", true, CURRENT_IS_DEMO_NAME);
  switchView("overview");
}

/* ==========================================================================
   BATCH CLASSIFICATION CSV (INDEPENDENT STANDARD LABEL & CAMPAIGN SELECTION)
   ========================================================================== */
function showBatchError(msg) {
  const el = document.getElementById("p-batch-error");
  el.textContent = msg; el.className = "alert-banner error";
}
function hideBatchError() {
  const el = document.getElementById("p-batch-error");
  el.textContent = ""; el.className = "alert-banner";
}

function onBatchBayesToggle() {
  if (LAST_BATCH_SOURCE === "sample") {
    runPortalSampleBatch();
  } else if (document.getElementById("p-batch-file")?.files?.length) {
    uploadPortalBatch();
  }
}

async function uploadPortalBatch() {
  hideBatchError();
  const inp = document.getElementById("p-batch-file");
  if (!inp.files.length) {
    showBatchError("Chưa chọn tệp CSV. Hãy chọn tệp danh sách hồ sơ trước khi chạy.");
    return;
  }
  const profitOpt = document.getElementById("p-batch-profit-opt").checked;
  const fd = new FormData();
  fd.append("file", inp.files[0]);
  try {
    const res = await fetch(`/api/predict-batch?profit_optimal_mode=${profitOpt}`, { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) { showBatchError(data.detail || "Tệp CSV thiếu cột yêu cầu."); return; }
    LAST_BATCH_SOURCE = "upload";
    LAST_BATCH_DATA = data;
    renderPortalBatch(data);
  } catch (err) {
    showBatchError(`Lỗi kết nối máy chủ: ${err.message}`);
  }
}

async function runPortalSampleBatch() {
  hideBatchError();
  const profitOpt = document.getElementById("p-batch-profit-opt").checked;
  try {
    const res = await fetch(`/api/predict-sample-batch?profit_optimal_mode=${profitOpt}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) { showBatchError(data.detail || "Không chạy được tệp mẫu."); return; }
    LAST_BATCH_SOURCE = "sample";
    LAST_BATCH_DATA = data;
    renderPortalBatch(data);
  } catch (err) {
    showBatchError(`Lỗi kết nối máy chủ: ${err.message}`);
  }
}

function renderPortalBatch(d) {
  document.getElementById("p-batch-result").style.display = "block";
  document.getElementById("p-btn-dl-batch").style.display = "inline-flex";
  const da = d.dirty_audit || {};
  const cs = d.campaign_decision_summary || {};
  const nHigh = Number(d.label_counts?.[">50K"] || 0);
  const nLow = Number(d.label_counts?.["<=50K"] || 0);
  const nSelected = Number(cs.selected_count ?? d.campaign_roi?.contacted_leads ?? 0);
  const cThreshPct = ((cs.campaign_threshold ?? d.campaign_threshold ?? 0.5) * 100).toFixed(2).replace(".", ",");

  document.getElementById("p-batch-kpis").innerHTML = `
    <div class="kpi-cell"><small>Tổng hồ sơ (${escapeHtml(d.elapsed_ms)} ms)</small><strong>${Number(d.total_rows)} hồ sơ</strong></div>
    <div class="kpi-cell"><small>Ô bẩn tự dọn ('?' &amp; khoảng trắng)</small><strong style="color:var(--primary)">${Number(da.qmark_missing_replaced ?? 0)} '?' · ${Number(da.whitespace_cells_trimmed ?? 0)} ô</strong></div>
    <div class="kpi-cell"><small>Nhãn chuẩn t=0,50 (&gt;50K / ≤50K)</small><strong style="color:var(--success)">${nHigh} &gt;50K · ${nLow} ≤50K</strong></div>
    <div class="kpi-cell"><small>Chọn tiếp cận (ngưỡng ${cThreshPct}%)</small><strong style="color:var(--accent-bright)">${nSelected} HS (Chi phí ${fmtMoney(cs.total_contact_cost_usd ?? 0)})</strong></div>
    <div class="kpi-cell"><small>Lợi nhuận ròng mô phỏng (được chọn)</small><strong style="color:var(--success)">${fmtMoney(cs.expected_net_profit_usd ?? 0, true, 2)}</strong></div>
  `;

  document.getElementById("p-batch-mode-note").textContent =
    `Chế độ hiện tại: ${d.decision_mode}. Bật/tắt ngưỡng chiến dịch Bayes giữ nguyên xác suất và cột Nhãn thu nhập (t=0,50) [${nHigh} >50K / ${nLow} ≤50K]; chỉ đổi cột Chọn tiếp cận (${nSelected} HS) và lợi nhuận ròng mô phỏng (chênh so với gọi đại trà: ${fmtMoney(cs.profit_diff_vs_mass_usd ?? 0, true, 2)}).`;

  document.querySelector("#p-batch-table tbody").innerHTML = d.preview.map((r) => `
    <tr>
      <td class="tabular">${Number(r.Row_ID)}</td>
      <td class="tabular">${Number(r.Age)}</td>
      <td>${escapeHtml(r.Education)}</td>
      <td>${escapeHtml(OCC_VI[r.Occupation_Cleaned] || r.Occupation_Cleaned)}</td>
      <td class="tabular">${Number(r.Hours_Per_Week)}h</td>
      <td class="tabular">${fmtMoney(r.Capital_Gain)}</td>
      <td class="tabular"><strong>${(Number(r.Prob_Over_50K) * 100).toFixed(1)}%</strong></td>
      <td><span class="tag ${r.Predicted_Salary === ">50K" ? "HIGH" : "LOW"}">${escapeHtml(r.Predicted_Salary)}</span></td>
      <td><span class="tag ${r.Selected_For_Campaign ? "TARGET" : "MASS"}">${r.Selected_For_Campaign ? "Có" : "Không"}</span></td>
      <td><span class="tag ${escapeHtml(r.Campaign_Tier)}">${escapeHtml(r.Campaign_Tier)}</span></td>
    </tr>`).join("");
}

initPortal();
