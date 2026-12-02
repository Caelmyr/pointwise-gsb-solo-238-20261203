"""Assess two original readings before comparing calibrated repeats."""

from dataclasses import dataclass

import numpy as np

from .geometry import Box, same_angle
from .layers import finite_stats
from .native import InputError, float_value


@dataclass(frozen=True)
class SourcePose:
    role: str
    direction: float | None
    offset: float | None
    reference_tilt: float | None

    @classmethod
    def read(cls,frame):
        spec = frame.spec
        return cls(spec.role,spec.angle_deg,spec.cutoff_mrad,spec.known_tilt_mrad)

    def compatible(self,other):
        if self.role != other.role:
            return False
        if self.direction is None or other.direction is None:
            return self.direction == other.direction
        return (same_angle(self.direction,other.direction) and self.offset == other.offset
                and self.reference_tilt == other.reference_tilt)

    def public(self):
        return {"role":self.role,"cutoff_direction_deg":self.direction,"cutoff_mrad":self.offset,
                "reference_tilt_mrad":self.reference_tilt}


def _same_specimen(first,second):
    if first.input_hash == second.input_hash:
        raise InputError("Choose a separately captured repeat for the original-pair audit.")
    if first.specimen_id != second.specimen_id:
        raise InputError("The two capture packets use different teaching specimens.")
    if not first.compatible_grid(second):
        raise InputError("Original-pair audit needs a common native detector grid and angular frame.")


def _choose(capture,setting,first):
    if setting is not None:
        return capture.frame(setting)
    if first is not None:
        return capture.frame(first.spec.id)
    options = capture.role("clear") or capture.role("cutoff") or capture.role("open")
    return options[0]


def _counts(left,right,domain):
    a,b = domain & left,domain & right
    usable = a & b
    first_only,second_only = a & ~b, b & ~a
    return usable,{"total":int(domain.sum()),"joint":int(usable.sum()),
                   "first_only":int(first_only.sum()),"repeat_only":int(second_only.sum()),
                   "missing_both":int(np.count_nonzero(domain & ~left & ~right))}


def _changes(fixed,received,common,limit):
    delta = received.raw.astype(np.float64)-fixed.raw
    measurable = delta[common]
    changed = np.abs(measurable) > limit
    return {"repeat_minus_first_adu":finite_stats(measurable),
            "observed_changes_over_threshold":int(changed.sum()),
            "biggest_absolute_change_adu":float(np.max(np.abs(measurable))) if measurable.size else None,
            "exactly_same_observed_code":int(np.count_nonzero(measurable==0)),
            "threshold_adu":limit}


def _brief(frame,pose,capture):
    return {"capture_sha256":capture.input_hash,"capture_revision":capture.revision,"frame_id":frame.spec.id,
            "original_sha256":frame.spec.raw_hash,"independent_mask_sha256":frame.spec.support_hash,
            "native_adc_interval":[capture.code_min,capture.code_max],"pose":pose.public()}


def review_original_pair(first,second,settings):
    _same_specimen(first,second)
    threshold = float_value(settings.get("threshold_adu",8),"Raw-code comparison threshold",1,60000)
    original = _choose(first,settings.get("first_frame_id"),None)
    repeated = _choose(second,settings.get("second_frame_id"),original)
    original_pose = SourcePose.read(original)
    repeat_pose = SourcePose.read(repeated)
    roi = Box.parse(settings.get("roi"),first.shape)
    area = roi.mask(first.shape)
    common,pixels = _counts(original.present,repeated.present,area)
    same_adc = first.code_min == second.code_min and first.code_max == second.code_max
    same_pose = original_pose.compatible(repeat_pose)
    identical = original.spec.raw_hash == repeated.spec.raw_hash
    same_mask = original.spec.support_hash == repeated.spec.support_hash
    difference = _changes(original,repeated,common,threshold) if same_adc and same_pose else None
    status = "comparable originals"
    if identical:
        status = "duplicated original byte stream"
    elif not same_pose or not same_adc:
        status = "different capture conditions"
    elif not pixels["joint"]:
        status = "no jointly observed pixels"
    return {"status":status,"region_px":roi.as_list(),"same_original_bytes":identical,
            "same_mask_bytes":same_mask,"same_native_pose":same_pose,"same_adc_interval":same_adc,
            "first":_brief(original,original_pose,first),"repeat":_brief(repeated,repeat_pose,second),
            "support_intersection":pixels,"raw_difference":difference,
            "method":"Check separately stored original bytes, declared capture aims, and the intersection of the two masks."}
