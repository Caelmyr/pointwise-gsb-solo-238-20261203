import {by, elem, show, format, readRow, table, text} from "./ui.js";

const layerTabNames = {
  "deflection-x":"Horizontal", "deflection-y":"Vertical", magnitude:"Magnitude", orientation:"Direction",
  "axis-deflection":"Signed deflection", "fraction-first":"Fraction", "pair-signal":"Opposed sum",
  neutral:"Direct transmission", closure:"Closure error", native:"Native count", cover:"Support",
  "detector-codes":"ADC limits", "angle-class":"Acceptance", "angle-margin":"Angle margin",
  "off-axis":"Off-axis angle","repeat-class":"Repeat evidence","repeat-vector":"Change magnitude",
  "repeat-x":"Change X","repeat-y":"Change Y","repeat-transmission":"Δ Transmission",
  "repeat-transmission-class":"Transmission evidence","profile-track":"Sampling track",
  along:"Along path", across:"Across path", "empty-span":"Empty-cell span",
  "screen-illuminance":"Screen illuminance E/I0", "screen-marker-a":"Marker A flash",
  "screen-marker-b":"Marker B flash",
  "cover-count":"Joint support","radiometry-coverage":"Reference coverage","dark-count":"Dark count","open-count":"Empty count"
};

export function tabs(available, selected, update) {
  const field = by("layer-tabs");
  field.replaceChildren();
  for (const source of available) {
    const button = elem("button",layerTabNames[source.id] || source.title, selected === source.id ? "active" : "");
    button.type = "button";
    button.setAttribute("aria-pressed", String(selected === source.id));
    button.addEventListener("click", () => update(source.id));
    field.append(button);
  }
}

function drawScale(graph, min, max, width, height, xLabel, yLabel) {
  const startX = 58, endX = width - 25;
  const startY = height - 47, endY = 19;
  const {xMin,xMax} = min, {yMin,yMax} = max;
  const getX = value => startX + (endX-startX)*(value-xMin)/(xMax-xMin);
  const getY = value => startY + (endY-startY)*(value-yMin)/(yMax-yMin);
  graph.fillStyle = "#121725";
  graph.fillRect(0,0,width,height);
  graph.font = "13px ui-monospace, monospace";
  graph.lineWidth = 1;
  for (let index=0;index<6;index++) {
    const value = yMin + (yMax-yMin)*index/5;
    const y = getY(value);
    graph.strokeStyle = "#30394e";
    graph.beginPath();graph.moveTo(startX,y);graph.lineTo(endX,y);graph.stroke();
    graph.fillStyle = "#a2afc5";graph.textAlign = "right";
    graph.fillText(format(value,2),startX-7,y+4);
  }
  for (let index=0;index<6;index++) {
    const value = xMin + (xMax-xMin)*index/5;
    const x = getX(value);
    graph.strokeStyle = "#283145";
    graph.beginPath();graph.moveTo(x,startY);graph.lineTo(x,endY);graph.stroke();
    graph.fillStyle = "#a2afc5";graph.textAlign = "center";
    graph.fillText(format(value,2),x,startY+17);
  }
  graph.fillStyle = "#d0d9e8";
  graph.fillText(xLabel,(startX+endX)/2,height-8);
  graph.textAlign = "left";
  graph.fillText(yLabel,startX+8,endY+15);
  return {getX,getY};
}

function lines(graph, rows, readX, readY, axes, color, renderPoints = false) {
  graph.lineWidth = 2;
  graph.strokeStyle = color;
  graph.fillStyle = color;
  let restart = true;
  graph.beginPath();
  for (const row of rows) {
    const value = readY(row);
    if (typeof value !== "number" || !Number.isFinite(value)) {
      restart = true;
      continue;
    }
    const x = axes.getX(readX(row)), y = axes.getY(value);
    if (restart) graph.moveTo(x,y);
    else graph.lineTo(x,y);
    restart = false;
  }
  graph.stroke();
  if (renderPoints) {
    for (const row of rows) {
      const value = readY(row);
      if (typeof value !== "number" || !Number.isFinite(value)) continue;
      graph.beginPath();
      graph.arc(axes.getX(readX(row)), axes.getY(value),4,0, Math.PI*2);
      graph.fill();
    }
  }
}

