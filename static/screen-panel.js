// Finite-screen placement sheet + independent real-screen receipt panel.
// Self-contained companion to the main KnifeField workbench; uses the same
// /api endpoints and the existing Save machinery.
import {by, elem, request, addSelect} from "./ui.js";

const state = {library:null, sheet:null, layer:"screen-illuminance"};

function field(id) { return by(id); }

function setStatus(message, kind = "") {
  const node = field("sp-sheet-status");
  if (!node) return;
  node.className = "sp-status" + (kind ? " " + kind : "");
  node.textContent = message || "";
  node.hidden = !message;
}

function hintDistance(capture) {
  const text = ((capture?.revision || "") + " " + (capture?.title || "")).toLowerCase();
  let m = text.match(/receiver-(\d+)/);
  if (m) return Number(m[1]);
  m = text.match(/at\s+(\d+)\s*mm/);
  if (m) return Number(m[1]);
  return 25;
}

function captureItems(captures) {
  return captures.map(c => ({id:c.id, title:(c.revision ? c.revision + " · " : "") + c.title}));
}

function rangeTxt(range) {
  if (!range) return "无共同档";
  return range[0] === range[1] ? range[0] + " mm" : range[0] + "–" + range[1] + " mm";
}

async function refreshLibrary() {
  const catalog = await request("/api/library");
  state.library = catalog;
  const captures = catalog.captures || [];
  const sourceSel = field("sp-source");
  const targetSel = field("sp-target");
  addSelect(sourceSel, captureItems(captures), sourceSel.value ||
    (captures.find(c => c.revision === "source") || captures.find(c => /screen source/i.test(c.title)) || captures[0]?.id || ""));
  addSelect(targetSel, captureItems(captures), targetSel.value ||
    (captures.find(c => c.revision === "receiver-25") ||
     captures.find(c => /receiver at 25/i.test(c.title) && !/shift|masked/i.test((c.revision || "") + c.title)) ||
     captures[0]?.id || ""));
  const target = captures.find(c => c.id === targetSel.value);
  if (target) field("sp-target-distance").value = hintDistance(target);
  renderSavedSheets(catalog.saved || []);
  return catalog;
}

function renderSavedSheets(saved) {
  const box = field("sp-saved");
  box.replaceChildren();
  const sheets = saved.filter(r => r.operation === "screen-placement");
  box.append(elem("span", "已保存摆位单（点击重开，坐标读数继续用这块屏）：", "sp-muted"));
  if (!sheets.length) {
    box.append(elem("span", "暂无 — 生成后用 Save 保存。", "sp-muted"));
    return;
  }
  for (const rec of sheets) {
    const btn = elem("button", rec.label || rec.id, "button plain sp-saved-btn");
    btn.type = "button";
    btn.addEventListener("click", () => call(() => openSaved(rec.id)));
    box.append(btn);
  }
}

function adoptedOf(record) { return record?.result?.summary?.sheet?.adopted || null; }

function renderSheetTabs() {
  for (const b of field("sp-layer-tabs").children) {
    b.classList.toggle("active", b.dataset.layer === state.layer);
  }
  field("sp-map-img").src = `/api/results/${state.sheet.id}/layers/${state.layer}.png?ts=${Date.now()}`;
}

