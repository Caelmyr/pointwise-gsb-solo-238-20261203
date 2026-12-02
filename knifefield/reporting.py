"""Native coordinates, measured results and support flags in structured exports."""

from io import StringIO
import csv
import re

import numpy as np

from .geometry import Box, physical_point
from .layers import explain
from .native import InputError, points

_MAX_CSV_PIXELS = 80_000


def _spreadsheet_cell(value):
    if value is None:
        return ""
    if isinstance(value,str):
        literal = value.lstrip()
        # Prevent imported labels and notes from being executed by spreadsheet
        # applications. Signed serialized numbers should remain numeric.
        if literal[:1] in {"=","@","+","-"}:
            if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?",literal):
                return "'"+value
    return value


def _write_row(writer, values):
    writer.writerow([_spreadsheet_cell(value) for value in values])


def csv_table(columns, records):
    target = StringIO(newline="")
    writer = csv.writer(target)
    _write_row(writer,columns)
    for row in records:
        _write_row(writer,row)
    return target.getvalue().encode("utf-8")


def _compact_number(number):
    return None if number is None else f"{number:.10g}"


def _profile_rows(summary):
    identities = [item["id"] for item in summary["charts"]]
    raw_source_ids = summary["raw_source_ids"]
    columns = ["sample","column","row","x_mm","y_mm","on_path_mm"]
    columns += [f"{channel}_raw_adu" for channel in raw_source_ids]
    columns += [f"{series}_{item['unit']}" for series,item in zip(identities,summary["charts"])]
    columns += [f"{series}_unavailable" for series in identities]
    for row in summary["samples"]:
        fixed = [row[key] for key in ("index","column","row","x_mm","y_mm","distance_mm")]
        raw = [row["raw_adu"][name] for name in raw_source_ids]
        calibrated = [_compact_number(row["values"][name]) for name in identities]
        support = [" / ".join(row["unavailable"].get(name,[])) for name in identities]
        yield (columns,fixed+raw+calibrated+support)


def _calibration_rows(summary):
    columns = ["direction_deg","original","known_tilt_mrad","cutoff_mrad","normalized",
               "fit_fraction","residual","supported_pixels","used_in_fit","fraction_iqr"]
    for name in ("x_axis","y_axis"):
        definition = summary[name]
        for source in definition["independent_rows"]:
            yield (columns, [definition["axis_deg"],source["frame_id"],source["known_tilt_mrad"],
                             source["cutoff_mrad"],source["response"],source["fitted_response"],
                             source["residual"],source["supported_pixels"],source["used"],
                             source["interquartile_range"]])


def _acceptance_rows(summary):
    columns = ["class","pixels","area_mm2","column_center","row_center","x_mm","y_mm",
                "left","top","right_exclusive","bottom_exclusive",
                "touches_missing_measurement","touches_region_boundary"]
    for item in summary["components"]:
        yield (columns,[item["class_code"],item["pixels"],item["area_mm2"],*item["center"],
                        item["x_mm"],item["y_mm"],*item["bounds_exclusive_px"],
                        item["touches_missing_measurement"],item["touches_region_boundary"]])


def _coverage_rows(summary):
    frame_ids = summary["frame_ids"]
    columns = ["reference_frame"]+frame_ids
    for frame_id, adjacent in zip(frame_ids,summary["pair_overlap_pixel_count"]):
        yield (columns,[frame_id]+adjacent)


def _radiometry_rows(summary):
    columns = ["support_class","description","pixels"]
    for code,value in summary["counts_by_class"].items():
        yield (columns,[code,summary["legend"][code],value])


def _station_rows(summary):
    columns = ["station","column","row","x_mm","y_mm","radius_mm","supported_pixels",
               "total_requested_pixels","joint_support_fraction","meets_minimum_support",
               "mean_x_mrad","mean_y_mrad","mean_resultant_mrad","mean_transmission","bearing_deg"]
    for record in summary["stations"]:
        sample = record["angular_resultant"]
        area = record["optical_distribution"]["direct_transmission"]["mean"]
        yield (columns,[record["id"],*(record[key] for key in columns[1:10]),sample["x_mrad"],
                        sample["y_mrad"],sample["resultant_mrad"],area,sample["bearing_deg"]])


def _reference_stability_csv(summary):
    columns = ["kind","first","second","shared_original_pixels","median_difference_adu",
               "peak_limit_adu","outside","residual_rms_adu"]
    for name,kind in (("covered_reference","covered"),("empty_reference","empty-cell")):
        item = summary[name]
        for adjacent in item["coincident_pairs"]:
            yield (columns,[kind,adjacent["first"],adjacent["second"],adjacent["paired_pixels"],
                            adjacent["median_second_minus_first_adu"],item["peak_limit_adu"],
                            adjacent["pixels_outside_limit"],adjacent["residual"]["rms"]])


def _reference_witness_csv(summary):
    columns = ["reference_witness","withheld_bytes_match","additional_omitted","refit",
               "original_calibration_center_mrad","center_shift_mrad","width_shift_mrad","fraction_shift"]
    for attempted in summary["additional_omission_sensitivity"]:
        yield (columns,[summary["frame_id"],", ".join(summary["excluded_matching_raw_bytes"]),
                        attempted["also_omitted"],attempted["can_refit"],summary["axis_fit"]["center_mrad"],
                        attempted.get("center_shift_mrad"),attempted.get("width_shift_mrad"),
                        attempted.get("expected_fraction_shift")])


