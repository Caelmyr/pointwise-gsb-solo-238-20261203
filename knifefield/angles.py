"""Recover ordinary opposed-cutoff angular maps and their orthogonal vector resultant."""

from dataclasses import dataclass

import numpy as np
from scipy.special import ndtri

from .geometry import angular_delta, orientation, same_angle
from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value

MIN_FRACTION = .035
MAX_FRACTION = .965


@dataclass(frozen=True)
class Opposed:
    radiometry: object
    primary: object
    secondary: object
    flags: np.ndarray
    proportion: np.ndarray
    paired_signal: np.ndarray

    @property
    def aim(self):
        return self.primary.spec.angle_deg

    @property
    def cutoff(self):
        return self.primary.spec.cutoff_mrad

    def source_ids(self):
        return [self.primary.spec.id, self.secondary.spec.id]

    def correct_deflection(self, calibration, lo=MIN_FRACTION):
        center, width = calibration.project(self.aim)
        flags = self.flags.copy()
        limits = (lo, 1-lo)
        tail = (self.proportion < limits[0]) | (self.proportion > limits[1])
        mark(flags, (flags == 0) & tail, Reason.ANGULAR_TAIL)
        a = np.clip(self.proportion, lo, 1-lo)
        pixels = center + self.cutoff + width * ndtri(a)
        bound = max(.45, float(width * abs(ndtri(lo)) + abs(center + self.cutoff)))
        return pixels, flags, bound


def _is_opposed(primary, secondary):
    return (same_angle((primary.spec.angle_deg+180)%360, secondary.spec.angle_deg)
            and abs(primary.spec.cutoff_mrad+secondary.spec.cutoff_mrad) < 1e-5)


def _select_pair(capture, target, supplied):
    if supplied is not None:
        if not isinstance(supplied, list) or len(supplied) != 2 or supplied[0] == supplied[1]:
            raise InputError("Choose two different cutoff exposures in native order.")
        primary, secondary = [capture.frame(item,{"cutoff"}) for item in supplied]
        if target is not None and not same_angle(primary.spec.angle_deg,target):
            raise InputError(f"First capture direction must be {target}° for this orthogonal basis.")
    else:
        if target is None:
            target = 0
        candidates = capture.role("cutoff")
        pairs = [(a,b) for a in candidates for b in candidates
                 if same_angle(a.spec.angle_deg,target) and _is_opposed(a,b)]
        if len(pairs) != 1:
            raise InputError(f"Choose a unique opposed {target}° pair from the native originals.")
        primary, secondary = pairs[0]
    if not _is_opposed(primary,secondary):
        raise InputError("The two directions and cutoffs must be complementary in the measured native frame.")
    return primary,secondary


def build_opposed(radiometry, target=None, ids=None, minimum_sum=.08):
    minimum_sum = float_value(minimum_sum,"Minimum combined response",.02,.65)
    primary,secondary = _select_pair(radiometry.capture,target,ids)
    positive,pflag = radiometry.normalized(primary)
    negative,nflag = radiometry.normalized(secondary)
    flags = pflag | nflag
    mark(flags, (pflag == 0) ^ (nflag == 0), Reason.PARTNER_MISSING)
    summed = positive+negative
    not_physical = ((positive < -.005) | (negative < -.005)
                    | (summed < minimum_sum) | (summed > 1.04))
    mark(flags, (flags == 0) & not_physical, Reason.PHYSICAL_RANGE)
    ratio = np.full(positive.shape,.5)
    np.divide(positive,summed,out=ratio,where=flags == 0)
    return Opposed(radiometry,primary,secondary,flags,ratio,summed)


def pair_maps(pair, calibration, tail_minimum):
    pixels, flags, bound = pair.correct_deflection(calibration,tail_minimum)
    maps = (Layer.build("axis-deflection","Signed deflection projected on cutoff normal","mrad","diverging",
                        pixels,flags,(-bound,bound)),
            Layer.build("fraction-first","Fraction seen by first cutoff","fraction","sequential",
                        pair.proportion,pair.flags,(0,1)),
            Layer.build("pair-signal","Sum of opposed responses","fraction","sequential",
                        pair.paired_signal,pair.flags,(0,1)))
    return maps


@dataclass(frozen=True)
class VectorField:
    px: np.ndarray
    py: np.ndarray
    xflags: np.ndarray
    yflags: np.ndarray
    xb: float
    yb: float
    x_pair: Opposed
    y_pair: Opposed

    @property
    def joint_flags(self):
        return self.xflags | self.yflags

    @property
    def magnitude(self):
        return np.hypot(self.px,self.py)

    def project(self, angle):
        x,y = orientation(angle)
        if same_angle(angle,0) or same_angle(angle,180):
            return x * self.px, self.xflags
        if same_angle(angle,90) or same_angle(angle,270):
            return y * self.py, self.yflags
        return x * self.px + y * self.py, self.joint_flags

    def array_maps(self):
        zero_flags = self.joint_flags.copy()
        mag = self.magnitude
        mark(zero_flags,(zero_flags == 0) & (mag < .012), Reason.PHYSICAL_RANGE)
        return (
            Layer.build("deflection-x","Horizontal angular deflection","mrad","diverging",
                        self.px,self.xflags,(-self.xb,self.xb)),
            Layer.build("deflection-y","Vertical angular deflection","mrad","diverging",
                        self.py,self.yflags,(-self.yb,self.yb)),
            Layer.build("magnitude","Angular deflection magnitude","mrad","magnitude",
                        mag,self.joint_flags,(0,max(self.xb,self.yb))),
            Layer.build("orientation","Direction clockwise from the horizontal","degrees","phase",
                        np.degrees(np.arctan2(self.py,self.px))%360,zero_flags,(0,360)),
        )

    def report(self):
        return {"horizontal_originals":self.x_pair.source_ids(),
                "vertical_originals":self.y_pair.source_ids(),
                "horizontal_support":int((self.xflags == 0).sum()),
                "vertical_support":int((self.yflags == 0).sum()),
                "joint_support":int((self.joint_flags == 0).sum()),
                "weak_directions_suppressed_below_mrad":.012,
                "method":"Use complementary original responses and the saved independent global width fit on each native axis."}


def vector_field(radiometry, calibration, x_ids, y_ids, minimum_sum, tail_minimum):
    x_pair = build_opposed(radiometry,0,x_ids,minimum_sum)
    y_pair = build_opposed(radiometry,90,y_ids,minimum_sum)
    px,xf,xb = x_pair.correct_deflection(calibration,tail_minimum)
    py,yf,yb = y_pair.correct_deflection(calibration,tail_minimum)
    return VectorField(px,py,xf,yf,xb,yb,x_pair,y_pair)


def branch_report(pair, calibration, tail_minimum):
    values, flags, _ = pair.correct_deflection(calibration,tail_minimum)
    return {"native_direction_deg":pair.aim,"native_cutoff_mrad":pair.cutoff,
            "original_frames":pair.source_ids(),
            "calibrated_fraction_interval":[tail_minimum,1-tail_minimum],
            "deflection":finite_stats(values[flags == 0]),
            "method":"Normalize the first response by the measured complementary total, invert the calibrated global response."}