function renderSheet(record) {
  state.sheet = record;
  const adopted = adoptedOf(record);
  const sheet = record.result.summary.sheet;
  const out = field("sp-sheet-summary");
  out.replaceChildren();
  if (!adopted) { out.append(elem("p", "该结果没有摆位单载荷。", "data-note")); return; }
  const pct = v => (100 * v).toFixed(2) + "%";
  const pill = (ok, text) => elem("span", (ok ? "✓ " : "✗ ") + text, "sp-pill " + (ok ? "ok" : "bad"));
  const cards = [
    ["锁定屏距", adopted.distance_mm + " mm（整数锁位）"],
    ["屏上接收原透过光", pct(adopted.received_fraction_of_source_transmitted) + "（门槛 90%）"],
    ["落出屏边另记", pct(adopted.lost_fraction_outside_screen) + "（不归一补回）"],
    ["A 标区重心", adopted.centroid_a_mm.map(v => v.toFixed(4)).join(", ") + " mm"],
    ["B 标区重心", adopted.centroid_b_mm.map(v => v.toFixed(4)).join(", ") + " mm"],
    ["A/B 心距", adopted.centroid_distance_mm + " mm（门槛 0.24）"],
  ];
  const grid = elem("div", null, "sp-cards");
  for (const [label, value] of cards) {
    const card = elem("div", null, "sp-card");
    card.append(elem("small", label), elem("strong", value));
    grid.append(card);
  }
  out.append(grid);
  const search = sheet.rail_search;
  const pills = elem("div", null, "sp-pills");
  pills.append(pill(adopted.brightness_meets_0p90, `展演用途 D=${adopted.distance_mm} mm 光量达标`));
  pills.append(pill(adopted.centroid_distance_meets_0p24, "定位用途 A/B 心距达标"));
  pills.append(elem("span", `全轨 ${search.stops_evaluated} 档：展演可行 ${rangeTxt(search.demo_feasible_range_mm)}（${search.demo_feasible_stops_mm.length} 档）；` +
    `定位可行 ${rangeTxt(search.positioning_feasible_range_mm)}（${search.positioning_feasible_stops_mm.length} 档）；` +
    `两项兼顾：${search.both_feasible_range_mm ? rangeTxt(search.both_feasible_range_mm) : "不存在共同档"}`, "sp-pill info"));
  out.append(pills);

  const tabs = field("sp-layer-tabs");
  tabs.replaceChildren();
  for (const [id, title] of [["screen-illuminance", "全图二维照度"], ["screen-marker-a", "A 小区短闪"], ["screen-marker-b", "B 小区短闪"]]) {
    const b = elem("button", title, "button plain sp-tab");
    b.type = "button"; b.dataset.layer = id;
    b.addEventListener("click", () => { state.layer = id; renderSheetTabs(); });
    tabs.append(b);
  }
  renderSheetTabs();
  if (!field("sp-label").value) {
    const useLabel = field("sp-use").value === "positioning" ? "定位" : "展演";
    field("sp-label").value = `KnifeField 有限屏摆位单 D=${adopted.distance_mm}mm · ${useLabel}用途`;
  }
  field("sp-save-state").textContent = record.status === "saved"
    ? "已保存：" + (record.label || record.id) + "（重开与坐标读数继续用这块屏）"
    : "预览结果尚未保存";
}

async function generate() {
  const sourceId = field("sp-source").value;
  const distance = Number(field("sp-distance").value);
  const use = field("sp-use").value;
  if (!sourceId) throw new Error("先导入并选择源片 source.zip 捕获。");
  if (!Number.isInteger(distance) || distance < 5 || distance > 500) throw new Error("屏距必须是 5–500 之间的整数毫米。");
  setStatus("正在用原暗场/空场/已知倾角/正反刀口恢复 T、两轴实偏折与独立两轴角展宽，并搜索全部 496 个锁位、逐格形成二维照度…");
  const record = await request("/api/results", "POST", {
    operation: "screen-placement", capture_id: sourceId,
    options: {adopted_distance_mm: distance, adopted_use: use, cell_tolerance_i0: 0.002}
  });
  state.layer = "screen-illuminance";
  renderSheet(record);
  setStatus(`摆位单已生成（${record.id}）：D=${distance} mm，全轨搜索与二维图完成。可保存，或到第 2 步核对独立实屏。`, "ok");
}

