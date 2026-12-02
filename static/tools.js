import {by, elem, addSelect, text} from "./ui.js";

const summaries = {
  "raw-review": "Read native 16-bit originals and their separately stored support masks.",
  "reference-stability": "Compare the repeatability of independently stored covered and empty-cell reference codes.",
  "reference-witness": "Check a known-tilt exposure that did not enter the calibration fit.",
  "stations": "Read angular deflection and transmission over the same supported pixels within each native aperture.",
  "source-check": "Check the original detector reference before using it as an optical calibration.",
  "coverage": "Check where selected exposures support the same native pixels.",
  "radiometry": "Normalize a native image using the covered and empty-cell reference frames.",
  "radiometry-coverage": "Count actual reference observations across the image.",
  "axis-calibration": "Fit the source response to independently specified tilt angles.",
  "single-axis": "Find signed deflection using a complementary pair of native cutoff exposures.",
  "transmission": "Measure direct throughput and compare it with the sum of opposed cutoffs.",
  "vector-field": "Resolve complementary detector measurements into a signed angular field.",
  "profile": "Read the original counts and signed optical angles along a native line.",
  "verification": "Compare a prediction with a cutoff exposure that did not fit the field.",
  "acceptance": "Check where measured centerlines lie inside a receiving angular cone.",
  "screen-placement": "Search every integer rail stop 5–500 mm and form the real 2D screen illuminance by area-integrated incoherent Gaussian beams; write the placement sheet and check it against the independent real screen.",
  "repeat": "Compare two independent captures on the same image grid and angular frame."
};

const icons = {
  "raw-review":"▣", "coverage":"◫", "source-check":"◩", "reference-stability":"⌘", "reference-witness":"⊙", "stations":"⦿", "radiometry":"◩", "radiometry-coverage":"◧",
  "axis-calibration":"⌁", "single-axis":"↔", "transmission":"◒", "vector-field":"✥",
  "profile":"╱", "verification":"◎", "acceptance":"◉", "screen-placement":"▦", "repeat":"⇄"
};

const selectedFrames = (capture, role) => capture.frames.filter(frame => !role || frame.role === role);
const frameItems = (capture, role) => selectedFrames(capture, role).map(frame => ({id:frame.id,title:frame.label}));

function label(title, control) {
  const item = elem("label");
  const labelText = elem("span", title);
  item.append(labelText, control);
  return item;
}

function selectField(name, title, items, chosen, optional = false) {
  const control = elem("select");
  control.name = name;
  control.required = !optional;
  const values = optional ? [{id:"",title:"Default pair"}, ...items] : items;
  addSelect(control, values, chosen || "");
  return label(title, control);
}

function numericField(name, title, value, step, minimum, maximum) {
  const input = elem("input");
  Object.assign(input,{name,type:"number",value,step,min:minimum,max:maximum,required:true});
  return label(title,input);
}

function vectorInput(name, title, values, placeholder = "") {
  const field = elem("input");
  Object.assign(field,{name,type:"text",value:values ? values.join(", ") : "",placeholder,autocomplete:"off"});
  return label(title,field);
}

function split(...fields) {
  const row = elem("div",null,"split");
  row.append(...fields);
  return row;
}

function normal(value) {
  return ((value % 360)+360)%360;
}

function byAngle(capture, angle) {
  const values = selectedFrames(capture,"cutoff").filter(frame => Math.abs(normal(frame.angle_deg-angle+180)-180)<.015);
  return values.map(frame => ({id:frame.id,title:frame.label}));
}

function pairSettings(capture, opts, direction, name) {
  const pair = name === "pair" ? opts.pair : opts[name];
  const forward = byAngle(capture,direction);
  const backward = byAngle(capture,normal(direction+180));
  if (!forward.length || !backward.length) return null;
  return split(
    selectField(name+"-first","Cutoff +" + direction + "°",forward,pair?.[0] || forward[0].id),
    selectField(name+"-second","Cutoff −"+direction+"°",backward,pair?.[1] || backward[0].id)
  );
}