def _path_fields(value, chain=()):
    if isinstance(value,dict):
        for key,item in value.items():
            yield from _path_fields(item,chain+(key,))
    elif isinstance(value,list):
        for index,item in enumerate(value):
            yield from _path_fields(item,chain+(str(index+1),))
    else:
        yield chain,value


def _source_check_csv(summary):
    columns = ["check","original","section","measurement","value"]
    nested = summary["detail"]
    preferred = ("statistics","decision","cells","references","profile","windows","gaps","peaks",
                 "modulation","contrasts","segments","candidates","levels","paths","crossings","matrix",
                 "fit_markers","first_crossings","second_crossings","unmeasured_spans","measurements")
    active = [one for one in preferred if one in nested]
    for domain in active:
        for path,value in _path_fields(nested[domain]):
            yield (columns,[summary["check"]," + ".join(summary["input_frame_ids"]),domain," / ".join(path),value])


def _raw_review_csv(summary):
    columns = ["original","partition","first_adu","upper_edge_adu","pixels","description"]
    selected = summary["source"]["id"]
    hist = summary["histogram"]
    bins = hist["edges_adu"]
    for index,count in enumerate(hist["counts"]):
        yield (columns,[selected,"histogram",bins[index],bins[index+1],count,
                        "Upper edge excluded except in the final bin."])
    for key,label in (("original_pixels","Native region"),("observable_pixels","Independently present"),
                      ("missing_pixels","Missing from mask"),("floor_pixels","Native floor"),
                      ("ceiling_pixels","Native ceiling")):
        yield (columns,[selected,"summary",None,None,summary[key],label])


def domain_csv(analysis):
    special = {"profile":_profile_rows,"axis-calibration":_calibration_rows,
               "acceptance":_acceptance_rows,"coverage":_coverage_rows,
               "radiometry-coverage":_radiometry_rows,"stations":_station_rows,
               "reference-stability":_reference_stability_csv,"reference-witness":_reference_witness_csv,
               "source-check":_source_check_csv,"raw-review":_raw_review_csv}
    renderer = special.get(analysis.operation)
    if renderer is None:
        columns = ["layer","title","unit","pixels_supported","pixels_unavailable",
                   "minimum","maximum","mean","median","p95","rms"]
        rows = []
        for layer in analysis.layers:
            summary = layer.payload()
            stats = summary["statistics"]
            rows.append([layer.identity,layer.title,layer.unit,summary["pixels_supported"],
                        summary["pixels_unavailable"],*(stats[name] for name in columns[5:])])
        return csv_table(columns,rows)
    rows = list(renderer(analysis.summary))
    if not rows:
        return csv_table(["information"],[["No records matched the current measurement."]])
    return csv_table(rows[0][0],(values for _,values in rows))


def pixels_csv(capture, layer, region=None):
    box = Box.parse(region,capture.shape)
    if box.pixel_count > _MAX_CSV_PIXELS or layer.values.shape != capture.shape:
        raise InputError("The requested export exceeds the native layer grid.")
    rows = io_pixels(capture,layer,box)
    columns = ["column","row","x_mm","y_mm","value","unit","support_code","unavailable_reasons"]
    return csv_table(columns,rows)


def io_pixels(capture,layer,box):
    for row in range(box.top,box.bottom):
        for column in range(box.left,box.right):
            record = layer.point(column,row)
            world = physical_point(capture,column,row)
            yield [column,row,world["x_mm"],world["y_mm"],_compact_number(record["value"]),
                   record["unit"],record["flags"]," / ".join(record["reasons"])]


def result_point(capture, analysis, at):
    column,row = points(at,capture.shape,"Result pixel")
    values = {layer.identity:layer.point(column,row) for layer in analysis.layers}
    return physical_point(capture,column,row) | {"column":column,"row":row,"measurements":values}


def _checksum_pair(a,b):
    if a.identity != b.identity:
        return {"layer":a.identity,"pass":False,"difference":"layer identities disagree"}
    if a.values.shape != b.values.shape:
        return {"layer":a.identity,"pass":False,"difference":"image grids disagree"}
    if not np.array_equal(a.flags,b.flags):
        return {"layer":a.identity,"pass":False,"difference":"independent support flags disagree"}
    keep = a.valid
    if not np.allclose(a.values[keep],b.values[keep],rtol=0,atol=1e-12):
        return {"layer":a.identity,"pass":False,"difference":"valid result values disagree",
                "max_abs":float(np.max(np.abs(a.values[keep]-b.values[keep])))}
    return {"layer":a.identity,"pass":True,"compared_pixels":int(keep.sum()),
            "max_abs":float(np.max(np.abs(a.values[keep]-b.values[keep]))) if np.any(keep) else None}


def replay_check(frozen,current):
    same_id = (frozen.operation == current.operation and frozen.version == current.version
               and frozen.input_hashes == current.input_hashes and frozen.options == current.options)
    same_summary = frozen.summary == current.summary
    same_count = len(frozen.layers) == len(current.layers)
    layers = [_checksum_pair(prior,new) for prior,new in zip(frozen.layers,current.layers)] if same_count else []
    return {"ok":same_id and same_summary and same_count and all(row["pass"] for row in layers),
            "same_engine_recipe":same_id,"same_report":same_summary,
            "same_layer_count":same_count,"layers":layers}