export function plot(operation, summary) {
  const board = by("plot");
  const graph = board.getContext("2d");
  if (operation === "axis-calibration") {
    const positions = [...summary.x_axis.independent_rows,...summary.y_axis.independent_rows];
    const tilts = positions.map(row => row.known_tilt_mrad);
    const axes = drawScale(graph,{xMin:Math.min(...tilts),xMax:Math.max(...tilts)},
      {yMin:0,yMax:1},board.width,board.height,"Known tilt · mrad","Detector fraction");
    for (const [axis, color] of [["x_axis","#8bd9d1"],["y_axis","#f5ad85"]]) {
      const rows = summary[axis].independent_rows;
      lines(graph,rows,row=>row.known_tilt_mrad,row=>row.fitted_response,axes,color);
      lines(graph,rows,row=>row.known_tilt_mrad,row=>row.response,axes,color,true);
    }
  } else if (operation === "profile") {
    const values = summary.samples.flatMap(point => [point.values.along,point.values.across]).filter(value => value !== null);
    const span = Math.max(0.15,...values.map(Math.abs));
    const axes = drawScale(graph,{xMin:0,xMax:summary.length_mm},{yMin:-span*1.08,yMax:span*1.08},
      board.width,board.height,"Distance along line · mm","Deflection · mrad");
    lines(graph,summary.samples,row=>row.distance_mm,row=>row.values.along,axes,"#8bd9d1");
    lines(graph,summary.samples,row=>row.distance_mm,row=>row.values.across,axes,"#f5ad85");
  }
}

function classLegend(legend) {
  return Object.entries(legend).map(([code,label]) => {
    const item = elem("span");
    item.append(elem("i",null,"zone-swatch zone-"+code),document.createTextNode(label));
    return item;
  });
}

export function legend(layer, activeOperation, summary, viewingPlot = false) {
  const area = by("legend");
  area.replaceChildren();
  if (viewingPlot) {
    area.append(elem("span",activeOperation === "profile" ? "● Along path" : "● Horizontal fit","plot-teal"),
      elem("span",activeOperation === "profile" ? "● Across path" : "● Vertical fit","plot-orange"));
    return;
  }
  if (layer?.palette === "zones") {
    let labels = summary?.legend;
    if (layer.id === "cover") labels = {"0":"Original missing","1":"Original retained"};
    if (layer.id === "station-centers") labels = {"0":"Outside center","1":"Station center"};
    if (layer.id === "profile-track") labels = {"0":"Outside path","1":"Sampled cell"};
    if (labels) {
      area.append(...classLegend(labels));
      return;
    }
  }
  if (!layer) return;
  area.append(elem("span",format(layer.display_min)+" "+layer.unit),
    elem("i",null,"legend-"+layer.palette),elem("span",format(layer.display_max)+" "+layer.unit));
}

