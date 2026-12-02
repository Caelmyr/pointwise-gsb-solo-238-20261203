import {by, elem, text, show, request, notice, formFile, addSelect, format, readRow, setLink} from "./ui.js";
import {setupFields, settingsValues, toolGroups, description} from "./tools.js";
import {tabs, plot, legend, metricCards, details, resizeOverlay, overlay} from "./results.js";

const state = {
  captures:[], saved:[], operations:[], sourceChecks:[], active:"vector-field", capture:null, options:{}, current:null,
  selected:null, showArrows:true, point:null, fromArchive:null, choiceNonce:0, pointNonce:0
};

function matchCapture(id) {
  return state.captures.find(capture=>capture.id === id) || null;
}

function currentDefinition() {
  return state.operations.find(operation=>operation.id === state.active);
}

function setLibrary(catalog) {
  state.captures = catalog.captures;
  state.saved = catalog.saved;
  if (catalog.operations) state.operations = catalog.operations;
  if (catalog.source_checks) state.sourceChecks = catalog.source_checks;
}

function savedRows() {
  const output = by("saved-results");
  text("saved-count",state.saved.length ? String(state.saved.length) : "");
  output.replaceChildren();
  if (!state.saved.length) {
    output.append(elem("div","No saved analyses","no-saved"));
    return;
  }
  for (const saved of state.saved) {
    const entry = elem("button",saved.label,"tool" + (state.current?.id === saved.id ? " active" : ""));
    entry.type = "button";
    entry.addEventListener("click",()=>call(()=>openSaved(saved.id)));
    output.append(entry);
  }
}

function navigation() {
  const definition = currentDefinition();
  toolGroups(state.operations,state.active,id=>call(()=>selectOperation(id)));
  savedRows();
  const entries = state.captures.map(item=>({id:item.id,title:item.title}));
  if (!entries.length) entries.push({id:"",title:"No capture loaded"});
  addSelect(by("capture-select"),entries,state.capture?.id);
  if (!state.capture && state.captures.length) by("capture-select").value = "";
  if (definition) {
    text("page-group",definition.group);
    text("page-title",definition.title);
    text("page-context",description(state.active) || "");
  }
  text("page-location",state.capture?.title || "Teaching workbench");
  show(by("empty-state"),!state.capture);
  setupFields(state.active,state.capture,state.captures,state.options,state.current?.repeat_capture_id,null,state.sourceChecks);
  by("run-measurement").disabled = !state.capture;
  show(by("audit-repeat"),state.active === "repeat" && !!state.capture && state.captures.length > 1);
  setLink("source-sheet",state.capture ? "/api/captures/"+state.capture.id+"/contact-sheet.zip" : null);
  setLink("source-packet", state.capture ? "/api/captures/"+state.capture.id+"/source-packet.zip" : null);
  setLink("source-download", state.capture ? "/api/captures/"+state.capture.id+"/original.zip" : null);
}

function activeResult() {
  return state.current?.result || null;
}

function snapshotLayer() {
  return {
    id:"magnitude", title:"Deflection map", palette:"magnitude", unit:"mrad",display_min:0,display_max:1,
    width:178,height:122
  };
}

function visualLayers() {
  const result = activeResult();
  if (!result) return state.capture && state.active === "raw-review" ? [] : [snapshotLayer()];
  return state.active === "profile" ? [{id:"chart", title:"Measured profile"}, ...result.layers] : result.layers;
}

function mapProfile() {
  return state.active === "profile" ? activeResult()?.summary : null;
}

function layersAndCanvas() {
  const result = activeResult();
  const list = visualLayers();
  const selected = list.find(layer=>layer.id === state.selected) || list[0];
  const viewingPlot = result && (state.active === "axis-calibration" || selected?.id === "chart");
  if (list.length) tabs(list,selected.id,chooseLayer);
  else by("layer-tabs").replaceChildren();

  show(by("image-space"),!viewingPlot);
  show(by("plot-space"),Boolean(viewingPlot));
  show(by("arrow-switch"),!viewingPlot && (!result || state.active === "vector-field"));
  show(by("raw-view"),Boolean(state.capture && state.active !== "raw-review"));
  if (viewingPlot) {
    text("viewer-title",state.active === "profile" ? "Native cross-section" : "Known-tilt calibration");
    plot(state.active,result.summary);
  } else {
    paintImage(selected,result);
  }
  legend(selected,state.active,result?.summary,viewingPlot);
  metricCards(state.active,result,selected);
  by("save-result").disabled = !state.current || state.current.status === "saved";
  text("save-result",state.current?.status === "saved" ? "Saved to library" : "Save analysis");
  setLink("report-download", state.current ? "/api/results/"+state.current.id+"/report.csv" : null);
  setLink("evidence-download",state.current?.status === "saved" ? "/api/results/"+state.current.id+"/evidence.zip" : null);
  text("viewer-subtitle",state.current?.status === "saved" ? state.current.label : state.capture?.title || "Vellum cell / teaching preview");
  details(state.active,result);
}