function coverageControls(capture, options) {
  const block = elem("fieldset",null,"frame-checks");
  block.append(elem("legend","Original masks"));
  const current = options.frame_ids || selectedFrames(capture,"cutoff").slice(0,4).map(frame => frame.id);
  for (const frame of capture.frames) {
    const input = elem("input");
    Object.assign(input,{name:"mask-ids",type:"checkbox",value:frame.id,checked:current.includes(frame.id)});
    const row = elem("label",null,"check-row");
    row.append(input,elem("span",frame.label));
    block.append(row);
  }
  return block;
}

const frameSelect = (capture, options) => selectField("frame_id","Original exposure",frameItems(capture),options.frame_id || selectedFrames(capture,"cutoff")[0]?.id);
const clearSelect = (capture, options) => selectField("clear_frame_id","Direct original",frameItems(capture,"clear"),options.clear_frame_id);
const region = options => vectorInput("roi","Region · x₀, y₀, x₁, y₁",options.roi,"Whole native frame");

function thresholds(options) {
  return split(
    numericField("minimum_span_adu","Minimum span · ADU",options.minimum_span_adu ?? 96,1,2,40000),
    numericField("guard_adu","ADC guard · ADU",options.guard_adu ?? 3,1,0,40)
  );
}

function vectorControls(capture,options) {
  return [pairSettings(capture,options,0,"x_pair"),pairSettings(capture,options,90,"y_pair")].filter(Boolean);
}

function diagnostics(capture, options, choices) {
  const mode = options.check_id || "flat-reference";
  const gate = choices.find(one=>one.id === mode);
  const fields = [
    selectField("check_id","Reference check",choices,mode),
    selectField("frame_id","Measurement original",frameItems(capture),
      options.frame_id || selectedFrames(capture,mode === "flat-reference" ? "open" : "target")[0]?.id),
    region(options)
  ];
  if (gate?.second_required) {
    fields.push(selectField("second_frame_id","Separate comparison exposure",frameItems(capture),
      options.second_frame_id || selectedFrames(capture,"target")[1]?.id));
    fields.push(split(numericField("shift_x","Shift X · px",options.shift_x ?? 0,.05,-384,384),
      numericField("shift_y","Shift Y · px",options.shift_y ?? 0,.05,-384,384)));
  }
  if (mode === "edge-spread") fields.push(vectorInput("edge_points","Edge endpoints · x₁, y₁, x₂, y₂",
    options.edge_points?.flat(),"Teaching target marks"));
  if (mode === "scale-area") fields.push(numericField("known_area_mm2","Known area · mm²",
    options.known_area_mm2 ?? "",.001,.00001,5e7));
  if (mode === "scale-line") {
    fields.push(vectorInput("ruler_points","Ruler endpoints · x₁, y₁, x₂, y₂",options.ruler?.points?.flat()));
    fields.push(numericField("ruler_length","Known separation · mm",options.ruler?.length_mm ?? "",.001,.02,6000));
  }
  return fields;
}

function stationField(options) {
  const control = elem("textarea");
  control.name = "station_list";
  control.rows = 3;
  control.placeholder = "column, row, radius (one station per line)";
  if (options.stations) {
    control.value = options.stations.map(station=>[...station.position,station.radius_px].join(", ")).join("\n");
  }
  return label("Native apertures · optional",control);
}

