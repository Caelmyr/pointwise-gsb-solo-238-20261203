"""Receiver mean-angle acceptance regions, with area and component support."""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi

from .geometry import Box, physical_point
from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value, int_value

CLASSES = {
    0: "Unavailable bearing",
    1: "Centerline inside angular aperture",
    2: "Centerline in guard band",
    3: "Centerline outside angular aperture"
}


@dataclass(frozen=True)
class Receiver:
    target_x: float
    target_y: float
    radius: float
    guard: float

    @classmethod
    def parse(cls, config):
        x = float_value(config.get("aim_x_mrad",0),"Receiving axis X", -2.5,2.5)
        y = float_value(config.get("aim_y_mrad",0),"Receiving axis Y", -2.5,2.5)
        radius = float_value(config.get("half_angle_mrad",.46),"Aperture half angle",.04,3)
        guard = float_value(config.get("guard_mrad",.045),"Angular guard band",0,1)
        if guard >= radius:
            raise InputError("The guard band must be smaller than the receiving half-angle.")
        return cls(x,y,radius,guard)

    def public(self):
        return {"aim_x_mrad":self.target_x,"aim_y_mrad":self.target_y,
                "half_angle_mrad":self.radius,"guard_mrad":self.guard}


def _border_flags(region_support, valid):
    empty = region_support & ~valid
    touching = ndi.binary_dilation(empty) & valid
    edge = region_support & ~ndi.binary_erosion(region_support, border_value=0)
    return touching,edge


def _component_rows(regions, code, allowed, support, region, grid, minimum):
    neighborhoods = (regions == code) & allowed
    labels,count = ndi.label(neighborhoods)
    if not count:
        return []
    adjacent_gap,region_edge = _border_flags(allowed,support)
    found = []
    counts = np.bincount(labels.ravel())[1:]
    windows = ndi.find_objects(labels)
    for index in np.flatnonzero(counts >= minimum):
        window = windows[index]
        mask = labels[window] == index+1
        observed = int(counts[index])
        local_r,local_c = np.where(mask)
        row = float(local_r.mean())+window[0].start
        column = float(local_c.mean())+window[1].start
        original = [window[1].start,window[0].start,window[1].stop,window[0].stop]
        found.append({"class_code":code,"area_mm2":observed*grid.spacing_mm**2,
                      "pixels":observed,"center":[column,row],"bounds_exclusive_px":original,
                      "touches_missing_measurement":bool(np.any(mask & adjacent_gap[window])),
                      "touches_region_boundary":bool(np.any(mask & region_edge[window]))}
                     | physical_point(grid,column,row))
    found.sort(key=lambda row: (-row["pixels"],row["bounds_exclusive_px"]))
    return found


def angular_acceptance(capture, field, config):
    receiver = Receiver.parse(config)
    zone = Box.parse(config.get("roi"),capture.shape)
    minimum_patch = int_value(config.get("min_component_px",12),"Minimum component pixels",1,10000)
    region = zone.mask(capture.shape)
    supported = region & (field.joint_flags == 0)
    off_axis = np.hypot(field.px-receiver.target_x,field.py-receiver.target_y)
    margin = receiver.radius-off_axis
    codes = np.zeros(capture.shape,dtype=np.uint8)
    codes[supported & (margin > receiver.guard)] = 1
    codes[supported & (np.abs(margin) <= receiver.guard)] = 2
    codes[supported & (margin < -receiver.guard)] = 3
    grid_flags = field.joint_flags.copy()
    mark(grid_flags,~region,Reason.OUTSIDE_REGION)
    just_region = np.zeros(capture.shape,dtype=np.uint16)
    mark(just_region,~region,Reason.OUTSIDE_REGION)
    scale = max(.24,receiver.radius)
    maps = (
        Layer.build("angle-class","Angular centerline receipt","class","zones",codes,just_region,(0,3)),
        Layer.build("angle-margin","Angle margin to receiving cone","mrad","diverging",
                    margin,grid_flags,(-scale,scale)),
        Layer.build("off-axis","Angular distance from receiving axis","mrad","magnitude",
                    off_axis,grid_flags,(0,scale*2))
    )
    groups = {str(code):int(np.count_nonzero(region & (codes == code))) for code in CLASSES}
    components = _component_rows(codes,1,region,supported,zone,capture,minimum_patch)
    components += _component_rows(codes,3,region,supported,zone,capture,minimum_patch)
    result = receiver.public() | {
        "region_px":zone.as_list(),"pixel_area_mm2":capture.spacing_mm**2,
        "legend":{str(code):name for code,name in CLASSES.items()},
        "class_counts":groups,"class_areas_mm2":{code:count*capture.spacing_mm**2 for code,count in groups.items()},
        "components":components[:200],"matching_components":len(components),
        "signed_margin":finite_stats(margin[supported]),
        "method":"Classify measured mean deflection relative to a receiving angular cone. This report estimates centerline reach only."
    }
    return maps,result