function paintImage(layer,result) {
  const image = by("main-image");
  const capture = state.capture;
  let url = "/api/demo-preview.png";
  let heading = layer?.title || "Original exposure";
  if (result && layer) {
    url = "/api/results/"+state.current.id+"/layers/"+layer.id+".png";
    if (layer.id === "magnitude" && state.showArrows) url = "/api/results/"+state.current.id+"/arrows.png";
  } else if (capture) {
    const frame = capture.frames.find(one=>one.role === "cutoff") || capture.frames[0];
    url = "/api/captures/"+capture.id+"/frames/"+frame.id+"/preview.png";
    heading = frame.label;
  }
  if (image.getAttribute("src") !== url) image.src = url;
  image.alt = heading;
  text("viewer-title",heading);
  by("arrow-switch").setAttribute("aria-pressed",String(state.showArrows && (!result || layer?.id === "magnitude")));
  const width = capture?.width || layer?.width || 178;
  const height = capture?.height || layer?.height || 122;
  resizeOverlay(width,height);
  text("pixel-grid",width+" × "+height+" px");
  overlay(state.point,mapProfile());
}

function chooseLayer(preferred) {
  state.selected = preferred;
  if (preferred !== "magnitude") state.showArrows = false;
  layersAndCanvas();
  if (state.point) call(()=>renderNativePoint(state.point));
}

function clearPoint() {
  state.point = null;
  state.pointNonce++;
  text("point-location","—");
  by("point-readout").replaceChildren(elem("span","Select a map pixel to read its original position and support."));
}

function clearResult() {
  state.current = null;
  state.selected = null;
  state.showArrows = true;
  history.replaceState(null,"",location.pathname+location.search);
  clearPoint();
}

function setResult(record) {
  state.current = record;
  state.active = record.operation;
  state.capture = matchCapture(record.capture_id);
  state.options = record.options;
  state.selected = state.active === "vector-field" ? "magnitude" : state.active === "profile" ? "chart" : null;
  state.showArrows = state.active === "vector-field";
  if (record.status === "saved") {
    history.replaceState(null,"","#run="+encodeURIComponent(record.id));
  }
  navigation();
  layersAndCanvas();
}

async function selectOperation(operation) {
  if (operation === state.active && state.current) return;
  state.choiceNonce++;
  state.active = operation;
  state.options = {};
  clearResult();
  notice("");
  navigation();
  layersAndCanvas();
  if (state.capture && (operation !== "repeat" || state.captures.length >= 2)) await run();
}

async function openSaved(identity) {
  const nonce = ++state.choiceNonce;
  clearPoint();
  const record = await request("/api/results/"+identity);
  if (nonce !== state.choiceNonce) return;
  setResult(record);
  notice("Opened the preserved analysis and original capture.");
}

async function run(event) {
  if (!state.capture) return;
  const selection = settingsValues();
  const nonce = ++state.choiceNonce;
  const button = by("run-measurement");
  button.disabled = true;
  if (event) notice("Calculating from the selected original images…");
  try {
    const record = await request("/api/results","POST",{operation:state.active,capture_id:state.capture.id,...selection});
    if (nonce !== state.choiceNonce) return;
    clearPoint();
    setResult(record);
    notice(event ? "Measurement updated." : "");
  } finally {
    if (nonce === state.choiceNonce) button.disabled = !state.capture;
  }
}

async function loadTeaching() {
  const nonce = ++state.choiceNonce;
  const button = by("load-teaching");
  button.disabled = true;
  notice("Opening the two synthetic raw exposure sets…");
  try {
    const result = await request("/api/captures/demo","POST",{revision:"both"});
    if (nonce !== state.choiceNonce) return;
    setLibrary(result.library);
    state.capture = matchCapture(result.captures[0].id);
    state.active = "vector-field";
    state.options = {};
    clearResult();
    navigation();
    layersAndCanvas();
    await run();
  } finally {
    button.disabled = false;
  }
}