function settings(name, capture, captures, options, repeatId, chooseAxis, choices) {
  switch(name) {
    case "source-check": return diagnostics(capture,options,choices);
    case "raw-review": return [frameSelect(capture,options),region(options)];
    case "coverage": return [coverageControls(capture,options),region(options)];
    case "radiometry": return [frameSelect(capture,options),thresholds(options)];
    case "radiometry-coverage": return [thresholds(options),
      numericField("minimum_references","Minimum references",options.minimum_references ?? 1,1,1,18),region(options)];
    case "reference-stability": return [
      split(numericField("dark_stability_adu","Covered limit · ADU",options.dark_stability_adu ?? 5,1,1,5000),
        numericField("open_stability_adu","Empty limit · ADU",options.open_stability_adu ?? 9,1,1,5000)),
      numericField("independent_reads","Independent reads",options.independent_reads ?? 2,1,2,16),region(options)];
    case "reference-witness": return [
      selectField("witness_id","Withheld known tilt",frameItems(capture,"reference"),
        options.witness_id || selectedFrames(capture,"reference")[4]?.id),
      numericField("fraction_tolerance","Response tolerance",options.fraction_tolerance ?? .012,.001,.001,.2),
      region(options)];
    case "stations": return [
      clearSelect(capture,options),stationField(options),
      numericField("station_minimum_support","Minimum joint support",options.station_minimum_support ?? .72,.01,.05,1)];
    case "axis-calibration": return [vectorInput("reference_roi","Reference region · x₀, y₀, x₁, y₁",options.reference_roi,
      "Whole native frame"),thresholds(options)];
    case "single-axis": {
      const direction = chooseAxis ?? options.direction_deg ?? 0;
      return [selectField("direction_deg","Native axis",[{id:"0",title:"Horizontal · 0°"},{id:"90",title:"Vertical · 90°"}],String(direction)),
        pairSettings(capture,options,direction,"pair"),
        numericField("tail_minimum","Angular fraction floor",options.tail_minimum ?? .035,.001,.01,.18)].filter(Boolean);
    }
    case "transmission": return [clearSelect(capture,options),pairSettings(capture,options,0,"x_pair")].filter(Boolean);
    case "vector-field": return [...vectorControls(capture,options),
      numericField("tail_minimum","Angular fraction floor",options.tail_minimum ?? .035,.001,.01,.18)];
    case "profile": return [clearSelect(capture,options),
      vectorInput("start","Start · column, row",options.start,Math.floor(capture.width/5)+", "+Math.floor(capture.height/2)),
      vectorInput("end","End · column, row",options.end,Math.floor(4*capture.width/5)+", "+Math.floor(capture.height/2))];
    case "verification": return [
      selectField("blind_frame_id","Independent cutoff",frameItems(capture,"verify"),options.blind_frame_id),
      clearSelect(capture,options),numericField("tolerance_adu","Tolerance · ADU",options.tolerance_adu ?? 24,1,1,1000),
      region(options)];
    case "acceptance": return [
      split(numericField("aim_x_mrad","Aim X · mrad",options.aim_x_mrad ?? 0,.01,-2.5,2.5),
        numericField("aim_y_mrad","Aim Y · mrad",options.aim_y_mrad ?? 0,.01,-2.5,2.5)),
      split(numericField("half_angle_mrad","Half-angle · mrad",options.half_angle_mrad ?? .46,.005,.04,3),
        numericField("guard_mrad","Guard · mrad",options.guard_mrad ?? .045,.005,0,1)),
      region(options)];
    case "screen-placement": return [
      split(
        numericField("adopted_distance_mm","Adopted rail stop · mm",options.adopted_distance_mm ?? 25,1,5,500),
        selectField("adopted_use","Signed use",[
          {id:"demonstration",title:"Demonstration · ≥90% light"},
          {id:"positioning",title:"Positioning · A/B ≥0.24 mm"},
          {id:"both",title:"Both uses (if a stop exists)"}
        ],options.adopted_use || "demonstration")),
      numericField("cell_tolerance_i0","Receipt tolerance · I0/cell",options.cell_tolerance_i0 ?? .002,.0001,.00001,.1)];
    case "repeat": return [
      selectField("repeat_capture_id","Independent repeat capture",captures.filter(item => item.specimen_id === capture.specimen_id
        && item.id !== capture.id).map(item => ({id:item.id,title:item.title})),repeatId),
      numericField("angle_tolerance_mrad","Angular change · mrad",options.angle_tolerance_mrad ?? .09,.005,.005,2),
      numericField("transmission_tolerance","Transmission change",options.transmission_tolerance ?? .035,.001,.002,.9),region(options)];
    default: return [];
  }
}