async function saveSheet() {
  if (!state.sheet) throw new Error("先生成摆位单。");
  const label = field("sp-label").value.trim();
  if (!label) throw new Error("填写保存名称。");
  const notes = field("sp-note").value.trim();
  const record = await request(`/api/results/${state.sheet.id}/save`, "POST", {label, notes});
  state.sheet = record;
  if (record.library) { state.library = record.library; renderSavedSheets(record.library.saved || []); }
  renderSheet(record);
  setStatus("已通过已有 Save 保留原件绑定、实际屏距、21×21 屏格与采用的照度分布。", "ok");
}

async function openSaved(id) {
  const record = await request("/api/results/" + id);
  state.layer = "screen-illuminance";
  renderSheet(record);
  const adopted = adoptedOf(record);
  if (adopted) field("sp-distance").value = adopted.distance_mm;
  setStatus("已重开保存的摆位单 " + id + "。", "ok");
}

function drawDiffCanvas(canvas, grid, tol) {
  const n = 21, cell = 20, pad = 26;
  canvas.width = pad + n * cell + 8;
  canvas.height = pad + n * cell + 8;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#10131d"; ctx.fillRect(0, 0, canvas.width, canvas.height);
  let scale = tol;
  for (const row of grid) for (const v of row) if (v !== null && Math.abs(v) > scale) scale = Math.abs(v);
  ctx.font = "9px monospace"; ctx.fillStyle = "#8996af";
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const v = grid[r][c];
    const x = pad + c * cell, y = pad + r * cell;
    if (v === null) {
      ctx.fillStyle = "#3a3f52"; ctx.fillRect(x + 1, y + 1, cell - 2, cell - 2);
      ctx.fillStyle = "#c7cede"; ctx.fillText("?", x + 6, y + 14);
    } else {
      const a = Math.min(1, Math.abs(v) / scale);
      const over = Math.abs(v) > tol;
      let color;
      if (Math.abs(v) <= tol) color = `rgba(144,215,207,${0.05 + 0.22 * a})`;
      else if (v > 0) color = `rgba(255,110,110,${0.25 + 0.65 * a})`;
      else color = `rgba(110,170,255,${0.25 + 0.65 * a})`;
      ctx.fillStyle = color; ctx.fillRect(x + 1, y + 1, cell - 2, cell - 2);
      if (over) { ctx.strokeStyle = "#ffd166"; ctx.lineWidth = 1.4; ctx.strokeRect(x + 1.5, y + 1.5, cell - 3, cell - 3); }
    }
  }
  ctx.fillStyle = "#8996af";
  for (let i = 0; i < n; i += 5) {
    ctx.fillText(String(i), pad + i * cell + 6, pad - 7);
    ctx.fillText(String(i), 5, pad + i * cell + 13);
  }
  ctx.fillStyle = "#c7cede";
  ctx.fillText("column →", pad + n * cell - 52, canvas.height - 6);
  return scale;
}