async function refreshLibrary() {
  const payload = await request("/api/library");
  setLibrary(payload);
}

async function uploadOriginal(file) {
  if (!file) return;
  const nonce = ++state.choiceNonce;
  notice("Checking native image bytes, geometry and masks…");
  const result = await request("/api/captures","POST",formFile(file));
  await refreshLibrary();
  if (nonce !== state.choiceNonce) return;
  clearResult();
  state.capture = matchCapture(result.capture.id);
  state.active = "raw-review";
  state.options = {};
  navigation();
  layersAndCanvas();
  await run();
  notice(result.new ? "Imported a new native capture." : "Reopened the matching native capture.");
}

function pointCoordinates(event) {
  const rect = by("main-image").getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0 || !state.capture) return null;
  const x = Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width));
  const y = Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height));
  return [
    Math.min(state.capture.width-1,Math.floor(state.capture.width*x)),
    Math.min(state.capture.height-1,Math.floor(state.capture.height*y))
  ];
}

async function renderNativePoint(point) {
  if (!state.capture || !point) return;
  const token = ++state.pointNonce;
  const [column,row] = point;
  const coord = "?column="+column+"&row="+row;
  const focus = state.current?.result.summary;
  const frameId = focus?.source?.id || focus?.frame_id;
  const sources = frameId ? [frameId] : state.capture.frames
    .filter(item=>["cutoff","clear","verify"].includes(item.role)).slice(0,6).map(item=>item.id);
  const frames = sources.map(item=>"&frame="+encodeURIComponent(item)).join("");
  const paths = [request("/api/captures/"+state.capture.id+"/point"+coord+frames)];
  if (state.current) paths.push(request("/api/results/"+state.current.id+"/point"+coord));
  const [native,computed] = await Promise.all(paths);
  if (token !== state.pointNonce) return;
  text("point-location",column+", "+row);
  const out = by("point-readout");
  const visible = [readRow("Native x",native.x_mm," mm"),readRow("Native y",native.y_mm," mm")];
  const layer = state.selected || state.current?.result.layers[0]?.id;
  if (layer && computed?.measurements[layer]) {
    const selected = computed.measurements[layer];
    visible.push(readRow("Current layer",selected.value," "+selected.unit));
    if (selected.reasons.length) visible.push(elem("div", selected.reasons.join(" · "),"data-note"));
  }
  if (computed?.independent_readout) {
    for (const [role,info] of Object.entries(computed.independent_readout)) {
      visible.push(readRow(role+" repeat range",info.peak_delta_adu," ADU"));
    }
  }
  for (const frame of native.raw_observations.slice(0,6)) {
    visible.push(readRow(frame.id,frame.adu," ADU"));
  }
  out.replaceChildren(...visible);
}

async function saveResult() {
  const identity = state.current.id;
  const label = by("save-label").value, notes = by("save-note").value;
  const record = await request("/api/results/"+identity+"/save","POST",{label,notes});
  setLibrary(record.library);
  by("save-dialog").close();
  setResult(record);
  notice("Saved with the exact original acquisition and measurement settings.");
}

async function handleArchive(restore) {
  const file = by("archive-file").files[0];
  const status = by("archive-status");
  status.classList.remove("error");
  if (!file) throw new Error("Choose an evidence ZIP.");
  status.textContent = restore ? "Adding verified analysis…" : "Verifying original bytes and replaying measurement…";
  const recovered = await request("/api/exchange/"+(restore ? "restore" : "inspect"),"POST",formFile(file));
  if (restore) {
    await refreshLibrary();
    await openSaved(recovered.saved.id);
    by("evidence-dialog").close();
  } else {
    state.fromArchive = file;
    by("restore-archive").disabled = false;
    status.textContent = recovered.label + " · original bytes and calculation verified";
  }
}

function archiveCall(restore) {
  handleArchive(restore).catch(problem=>{
    const status = by("archive-status");
    status.classList.add("error");
    status.textContent = problem.message;
  });
}

async function stageSources(commit) {
  const file = by("source-file").files[0];
  const status = by("source-status");
  status.classList.remove("error");
  try {
    if (!file) throw new Error("Choose an unsealed source ZIP.");
    const receipt = await request("/api/intake/"+(commit ? "import" : "inspect"),"POST",formFile(file));
    if (commit) {
      await refreshLibrary();
      clearResult();
      state.active = "raw-review";
      state.capture = matchCapture(receipt.capture.id);
      state.options = {};
      navigation();
      await run();
      by("source-dialog").close();
      notice(receipt.new ? "Added a verified native capture." : "Reopened the matching capture.");
    } else {
      status.textContent = receipt.originals.length+" original images and separate masks verified.";
      by("commit-source").disabled = false;
    }
  } catch (error) {
    status.classList.add("error");
    status.textContent = error.message;
  }
}