export function metricCards(operation, result, selected) {
  const area = by("metrics");
  area.replaceChildren();
  if (!result) return;
  const data = result.summary;
  let details;
  if (operation === "reference-stability") {
    details = [["Stable jointly observed",data.class_counts["1"],"px"],
      ["Missing independent reference",data.class_counts["0"],"px"],["Defect regions",data.connected_defect_regions,""]];
  } else if (operation === "reference-witness") {
    details = [["Observed within tolerance",data.count_within_limit,"px"],
      ["Observed outside tolerance",data.count_outside_limit,"px"],["Not supported",data.count_masked_or_unusable,"px"]];
  } else if (operation === "stations") {
    details = [["Native stations",data.station_count,""],["With joint accepted support",data.accepted_station_count,""],
      ["Minimum supported fraction",data.minimum_support_fraction,""]];
  } else if (operation === "verification") {
    details = [["Compared within tolerance",data.within_tolerance,"px"],["Outside tolerance",data.outside_tolerance,"px"],
      ["Unavailable comparison",data.unverifiable,"px"]];
  } else if (operation === "axis-calibration") {
    details = [["Horizontal source width",data.x_axis.sigma_mrad,"mrad"],["Vertical source width",data.y_axis.sigma_mrad,"mrad"],
      ["Reference exposures",data.x_axis.independent_rows.length+data.y_axis.independent_rows.length,""]];
  } else if (operation === "vector-field") {
    details = [["Horizontal observed",data.horizontal_support,"px"],["Vertical observed",data.vertical_support,"px"],
      ["Joint angular support",data.joint_support,"px"]];
  } else if (operation === "repeat") {
    const angles = data.angular_change;
    details = [["Angular pairs",angles.compared,"px"],["Changed over threshold",angles.above_tolerance,"px"],
      ["Median angular change",angles.statistics.median,"mrad"]];
  } else if (operation === "acceptance") {
    details = [["Centerline inside",data.class_areas_mm2["1"],"mm²"],["Centerline outside",data.class_areas_mm2["3"],"mm²"],
      ["Insufficient direction",data.class_areas_mm2["0"],"mm²"]];
  } else if (operation === "screen-placement") {
    const adopted = data.sheet?.adopted || {};
    details = [["Locked rail stop",adopted.distance_mm,"mm"],
      ["Received source light",Number((100*adopted.received_fraction_of_source_transmitted).toFixed(2)),"%"],
      ["Lost outside screen",Number((100*adopted.lost_fraction_outside_screen).toFixed(2)),"%"],
      ["A/B centroid distance",adopted.centroid_distance_mm,"mm"],
      ["Demo ≥90%",adopted.brightness_meets_0p90 ? "pass" : "fail",""],
      ["Position ≥0.24 mm",adopted.centroid_distance_meets_0p24 ? "pass" : "fail",""]];
  } else if (operation === "profile") {
    details = [["Native samples",data.sample_count,"px"],["Profile length",data.length_mm,"mm"],
      ["Tangent sign crossings",data.tangent_signed_crossings.length,""]];
  } else if (selected) {
    details = [["Measured native pixels",selected.pixels_supported,"px"],["Unavailable native pixels",selected.pixels_unavailable,"px"],
      ["Median",selected.statistics.median,selected.unit]];
  } else {
    details = [];
  }
  for (const [label,value,unit] of details) {
    const tile = elem("div",null,"metric");
    const strong = elem("strong",format(value));
    if (unit && value !== null) strong.append(elem("em",unit));
    tile.append(elem("small",label),strong);
    area.append(tile);
  }
}

function capital(key) {
  const label = key.replaceAll("_"," ");
  return label[0].toUpperCase()+label.slice(1);
}

function rangeText(range) {
  if (!range) return "none";
  return range[0] === range[1] ? range[0]+" mm" : range[0]+"–"+range[1]+" mm";
}

function pairDetails(rows) {
  const grid = elem("div",null,"details-grid");
  grid.append(...rows.map(([label,value,suffix])=>readRow(label,value,suffix)));
  return grid;
}

