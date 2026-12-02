"""Repeatability and raw-code stability of the independent radiometric references."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy import ndimage as ndi

from .geometry import Box, physical_point
from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value, int_value

READOUT_LEGEND = {
    "0":"Insufficient independent reads",
    "1":"Reference stable",
    "2":"Inconsistent dark",
    "3":"Inconsistent empty-cell",
    "4":"Both inconsistent",
}


@dataclass(frozen=True)
class ReferenceStack:
    signals: np.ndarray
    valid: np.ndarray
    frame_ids: tuple
    excluded_duplicates: tuple
    excluded_selections: tuple

    @property
    def count(self):
        return self.valid.sum(axis=0,dtype=np.uint16)

    def raw_stats(self,selection):
        return [{"frame_id":label,
                 "region_pixels":int(selection.sum()),
                 "supported_pixels":int(np.count_nonzero(keep & selection)),
                 "occupied_fraction":float(np.count_nonzero(keep & selection)/selection.sum()),
                 "code_adu":finite_stats(code[keep & selection])}
                for label,code,keep in zip(self.frame_ids,self.signals,self.valid)]

    def pair_report(self,selection,threshold):
        rows = []
        for a,b in combinations(range(len(self.frame_ids)),2):
            common = selection & self.valid[a] & self.valid[b]
            values = self.signals[b][common]-self.signals[a][common]
            center = float(np.median(values)) if len(values) else None
            if center is None:
                residual = values
            else:
                residual = values-center
            rows.append({"first":self.frame_ids[a],"second":self.frame_ids[b],
                         "paired_pixels":int(common.sum()),"median_second_minus_first_adu":center,
                         "residual":finite_stats(residual),
                         "pixels_outside_limit":int(np.count_nonzero(np.abs(values)>threshold)),
                         "relative_pair_support":float(common.sum()/selection.sum())})
        return rows


def _native_reference(capture, role, choice, guard):
    originals = capture.role(role)
    if choice is not None:
        if not isinstance(choice,list) or not choice or len(choice) > 16:
            raise InputError(f"Choose one to sixteen {role} original images.")
        selected = [capture.frame(name,{role}) for name in choice]
        if len({frame.spec.id for frame in selected}) != len(selected):
            raise InputError(f"Do not list the same {role} original twice.")
    else:
        if len(originals) > 16:
            raise InputError(f"Select up to sixteen {role} originals for the stability review.")
        selected = list(originals)
    chosen = []
    rejected = []
    fingerprints = set()
    for item in selected:
        if item.spec.raw_hash in fingerprints:
            rejected.append(item.spec.id)
        else:
            chosen.append(item)
            fingerprints.add(item.spec.raw_hash)
    packed = np.stack([frame.raw for frame in chosen]).astype(float)
    valid = np.stack([frame.present for frame in chosen])
    valid &= packed < (capture.code_max-guard)
    if role == "open":
        valid &= packed > (capture.code_min+guard)
    selection_ids = tuple(frame.spec.id for frame in selected)
    return ReferenceStack(packed,valid,tuple(frame.spec.id for frame in chosen),
                          tuple(rejected),tuple(frame.spec.id for frame in originals if frame.spec.id not in selection_ids))


@dataclass(frozen=True)
class DifferenceStats:
    count: np.ndarray
    reviewed: np.ndarray
    peak_distance: np.ndarray
    standard_deviation: np.ndarray
    estimated_center: np.ndarray
    bad: np.ndarray

    def report(self,selection):
        compare = selection & self.reviewed
        fails = compare & self.bad
        return {"qualified_pixels":int(compare.sum()),
                "rejected_pixels":int(fails.sum()),
                "insufficient_pixels":int(np.count_nonzero(selection & ~self.reviewed)),
                "peak_difference_adu":finite_stats(self.peak_distance[compare]),
                "per_pixel_standard_deviation_adu":finite_stats(self.standard_deviation[compare]),
                "reference_mean_adu":finite_stats(self.estimated_center[compare])}

    def per_pixel(self,column,row):
        at = (row,column)
        ok = bool(self.reviewed[at])
        return {"independent_count":int(self.count[at]),"supported":ok,
                "reference_mean_adu":float(self.estimated_center[at]) if ok else None,
                "standard_deviation_adu":float(self.standard_deviation[at]) if ok else None,
                "peak_delta_adu":float(self.peak_distance[at]) if ok else None,
                "exceeds_peak_threshold":bool(self.bad[at]) if ok else None}


def _differences(stack,minimum,limit):
    count = stack.count
    reviewed = count >= minimum
    low = np.min(np.where(stack.valid,stack.signals,np.inf),axis=0)
    high = np.max(np.where(stack.valid,stack.signals,-np.inf),axis=0)
    extent = np.zeros(count.shape,dtype=float)
    np.subtract(high,low,out=extent,where=reviewed)
    available = np.where(stack.valid,stack.signals,0.)
    average = np.zeros(count.shape,dtype=float)
    np.divide(available.sum(axis=0),count,out=average,where=reviewed)
    delta = np.where(stack.valid,stack.signals-average,0.)
    variance = np.zeros(count.shape,dtype=float)
    np.divide(np.square(delta).sum(axis=0),count-1,out=variance,where=reviewed)
    return DifferenceStats(count,reviewed,extent,np.sqrt(variance),average,reviewed & (extent>limit))


def _readouts(capture, statuses, selected, minimum_cluster):
    to_find = selected & (statuses >= 2)
    labels,n = ndi.label(to_find)
    counts = np.bincount(labels.ravel())[1:]
    extents = ndi.find_objects(labels)
    retained = []
    for index in np.flatnonzero(counts >= minimum_cluster):
        ys,xs = extents[index]
        cells = (labels[ys,xs] == index+1)
        rows,columns = np.where(cells)
        column,row = float(columns.mean()+xs.start),float(rows.mean()+ys.start)
        values = statuses[ys,xs][cells]
        group = {str(category):int(np.count_nonzero(values == category)) for category in (2,3,4)}
        retained.append({"area_mm2":int(counts[index])*capture.spacing_mm**2,
                         "sources":group,"center_pixel":[column,row],"pixels":int(counts[index]),
                         "bounds_exclusive_px":[xs.start,ys.start,xs.stop,ys.stop]}
                        | physical_point(capture,column,row))
    retained.sort(key=lambda stats:(-stats["pixels"],stats["bounds_exclusive_px"]))
    return int(n),retained[:100]


def _review_source(data,level,selection,limit):
    return level.report(selection) | {
        "peak_limit_adu":limit,
        "selected_originals":list(data.frame_ids),
        "duplicates_by_original_bytes":list(data.excluded_duplicates),
        "not_in_selected_set":list(data.excluded_selections),
        "individual_exposures":data.raw_stats(selection),
        "coincident_pairs":data.pair_report(selection,limit),
    }


def _map_layer(data, region, identity, name, limit):
    flags = np.zeros(data.count.shape,dtype=np.uint16)
    mark(flags,~data.reviewed,Reason.PARTNER_MISSING)
    mark(flags,~region,Reason.OUTSIDE_REGION)
    return Layer.build(identity,name,"ADU","magnitude",data.peak_distance,flags,(0,max(limit*2,6)))


def detector_stability(capture, config):
    roi = Box.parse(config.get("roi"),capture.shape)
    region = roi.mask(capture.shape)
    guard = int_value(config.get("guard_adu",3),"ADC safety margin",0,40)
    if 2*guard >= capture.code_max-capture.code_min:
        raise InputError("The margin must permit an in-range detector reading.")
    need = int_value(config.get("independent_reads",2),"Required number of independent images",2,16)
    minimum_cluster = int_value(config.get("minimum_cluster",4),"Minimum defect area (pixels)",1,10000)
    dark_limit = float_value(config.get("dark_stability_adu",5),"Covered-reading stability",1,5000)
    open_limit = float_value(config.get("open_stability_adu",9),"Empty-cell reading stability",1,5000)
    dark = _native_reference(capture,"dark",config.get("dark_ids"),guard)
    opened = _native_reference(capture,"open",config.get("open_ids"),guard)
    reference_a = _differences(dark,need,dark_limit)
    reference_b = _differences(opened,need,open_limit)
    surveyed = reference_a.reviewed & reference_b.reviewed & region
    code = np.zeros(region.shape,dtype=np.uint8)
    code[surveyed] = 1 + reference_a.bad[surveyed] + 2*reference_b.bad[surveyed]
    cluster_count,patches = _readouts(capture,code,region,minimum_cluster)
    totals = {code_value:int(np.count_nonzero(region & (code==int(code_value)))) for code_value in READOUT_LEGEND}
    flags = np.zeros(code.shape,dtype=np.uint16)
    mark(flags,~region,Reason.OUTSIDE_REGION)
    maps = (
        Layer.build("reference-stability","Native reference stability","class","zones",code,flags,(0,4)),
        _map_layer(reference_a,region,"dark-stability","Covered-source peak difference",dark_limit),
        _map_layer(reference_b,region,"open-stability","Empty-cell peak difference",open_limit)
    )
    receipt = {"region":roi.as_list(),"native_independent_count_required":need,
               "legend":READOUT_LEGEND,"class_counts":totals,"connected_defect_regions":cluster_count,
               "defect_regions":patches,"covered_reference":_review_source(dark,reference_a,region,dark_limit),
               "empty_reference":_review_source(opened,reference_b,region,open_limit),
               "method":"Range and sample standard deviation of independent original codes at each native cell."}
    return maps,receipt


def reference_point(capture, column,row,config):
    guard = int_value(config.get("guard_adu",3),"ADC safety margin",0,40)
    need = int_value(config.get("independent_reads",2),"Required independent observations",2,16)
    report = {}
    for role,limit_name,limit_default in (("dark","dark_stability_adu",5),("open","open_stability_adu",9)):
        limit = float_value(config.get(limit_name,limit_default),"Maximum permitted range",1,5000)
        stack = _native_reference(capture,role,config.get(f"{role}_ids"),guard)
        checked = _differences(stack,need,limit)
        report[role] = checked.per_pixel(column,row) | {
            "counts":{frame:int(values[row,column]) if mask[row,column] else None
                      for frame,values,mask in zip(stack.frame_ids,stack.signals,stack.valid)}}
    return report