function call(work) {
  Promise.resolve().then(work).catch(problem=>notice(problem.message,true));
}

by("load-teaching").onclick = ()=>call(loadTeaching);
by("banner-load").onclick = ()=>call(loadTeaching);
by("upload-capture").onclick = ()=>by("capture-file").click();
by("capture-file").onchange = event => {
  const file = event.target.files[0];
  event.target.value = "";
  call(()=>uploadOriginal(file));
};
by("capture-select").onchange = event => {
  const picked = matchCapture(event.target.value);
  if (!picked) return;
  call(async()=>{
    state.capture = picked;
    state.options = {};
    clearResult();
    navigation();
    layersAndCanvas();
    await run();
  });
};
by("settings-form").onsubmit = event => {
  event.preventDefault();
  call(()=>run(event));
};
by("settings-form").onchange = event => {
  if (event.target.name === "check_id" && state.active === "source-check") {
    setupFields(state.active,state.capture,state.captures,{check_id:event.target.value},null,null,state.sourceChecks);
  }
  if (event.target.name === "direction_deg" && state.active === "single-axis") {
    setupFields(state.active,state.capture,state.captures,{},null,Number(event.target.value));
  }
};
by("audit-repeat").onclick = ()=>call(async()=>{
  const selected = settingsValues();
  const receipt = await request("/api/captures/compare-originals","POST",{
    capture_id:state.capture.id,repeat_capture_id:selected.repeat_capture_id,
    options:{roi:selected.options.roi || null}
  });
  notice(receipt.status + " · " + format(receipt.support_intersection.joint) + " overlapping native pixels");
});
by("raw-view").onclick = ()=>call(()=>selectOperation("raw-review"));
by("arrow-switch").onclick = ()=>{
  if (!state.current || state.active !== "vector-field") return;
  if (state.selected !== "magnitude") {
    state.selected = "magnitude";
    state.showArrows = true;
  } else state.showArrows = !state.showArrows;
  layersAndCanvas();
};
by("main-image").onclick = event=>{
  const point = pointCoordinates(event);
  if (!point) return;
  state.point = point;
  overlay(point,mapProfile());
  call(()=>renderNativePoint(point));
};
by("save-result").onclick = ()=>{
  if (!state.current) return;
  by("save-label").value = by("page-title").textContent;
  by("save-note").value = "";
  by("save-dialog").showModal();
  by("save-label").select();
};
by("save-form").onsubmit = event=>{
  event.preventDefault();
  call(saveResult);
};
by("replay").onclick = ()=>call(async()=>{
  if (!state.current) return;
  const receipt = await request("/api/results/"+state.current.id+"/replay","POST",{});
  notice(receipt.ok ? "Replay matches the preserved image values and support." : "Replay found a difference.",!receipt.ok);
});
for (const button of document.querySelectorAll("[data-close]")) {
  button.onclick = ()=>by(button.dataset.close).close();
}
by("assemble-source").onclick = ()=>by("source-dialog").showModal();
by("inspect-source").onclick = ()=>stageSources(false);
by("commit-source").onclick = ()=>stageSources(true);
by("source-file").onchange = ()=>{
  by("commit-source").disabled = true;
  text("source-status","");
};
by("open-exchange").onclick = ()=>by("evidence-dialog").showModal();
by("archive-file").onchange = ()=>{
  state.fromArchive = null;
  by("restore-archive").disabled = true;
  text("archive-status","");
};
by("inspect-archive").onclick = ()=>archiveCall(false);
by("restore-archive").onclick = ()=>{
  if (state.fromArchive === by("archive-file").files[0]) archiveCall(true);
};

call(async()=>{
  await refreshLibrary();
  const identity = new URLSearchParams(location.hash.slice(1)).get("run");
  navigation();
  if (identity) {
    await openSaved(identity);
  } else if (state.captures.length) {
    state.capture = state.captures.find(item=>item.revision === "initial") || state.captures[0];
    if (state.capture.revision !== "initial") state.active = "raw-review";
    navigation();
    await run();
  } else {
    resizeOverlay(178,122);
  }
});