export function details(operation, result) {
  const outer = by("detail-panel");
  const root = by("details");
  show(outer, Boolean(result));
  root.replaceChildren();
  if (!result) return;
  const data = result.summary;
  text("detail-subtitle", result.computation_label || result.algorithm_version);
  const method = data.method || data.model;
  if (method) root.append(elem("p",method,"data-note"));
  if (operation === "axis-calibration") {
    const names = ["x_axis","y_axis"];
    const axes = names.map(name=>data[name]);
    root.append(pairDetails(axes.map(axis=>[axis.axis_deg+"° calibrated center",axis.center_mrad," mrad"])));
    const samples = axes.flatMap(axis=>axis.independent_rows.map(row=>[axis.axis_deg,row.frame_id,row.known_tilt_mrad,row.response,
      row.fitted_response,row.supported_pixels,row.used]));
    root.append(table(["Native direction","Frame","Tilt","Observed","Fit","Pixels","Used"],samples));
  } else if (operation === "profile") {
    const rows = data.samples.slice(0,90).map(row=>[row.column,row.row,row.distance_mm,row.values.along,row.values.across,row.values.neutral]);
    root.append(table(["Column","Row","Distance (mm)","Along (mrad)","Across (mrad)","Transmission"],rows));
  } else if (operation === "acceptance") {
    root.append(pairDetails(Object.entries(data.class_areas_mm2).map(([code,value])=>[data.legend[code],value," mm²"])));
    root.append(table(["Class","Center column","Center row","Area (mm²)","Touches uncovered"],data.components.slice(0,30)
      .map(row=>[row.class_code,...row.center,row.area_mm2,row.touches_missing_measurement])));
  } else if (operation === "reference-stability") {
    for (const [name,detail] of [["Covered",data.covered_reference],["Empty cell",data.empty_reference]]) {
      root.append(elem("p",name + " · " + detail.selected_originals.join(", "),"data-note"));
      root.append(table(["First","Second","Paired cells","Median change","Over threshold"],
        detail.coincident_pairs.map(row=>[row.first,row.second,row.paired_pixels,row.median_second_minus_first_adu,row.pixels_outside_limit])));
    }
  } else if (operation === "reference-witness") {
    root.append(pairDetails([["Held-out exposure",data.frame_id],["Known tilt",data.known_tilt_mrad," mrad"],
      ["Reference outcome",data.status],["Residual RMS",data.residual_adu.rms," ADU"]]));
    root.append(table(["Also withheld","Refit valid","Center shift","Width shift","Predicted change"],
      data.additional_omission_sensitivity.map(row=>[row.also_omitted,row.can_refit,row.center_shift_mrad,row.width_shift_mrad,row.expected_fraction_shift])));
  } else if (operation === "stations") {
    root.append(table(["Station","Raw center","Joint support","X mrad","Y mrad","Transmission"],
      data.stations.map(row=>[row.label,[row.column,row.row].join(", "),row.joint_support_fraction,
        row.angular_resultant.x_mrad,row.angular_resultant.y_mrad,row.optical_distribution.direct_transmission.mean])));
  } else if (operation === "repeat") {
    root.append(pairDetails([["First",data.first_revision],["Repeat",data.repeat_revision],
      ["Angular threshold",data.angle_tolerance_mrad," mrad"],
      ["Median change in transmission",data.transmission_change_magnitude.statistics.median],
      ["Angular comparison only in first",data.angular_change.first_only],
      ["Angular comparison only in repeat",data.angular_change.repeat_only]]));
  } else if (operation === "verification") {
    root.append(pairDetails([["Independent exposure",data.independent_capture_id],["Native direction",data.independent_angle_deg,"°"],
      ["Independent cutoff offset",data.independent_cutoff_mrad," mrad"],["Raw code tolerance",data.tolerance_adu," ADU"],
      ["Residual RMS",data.residual_adu.rms," ADU"],["Overall outcome",data.status]]));
  } else if (operation === "screen-placement") {
    const sheet = data.sheet;
    const a = sheet.adopted;
    root.append(pairDetails([
      ["Adopted stop",a.distance_mm," mm"],
      ["Received fraction",(100*a.received_fraction_of_source_transmitted).toFixed(2)," % of source transmitted"],
      ["Outside-screen loss",(100*a.lost_fraction_outside_screen).toFixed(2)," %"],
      ["A centroid",a.centroid_a_mm.map(v=>v?.toFixed(4)).join(", ")," mm"],
      ["B centroid",a.centroid_b_mm.map(v=>v?.toFixed(4)).join(", ")," mm"],
      ["A/B centroid distance",a.centroid_distance_mm," mm"],
      ["Calibrated σx / σy",sheet.source_parameters.sigma_x_mrad+" / "+sheet.source_parameters.sigma_y_mrad," mrad"],
      ["Source T sum",sheet.source_parameters.transmission_sum," I0·cells"]]));
    const search = sheet.rail_search;
    root.append(elem("p","Full rail search (every integer stop 5–500 mm): demonstration feasible "
      + rangeText(search.demo_feasible_range_mm)+" ("+search.demo_feasible_stops_mm.length+" stops); "
      + "positioning feasible "+rangeText(search.positioning_feasible_range_mm)+" ("
      + search.positioning_feasible_stops_mm.length+" stops); both uses: "
      + (search.both_feasible_range_mm ? rangeText(search.both_feasible_range_mm) : "NO common stop")+".",
      "data-note"));
    const focus = new Set([5,25,33,34,51,52,100,125,126,200,500]);
    const rows = sheet.rail_ledger.filter(row=>focus.has(row.distance_mm))
      .map(row=>[row.distance_mm,row.received_fraction,row.lost_fraction_outside_screen,
        row.centroid_distance_mm,row.demo_brightness_ok?"pass":"—",
        row.positioning_centroid_ok?"pass":"—",row.both_uses_ok?"yes":"no"]);
    root.append(table(["D mm","Received","Lost out","dAB mm","Demo≥0.9","Pos≥0.24","Both"],rows));
    const all = elem("details");
    all.append(elem("summary","All 496 rail stops"));
    all.append(table(["D mm","Received","Lost out","A x","A y","B x","B y","dAB mm","Demo","Pos","Both"],
      sheet.rail_ledger.map(row=>[row.distance_mm,row.received_fraction,row.lost_fraction_outside_screen,
        row.centroid_a_x_mm,row.centroid_a_y_mm,row.centroid_b_x_mm,row.centroid_b_y_mm,
        row.centroid_distance_mm,row.demo_brightness_ok,row.positioning_centroid_ok,row.both_uses_ok])));
    root.append(all);
    root.append(elem("p","Use the masthead “Finite screen · 摆位单” panel to save this sheet and run the "
      + "cell-by-cell receipt against an uploaded independent real-screen original.",
      "data-note"));
  } else {
    let readings = Object.entries(data).filter(([key,value]) => key !== "method" && ["number","string"].includes(typeof value));
    if (data.radiometry) {
      readings = readings.concat([["reference_supported_pixels",data.radiometry.fully_referenced_pixels],
        ["dark_originals",data.radiometry.dark_frame_ids.join(", ")],["empty_cell_originals",data.radiometry.open_frame_ids.join(", ")]]);
    }
    if (data.source) {
      readings.push(["original_role",data.source.role],["native_name",data.source.label],["original_mask_components",data.mask_regions.components]);
    }
    if (data.calibration) readings.push(["horizontal_source_width",data.calibration.x_axis.sigma_mrad],
      ["vertical_source_width",data.calibration.y_axis.sigma_mrad]);
    if (readings.length) root.append(pairDetails(readings.slice(0,12).map(([label,value])=>[capital(label),value])));
    const images = result.layers.map(layer=>[layerTabNames[layer.id] || layer.title,layer.unit,layer.pixels_supported,
      layer.pixels_unavailable,layer.statistics.minimum,layer.statistics.maximum]);
    root.append(table(["Layer","Unit","Supported","Missing","Min","Max"],images));
  }
}