function cmpCard(title, cmp) {
  const card = elem("div", null, "sp-cmp");
  const head = elem("div", null, "sp-cmp-head");
  head.append(elem("strong", title + " · " + cmp.frame_id),
    elem("span", cmp.passes_cell_tolerance ? "sp-pill ok" : "sp-pill bad",
      cmp.passes_cell_tolerance ? `全部 ${cmp.cells_checked} 格 ≤ ${cmp.tolerance_i0} I0` : `${cmp.cells_over_tolerance} 格超差`));
  card.append(head);
  const rows = [
    ["核对格数", `${cmp.cells_checked} / ${cmp.cells_total}`],
    ["待补/遮罩格", String(cmp.cells_pending_unknown)],
    ["最大 |Δ| (I0)", String(cmp.max_abs_difference_i0)],
    ["RMS Δ (I0)", String(cmp.rms_difference_i0)],
    ["实测 Σ I0·格", String(cmp.observed_sum_i0_cells)],
    ["预测 Σ I0·格", String(cmp.predicted_sum_i0_cells)],
  ];
  const rg = elem("div", null, "sp-readrows");
  for (const [k, v] of rows) rg.append(elem("div", null, "sp-readrow", `${k}: ${v}`));
  card.append(rg);
  if (cmp.pending_cells.length) {
    const p = elem("details");
    p.append(elem("summary", `待补单元格 ${cmp.pending_cells.length} 个（独立遮罩/标志，先待补，不用计划图补实照）`));
    const t = elem("table", null, "data-table");
    t.innerHTML = "<thead><tr><th>row</th><th>col</th><th>x mm</th><th>y mm</th><th>原因</th></tr></thead>";
    const tb = elem("tbody");
    for (const cell of cmp.pending_cells.slice(0, 60)) {
      const tr = elem("tr");
      for (const v of [cell.row, cell.column, cell.x_mm, cell.y_mm, cell.reason]) tr.append(elem("td", String(v)));
      tb.append(tr);
    }
    t.append(tb);
    const wrap = elem("div", null, "data-table-wrap"); wrap.append(t); p.append(wrap); card.append(p);
  }
  if (cmp.failures.length) {
    const t = elem("table", null, "data-table");
    t.innerHTML = "<thead><tr><th>row</th><th>col</th><th>x mm</th><th>y mm</th><th>pred</th><th>obs</th><th>Δ</th></tr></thead>";
    const tb = elem("tbody");
    for (const f of cmp.failures.slice(0, 40)) {
      const tr = elem("tr");
      for (const v of [f.row, f.column, f.x_mm, f.y_mm, f.predicted_i0, f.observed_i0, f.difference_i0])
        tr.append(elem("td", String(v)));
      tb.append(tr);
    }
    t.append(tb);
    const wrap = elem("div", null, "data-table-wrap"); wrap.append(t);
    card.append(elem("p", "超差格及毫米位置（错位/错距原图不得被总光量相同收下）：", "data-note"), wrap);
  } else if (cmp.worst_cells.length) {
    const w = cmp.worst_cells[0];
    card.append(elem("p", `最差格 (row ${w.row}, col ${w.column}；x=${w.x_mm}, y=${w.y_mm} mm)：|Δ|=${w.abs_difference_i0} I0。`, "data-note"));
  }
  return card;
}

