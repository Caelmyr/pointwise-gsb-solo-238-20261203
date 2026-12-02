"""Fit global finite-source reference curves from independent known tilts."""

from dataclasses import dataclass

import numpy as np
from scipy.special import ndtr, ndtri

from .geometry import Box, orientation, same_angle
from .layers import finite_stats
from .native import InputError

REF_MIN_SAMPLES = 20
FIT_MIN_SELECT = 4
REF_CENTRAL_ZONE = (.04, .96)
MAX_FIT_RMS = .026


@dataclass(frozen=True)
class TracePoint:
    frame_id: str
    deflection_mrad: float
    cutoff_mrad: float
    ideal_fraction: float
    iqr: float
    pixels: int
    used: bool

    @property
    def effective_tilt(self):
        return self.deflection_mrad - self.cutoff_mrad

    def browser(self):
        return {"frame_id":self.frame_id, "known_tilt_mrad":self.deflection_mrad,
                "cutoff_mrad":self.cutoff_mrad, "response":self.ideal_fraction,
                "interquartile_range":self.iqr, "supported_pixels":self.pixels, "used":self.used}


@dataclass(frozen=True)
class AxisFit:
    axis_deg: float
    center_mrad: float
    width_mrad: float
    points: tuple[TracePoint, ...]
    residuals: tuple[float, ...]

    def estimate(self, deflection, cutoff):
        return ndtr((deflection - self.center_mrad - cutoff)/self.width_mrad)

    def inverse(self, normalized, cutoff=0):
        return self.center_mrad + cutoff + self.width_mrad * ndtri(normalized)

    def browser(self):
        records = []
        for point, residual in zip(self.points, self.residuals):
            predicted = point.ideal_fraction-residual
            records.append(point.browser() | {"fitted_response":float(predicted), "residual":residual})
        used = np.array([residual for point,residual in zip(self.points,self.residuals) if point.used])
        return {"axis_deg":self.axis_deg, "center_mrad":self.center_mrad,
                "sigma_mrad":self.width_mrad, "fit_residual":finite_stats(used),
                "independent_rows":records}


@dataclass(frozen=True)
class GeometryFit:
    x: AxisFit
    y: AxisFit
    roi: Box

    def project(self, angle):
        x, y = orientation(angle)
        center = self.x.center_mrad*x + self.y.center_mrad*y
        width = np.hypot(self.x.width_mrad*x, self.y.width_mrad*y)
        return center, width

    def browser(self):
        return {"region":self.roi.as_list(), "x_axis":self.x.browser(), "y_axis":self.y.browser(),
                "model":"Global Gaussian source CDF after dark and empty-cell normalization.",
                "angle_convention":"0° points to larger columns, 90° to larger rows; angles are projection normals.",
                "oblique_rule":"The teaching model combines independent Cartesian source widths in quadrature."}


def _trace_point(radiometry, frame, region):
    ratio, flag = radiometry.normalized(frame)
    selection = region.slices()
    selected = ratio[selection][flag[selection] == 0]
    if len(selected) < REF_MIN_SAMPLES:
        return None
    low, high = np.quantile(selected, [.25,.75])
    median = np.median(selected)
    lo, hi = REF_CENTRAL_ZONE
    return TracePoint(frame.spec.id, frame.spec.known_tilt_mrad,
                      frame.spec.cutoff_mrad,float(median),float(high-low),len(selected),
                      bool(lo <= median <= hi))


def _solve_curve(points):
    scan = [point for point in points if point.used]
    source_tilts = np.asarray([point.effective_tilt for point in scan])
    fractions = np.asarray([point.ideal_fraction for point in scan])
    if len(np.unique(source_tilts)) < FIT_MIN_SELECT or np.ptp(source_tilts) < .12:
        raise InputError("Use at least four independent central-range reference angles spanning 0.12 mrad.")
    if fractions.min() > .42 or fractions.max() < .58:
        raise InputError("The reference exposures do not bracket the source center.")
    probit = ndtri(fractions)
    design = np.column_stack((source_tilts, np.ones_like(source_tilts)))
    weights = np.sqrt(np.array([min(item.pixels,2000) for item in scan],dtype=float))
    slope, intercept = np.linalg.lstsq(design*weights[:,None], probit*weights, rcond=None)[0]
    if not np.isfinite(slope) or slope <= 0:
        raise InputError("Reference brightness must rise along the declared normal.")
    width = 1/slope
    center = -intercept/slope
    if not .035 <= width <= 3 or not -2 <= center <= 2:
        raise InputError("Reference values place the cutoff center or source width outside the teaching model.")
    expected = ndtr((source_tilts-center)/width)
    rms = float(np.sqrt(np.mean(np.square(fractions-expected))))
    if rms > MAX_FIT_RMS:
        raise InputError(f"Reference response differs from the Gaussian model by {rms:.3f} RMS.")
    residuals = [point.ideal_fraction - ndtr((point.effective_tilt-center)/width) for point in points]
    return float(center), float(width), tuple(float(value) for value in residuals)


def fit_axis(radiometry, direction, region, excluded=()):
    eligible = [frame for frame in radiometry.capture.role("reference")
                if same_angle(frame.spec.angle_deg,direction) and frame.spec.id not in excluded]
    records = [(frame,_trace_point(radiometry,frame,region)) for frame in eligible]
    points = sorted([point for _,point in records if point is not None],
                    key=lambda point: (point.effective_tilt, point.frame_id))
    try:
        center, width, residuals = _solve_curve(points)
    except InputError as exc:
        raise InputError(f"{direction}° reference: {exc}") from exc
    return AxisFit(direction, center, width, tuple(points), residuals)


def fit_geometry(radiometry, roi=None):
    region = Box.parse(roi,radiometry.capture.shape)
    if region.pixel_count < REF_MIN_SAMPLES:
        raise InputError("A calibration region needs at least 20 native pixels.")
    return GeometryFit(fit_axis(radiometry,0,region), fit_axis(radiometry,90,region), region)