export function resizeOverlay(imageWidth,imageHeight) {
  const canvas = by("point-overlay");
  canvas.width = imageWidth;
  canvas.height = imageHeight;
  by("map-stage").style.aspectRatio = imageWidth + " / " + imageHeight;
}

export function overlay(point, profile) {
  const canvas = by("point-overlay");
  const painter = canvas.getContext("2d");
  painter.clearRect(0,0,canvas.width,canvas.height);
  if (profile) {
    const {start_px:begin,end_px:end} = profile;
    painter.strokeStyle = "#dbfbf6";painter.lineWidth = .6;
    painter.beginPath();painter.moveTo(begin[0]+.5,begin[1]+.5);
    painter.lineTo(end[0]+.5,end[1]+.5);painter.stroke();
  }
  if (!point) return;
  const [column,row] = point;
  const cx = column+.5, cy = row+.5;
  painter.lineWidth = .8;
  painter.strokeStyle = "#101927";
  painter.beginPath();painter.arc(cx,cy,5,0,Math.PI*2);painter.stroke();
  painter.lineWidth = .52;
  painter.strokeStyle = "#f7eee1";
  painter.beginPath();painter.arc(cx,cy,4.3,0,Math.PI*2);painter.stroke();
  for (const [x,y] of [[0,-1],[-1,0],[0,1],[1,0]]) {
    painter.beginPath();painter.moveTo(cx+x*4,cy+y*4);
    painter.lineTo(cx+x*6,cy+y*6);painter.stroke();
  }
}