function renderReceipt(r) {
  const box = field("sp-receipt-out");
  box.replaceChildren();
  const banner = elem("div", "sp-banner " + (r.confirmation_status === "confirmed" ? "ok"
    : r.confirmation_status === "not_confirmed" ? "bad" : "warn"), r.confirmation);
  box.append(banner);
  const meta = elem("div", null, "sp-cards");
  for (const [k, v] of [
    ["摆位单锁距", r.adopted_distance_mm + " mm"],
    ["实屏工卡声明锁距", r.declared_actual_distance_mm ?? "—"],
    ["屏距与摆位单一致", r.distance_matches_sheet === null ? "未提供" : r.distance_matches_sheet ? "是" : "否"],
    ["实屏网格与工卡一致", r.target_capture.grid_compatible_with_work_card ? "是" : "否"],
    ["逐格回执总判定", r.overall_cell_receipt_pass ? "通过" : "不通过"],
  ]) {
    const c = elem("div", null, "sp-card"); c.append(elem("small", k), elem("strong", String(v))); meta.append(c);
  }
  box.append(meta);
  const cmpGrid = elem("div", null, "sp-cmp-grid");
  cmpGrid.append(cmpCard("全图 screen-full", r.full));
  cmpGrid.append(cmpCard("A 短闪 screen-a", r.marker_a));
  cmpGrid.append(cmpCard("B 短闪 screen-b", r.marker_b));
  box.append(cmpGrid);

  const cen = r.centroids;
  const cenCard = elem("div", null, "sp-cmp");
  cenCard.append(elem("strong", "两标区光量重心（测头按各自屏斑的光量重心定位）"));
  const cenRows = [
    ["预测 A (x,y mm)", cen.predicted_a_mm.join(", ")],
    ["实测 A (x,y mm)", cen.observed_a_mm ? `${cen.observed_a_mm.x_mm}, ${cen.observed_a_mm.y_mm}（斑光量 ${cen.observed_a_mm.spot_sum_i0_cells}）` : "—"],
    ["预测 B (x,y mm)", cen.predicted_b_mm.join(", ")],
    ["实测 B (x,y mm)", cen.observed_b_mm ? `${cen.observed_b_mm.x_mm}, ${cen.observed_b_mm.y_mm}（斑光量 ${cen.observed_b_mm.spot_sum_i0_cells}）` : "—"],
    ["预测 A/B 实心距", `${cen.predicted_distance_mm} mm（要求 ≥0.24）`],
    ["实测 A/B 实心距", `${cen.observed_distance_mm} mm → ${cen.observed_positioning_ok ? "满足定位" : "不满足定位"}`],
  ];
  const rg = elem("div", null, "sp-readrows");
  for (const [k, v] of cenRows) rg.append(elem("div", null, "sp-readrow", `${k}: ${v}`));
  cenCard.append(rg);
  box.append(cenCard);

  const light = r.light_accounting;
  const lightCard = elem("div", null, "sp-cmp");
  lightCard.append(elem("strong", "原光量账（源空场与屏开场同一线性 I0 单位；不做单位能量归一）"));
  const lg = elem("div", null, "sp-readrows");
  for (const [k, v] of [
    ["源透过总光量 Σ(direct/I0)·格", light.source_transmitted_weight_sum_t],
    ["预测屏上接收比例", light.predicted_received_fraction],
    ["实屏注册格实测接收比例", light.observed_received_fraction_on_registered_cells],
    ["预测落出屏边比例（另记，不补回）", light.predicted_lost_fraction_outside_screen],
  ]) lg.append(elem("div", null, "sp-readrow", `${k}: ${v}`));
  lightCard.append(lg);
  box.append(lightCard);

  const canvasCard = elem("div", null, "sp-cmp");
  canvasCard.append(elem("strong", "全图逐格差 Δ = 保存预测 − 实照归一值"));
  canvasCard.append(elem("p", "黄框 = 超 0.002 I0 允差；灰 ? = 独立遮罩待补；红 = 预测偏高，蓝 = 预测偏低。", "data-note"));
  const canvas = elem("canvas", null, "sp-diff-canvas");
  canvasCard.append(canvas);
  const scale = drawDiffCanvas(canvas, r.full.difference_grid, r.tolerance_i0);
  canvasCard.append(elem("p", `色差满幅标尺 ${scale.toFixed(5)} I0。`, "data-note"));
  box.append(canvasCard);
}

async function runReceipt() {
  if (!state.sheet) throw new Error("请先生成摆位单（并建议先 Save）。");
  const targetId = field("sp-target").value;
  const distance = Number(field("sp-target-distance").value);
  if (!targetId) throw new Error("先导入并选择独立实屏 return ZIP 捕获。");
  const out = field("sp-receipt-out");
  out.replaceChildren(elem("p", "正在按保存的预测照度逐格核对实屏原照与独立遮罩…", "data-note"));
  const r = await request(`/api/results/${state.sheet.id}/screen-receipt`, "POST", {
    target_capture_id: targetId,
    actual_distance_mm: Number.isInteger(distance) ? distance : undefined
  });
  renderReceipt(r);
}

function call(work) {
  Promise.resolve().then(work).catch(problem => {
    const out = field("sp-receipt-out");
    if (out) out.replaceChildren(elem("p", "错误：" + problem.message, "notice error"));
    setStatus(problem.message, "error");
  });
}