export function setupFields(operation, capture, captures, options = {}, repeatId = null, chooseAxis = null, choices = []) {
  const box = by("option-fields");
  box.replaceChildren();
  if (capture) box.append(...settings(operation,capture,captures,options,repeatId,chooseAxis,choices));
  const title = operation && by("page-title").textContent;
  text("settings-title", title || "Measurement");
}

export function settingsValues() {
  const fields = new FormData(by("settings-form"));
  const result = {}, pairs = {};
  const parseNames = new Set(["roi","reference_roi","start","end","edge_points","ruler_points"]);
  const numbers = new Set(["minimum_span_adu","guard_adu","minimum_references","direction_deg",
    "tail_minimum","tolerance_adu","aim_x_mrad","aim_y_mrad","half_angle_mrad","guard_mrad",
    "angle_tolerance_mrad","transmission_tolerance","dark_stability_adu","open_stability_adu","independent_reads",
    "fraction_tolerance","station_minimum_support","known_area_mm2","shift_x","shift_y","ruler_length",
    "adopted_distance_mm","cell_tolerance_i0"]);
  for (const [key, value] of fields) {
    if (key === "mask-ids" || key === "repeat_capture_id" || !value.trim()) continue;
    if (key === "station_list") {
      const rows = value.trim().split(/\n/).filter(line=>line.trim());
      result.stations = rows.map((line,index)=>{
        const parts = line.trim().split(",").map(item=>item.trim());
        if (parts.length !== 3 || parts.some(item=>!item || !Number.isFinite(Number(item)))) {
          throw new Error("Enter each station as column, row, radius on its own line.");
        }
        const [column,row,radius] = parts.map(Number);
        return {id:"st-"+(index+1),label:"Station "+(index+1),position:[column,row],radius_px:radius};
      });
    } else if (parseNames.has(key)) {
      const parts = value.split(",").map(piece => piece.trim());
      if (parts.some(piece => !/^-?\d+$/.test(piece))) throw new Error("Use comma-separated native pixel coordinates.");
      result[key] = parts.map(Number);
    } else if (numbers.has(key)) {
      result[key] = Number(value);
    } else if (key.endsWith("-first") || key.endsWith("-second")) {
      const [name, end] = key.split("-");
      if (!pairs[name]) pairs[name] = [];
      pairs[name][end === "first" ? 0 : 1] = value;
    } else {
      result[key] = value;
    }
  }
  const masks = fields.getAll("mask-ids");
  if (by("settings-form").querySelector("[name=mask-ids]")) result.frame_ids = masks;
  for (const [name, pair] of Object.entries(pairs)) result[name] = pair;
  if (result.edge_points) {
    if (result.edge_points.length !== 4) throw new Error("Enter two edge coordinates.");
    result.edge_points = [result.edge_points.slice(0,2),result.edge_points.slice(2)];
  }
  if (result.ruler_points || result.ruler_length) {
    if (result.ruler_points?.length !== 4 || !result.ruler_length) throw new Error("Enter two ruler coordinates and their physical distance.");
    result.ruler = {points:[result.ruler_points.slice(0,2),result.ruler_points.slice(2)],length_mm:result.ruler_length};
    delete result.ruler_points;
    delete result.ruler_length;
  }
  return {options:result,repeat_capture_id:fields.get("repeat_capture_id") || null};
}

export function toolGroups(definitions, chosen, onActivate) {
  const root = by("tool-list");
  root.replaceChildren();
  const groups = ["Input","Map","Measure","Verify"];
  for (const group of groups) {
    const section = elem("div",null,"tool-group");
    section.append(elem("div",group,"group-title"));
    for (const definition of definitions.filter(config => config.group === group)) {
      const button = elem("button",null,"tool"+(definition.id === chosen ? " active" : ""));
      button.type = "button";
      if (definition.id === chosen) button.setAttribute("aria-current","page");
      const icon = elem("span",icons[definition.id] || "·","tool-icon");
      icon.setAttribute("aria-hidden","true");
      button.append(icon,elem("span",definition.title));
      button.addEventListener("click",() => onActivate(definition.id));
      section.append(button);
    }
    root.append(section);
  }
}

export function description(operation) {
  return summaries[operation];
}
