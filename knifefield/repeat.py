"""Compare two immutable scans in their shared native optical frame."""

import numpy as np

from .geometry import Box
from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value


def _review_pair(initial, later):
    if initial.input_hash == later.input_hash or initial.revision == later.revision:
        raise InputError("A repeat requires a different acquisition of the same specimen.")
    if initial.specimen_id != later.specimen_id:
        raise InputError("The two originals represent different teaching specimens.")
    if not initial.compatible_grid(later):
        raise InputError("Repeat input does not preserve native pixel centers and the angular frame.")


def _change_class(support, second_support, region, change, limit):
    within = region & support & second_support
    codes = np.zeros(region.shape,dtype=float)
    codes[region & support & ~second_support] = 1
    codes[region & second_support & ~support] = 2
    codes[within & (change <= limit)] = 3
    codes[within & (change > limit)] = 4
    return codes,within


def _layer_flags(a,b,region):
    flags = a | b
    mark(flags,(a == 0) ^ (b == 0),Reason.INCOMPLETE_REPEAT)
    mark(flags,~region,Reason.OUTSIDE_REGION)
    return flags


def _dominant_direction(dx, dy, common):
    if not np.any(common):
        return {"mean_x":None,"mean_y":None,"mean_magnitude":None,"mean_bearing":None}
    x,y = float(dx[common].mean()),float(dy[common].mean())
    length = np.hypot(x,y)
    return {"mean_x":x,"mean_y":y,"mean_magnitude":float(length),
            "mean_bearing":float(np.degrees(np.arctan2(y,x))%360) if length >= .012 else None}


def _group_report(codes,change,region,common):
    data = finite_stats(change[common])
    return {"total_pixels":int(region.sum()),
            "compared":int(common.sum()),
            "first_only":int(np.count_nonzero(codes == 1)),
            "repeat_only":int(np.count_nonzero(codes == 2)),
            "within_tolerance":int(np.count_nonzero(codes == 3)),
            "above_tolerance":int(np.count_nonzero(codes == 4)),
            "both_missing":int(np.count_nonzero(region & (codes == 0))),
            "statistics":data}


def difference(first, second, a, b, t1, t2, options):
    _review_pair(first,second)
    angle_tolerance = float_value(options.get("angle_tolerance_mrad",.09),
                                  "Repeat change threshold in milliradians",.005,2)
    intensity_tolerance = float_value(options.get("transmission_tolerance",.035),
                                      "Repeat transmission threshold",.002,.9)
    box = Box.parse(options.get("roi"),first.shape)
    region = box.mask(first.shape)
    dx,dy = b.px-a.px,b.py-a.py
    angle_change = np.hypot(dx,dy)
    intensity_change = t2.values-t1.values
    angular_map,joint = _change_class(a.joint_flags == 0,b.joint_flags == 0,region,angle_change,angle_tolerance)
    intensity_map,ti_joint = _change_class(t1.valid,t2.valid,region,np.abs(intensity_change),intensity_tolerance)
    area_flags = np.zeros(first.shape,dtype=np.uint16)
    mark(area_flags,~region,Reason.OUTSIDE_REGION)
    xflags = _layer_flags(a.xflags,b.xflags,region)
    yflags = _layer_flags(a.yflags,b.yflags,region)
    both_flags = _layer_flags(a.joint_flags,b.joint_flags,region)
    transmission_flags = _layer_flags(t1.flags,t2.flags,region)
    width = max(.3,1.7*angle_tolerance)
    intensity_scale = max(.07,1.7*intensity_tolerance)
    maps = (
        Layer.build("repeat-class","Angular repeat evidence","class","zones",angular_map,area_flags,(0,4)),
        Layer.build("repeat-vector","Repeat angular change","mrad","magnitude",angle_change,both_flags,(0,width)),
        Layer.build("repeat-x","Repeat horizontal deflection − first","mrad","diverging",dx,xflags,(-width,width)),
        Layer.build("repeat-y","Repeat vertical deflection − first","mrad","diverging",dy,yflags,(-width,width)),
        Layer.build("repeat-transmission","Repeat direct transmission − first","fraction","diverging",
                    intensity_change,transmission_flags,(-intensity_scale,intensity_scale)),
        Layer.build("repeat-transmission-class","Transmission repeat evidence","class","zones",
                    intensity_map,area_flags,(0,4))
    )
    result = {"first_revision":first.revision,"repeat_revision":second.revision,
              "angular_frame":first.angular_frame,"region_px":box.as_list(),
              "angle_tolerance_mrad":angle_tolerance,"transmission_tolerance":intensity_tolerance,
              "angular_change":_group_report(angular_map,angle_change,region,joint),
              "transmission_change_magnitude":_group_report(intensity_map,np.abs(intensity_change),region,ti_joint),
              "net_angular_change":_dominant_direction(dx,dy,joint),
              "legend":{"0":"Missing both","1":"First only","2":"Repeat only",
                        "3":"Compared within threshold","4":"Compared above threshold"},
              "method":"Recalibrate independent acquisitions separately; compare paired native detector cells."}
    return maps,result