function init() {
  const body = field("screen-panel-body");

  const sec1 = elem("section", null, "sp-section");
  sec1.append(elem("h3", "1 · 源原测量 → 全轨搜索 → 摆位单（两项用途用同一屏距）"));
  const row1 = elem("div", null, "sp-form-row");
  row1.innerHTML = `
    <label>源捕获（source.zip：暗场/单位空场/已知倾角/正反刀口/直接透过）
      <select id="sp-source"></select></label>
    <label>采用屏距 D · 整数 mm（5–500，每 1 mm 锁一次）
      <input id="sp-distance" type="number" min="5" max="500" step="1" value="25"></label>
    <label>本次签用
      <select id="sp-use">
        <option value="demonstration">展演：全图实接 ≥90% 原透过光</option>
        <option value="positioning">定位测试：A/B 屏斑重心实心距 ≥0.24 mm</option>
        <option value="both">两项兼顾（搜索是否存在共同档）</option>
      </select></label>
    <button id="sp-generate" class="button primary" type="button">生成摆位单</button>`;
  sec1.append(row1);
  const sheetStatus = elem("div", null, "sp-status"); sheetStatus.id = "sp-sheet-status"; sheetStatus.hidden = true;
  sec1.append(sheetStatus);
  const sheetSummary = elem("div", null); sheetSummary.id = "sp-sheet-summary";
  sec1.append(sheetSummary);
  const mapWrap = elem("div", null, "sp-map-wrap");
  const tabs = elem("div", null, "sp-layer-tabs"); tabs.id = "sp-layer-tabs";
  const img = elem("img", null, "sp-map-img"); img.id = "sp-map-img"; img.alt = "Predicted screen illuminance";
  mapWrap.append(tabs, img);
  sec1.append(mapWrap);
  const saveRow = elem("div", null, "sp-save-row");
  const labelInput = elem("input"); labelInput.id = "sp-label"; labelInput.maxLength = 95; labelInput.placeholder = "保存名称（≤95 字）";
  const noteInput = elem("textarea"); noteInput.id = "sp-note"; noteInput.maxLength = 400; noteInput.rows = 2;
  noteInput.placeholder = "备注：采用用途、实际屏距、留下光量与 A/B 落点（≤400 字）";
  const saveBtn = elem("button", "用已有 Save 保存", "button primary"); saveBtn.id = "sp-save"; saveBtn.type = "button";
  const saveState = elem("span", null, "sp-save-state"); saveState.id = "sp-save-state";
  saveRow.append(labelInput, noteInput, saveBtn, saveState);
  sec1.append(saveRow);
  const savedBox = elem("div", null, "sp-saved"); savedBox.id = "sp-saved";
  sec1.append(savedBox);

  const sec2 = elem("section", null, "sp-section");
  sec2.append(elem("h3", "2 · 原验收入口：选这张摆位单 + 独立实屏原照，逐格核保存预测"));
  const row2 = elem("div", null, "sp-form-row");
  row2.innerHTML = `
    <label>独立实屏捕获（return-025 / return-100 / return-025-shift / return-025-masked）
      <select id="sp-target"></select></label>
    <label>该实屏工卡实际锁距 · mm
      <input id="sp-target-distance" type="number" min="5" max="500" step="1" value="25"></label>
    <button id="sp-receipt" class="button primary" type="button">逐格核对（归一每格允差 0.002 I0）</button>`;
  sec2.append(row2);
  const receiptOut = elem("div", null); receiptOut.id = "sp-receipt-out";
  sec2.append(receiptOut);

  body.append(sec1, sec2);

  field("open-screen-panel").addEventListener("click", () => {
    field("screen-dialog").showModal();
    refreshLibrary().catch(e => setStatus(e.message, "error"));
  });
  field("sp-generate").addEventListener("click", () => call(generate));
  field("sp-save").addEventListener("click", () => call(saveSheet));
  field("sp-receipt").addEventListener("click", () => call(runReceipt));
  field("sp-target").addEventListener("change", () => {
    const cap = state.library?.captures.find(c => c.id === field("sp-target").value);
    if (cap) field("sp-target-distance").value = hintDistance(cap);
  });
}

init();
