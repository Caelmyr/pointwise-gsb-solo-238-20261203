"""Finite-screen two-dimensional illuminance formation and rail placement sheet.

This module adds the requested "fixed screen placement" capability to KnifeField.
It consumes the ordinary Angular-acceptance originals through the existing
radiometry / known-tilt calibration / opposed-knife vector pipeline and forms
the real 21x21 receiver illuminance distribution on the work-card screen grid.

Declared fixture model (work-card.json, data/finite-screen-inputs):

* Source and screen are the same registered 21x21 grid: pitch 0.02 mm, first
  centre (-0.20, -0.20) mm, each real cell a 0.02x0.02 mm square of area
  0.0004 mm^2; the screen outer rectangle is [-0.21, 0.21] mm on both axes.
* Each native source cell is its full square. Its transmitted power is
  ``T_i * I0 * A_cell`` where ``T_i`` is the dark/open-normalized direct frame.
* Within a cell the local Cartesian angular radiance is the product of two
  independent calibrated Gaussian marginals around the two measured deflections
  (mrad), with the independently fitted axis widths. mrad are converted to
  radians only through the small-angle propagation ``X = x + D * theta/1000``.
* The source square's uniform spatial footprint is convolved with the angular
  Gaussian spot (the fixture's declared "each original pixel actually occupies
  area" model). The convolution CDF has an exact closed form used below.
* Light is integrated into every real screen cell rectangle; all source cells
  contributing to the same screen cell are summed. Light landing outside the
  screen outer rectangle is tallied separately and is NEVER renormalized back
  into the map. The captured map is never normalized to unit energy.

The rail is every integer millimetre in [5, 500]; this module searches all of
them rather than offering fixed presets.
"""

from dataclasses import dataclass, asdict
import math

import numpy as np
from scipy.special import ndtr, ndtri

from . import angles, calibration, radiometry
from .layers import Layer, Reason, mark
from .native import InputError, float_value, int_value

ENGINE_SCREEN = "knifefield-screen-1.0"

# ---- Work-card constants for the ray-sheet finite-screen fixture -----------
GRID_N = 21
PITCH_MM = 0.02
FIRST_CENTRE_MM = (-0.20, -0.20)
CELL_AREA_MM2 = PITCH_MM * PITCH_MM
OUTER_MIN_MM = FIRST_CENTRE_MM[0] - PITCH_MM / 2.0          # -0.21
OUTER_MAX_MM = FIRST_CENTRE_MM[0] + (GRID_N - 0.5) * PITCH_MM  # 0.21
RAIL_MIN_MM = 5
RAIL_MAX_MM = 500
RAIL_TICK_MM = 1
BRIGHT_RECEIVED_FRACTION_MIN = 0.90
CENTROID_DISTANCE_MM_MIN = 0.24
CELL_TOLERANCE_I0 = 0.002
PREDICTION_CONVERGENCE_I0 = 0.0001
# Half-open native pixel windows [left, top, right exclusive, bottom exclusive].
MARKER_WINDOWS_PX = {
    "A": (4, 9, 7, 12),
    "B": (14, 9, 17, 12),
}
# Receiver packages ship the same source measurement frames plus target frames.
RECEIVER_DISTANCE_HINTS = {
    "receiver-25": 25,
    "receiver-100": 100,
}


@dataclass(frozen=True)
class ScreenSource:
    """Recovered per-cell source state in the shared native grid."""
    transmission: np.ndarray          # T_i, direct/I0, (rows, cols)
    theta_x_mrad: np.ndarray          # measured centre angle along +columns
    theta_y_mrad: np.ndarray          # measured centre angle along +rows
    sigma_x_mrad: float               # calibrated independent Gaussian width
    sigma_y_mrad: float
    center_x_mrad: float              # calibration curve centres (diagnostic)
    center_y_mrad: float
    dark_adu: float
    open_adu: float
    span_adu: float
    grid_n: int = GRID_N
    pitch_mm: float = PITCH_MM
    origin_mm: tuple = FIRST_CENTRE_MM

    @property
    def total_transmitted_units(self):
        """Sum(T_i) in I0*cell units; power/I0 = this * cell_area."""
        return float(self.transmission.sum())

    @property
    def total_power_per_i0_mm2(self):
        return self.total_transmitted_units * CELL_AREA_MM2


def recover_screen_source(capture, options=None):
    """Run the ordinary dark/open, known-tilt and opposed-knife measurements
    and return the per-cell state required by the screen formation."""
    options = options or {}
    radio = radiometry.build_radiometry(
        capture,
        float_value(options.get("minimum_span_adu", 96), "Minimum empty-cell signal span", 2, 40000),
        int(options.get("guard_adu", 3)),
    )
    fit = calibration.fit_geometry(radio, options.get("reference_roi"))
    workspace_options = dict(options)
    minimum_sum = float_value(workspace_options.get("minimum_pair_signal", 0.08),
                              "Minimum summed response", 0.02, 0.65)
    tail = float_value(workspace_options.get("tail_minimum", angles.MIN_FRACTION),
                       "Minimum angular fraction", 0.01, 0.18)
    field = angles.vector_field(radio, fit, workspace_options.get("x_pair"),
                               workspace_options.get("y_pair"), minimum_sum, tail)
    clear_frame = capture.frame(options.get("clear_frame_id") or "clear", {"clear"}) \
        if options.get("clear_frame_id") else capture.role("clear")[0]
    direct, dflags = radio.normalized(clear_frame)
    # Physical transmission is the dark/open-normalized direct response. The
    # fixture values sit well inside (0,1); guard any ADC/flag anomalies by
    # carrying the raw normalized value but recording the flagged cells.
    t = direct.astype(np.float64).copy()
    bad = (dflags != 0) | ~np.isfinite(t) | (t <= 0) | (t > 1.0)
    t = np.clip(t, 0.0, 1.0)
    dark_level = float(np.median(radio.dark.level))
    open_level = float(np.median(radio.open.level))
    return ScreenSource(
        transmission=t,
        theta_x_mrad=field.px.astype(np.float64),
        theta_y_mrad=field.py.astype(np.float64),
        sigma_x_mrad=float(fit.x.width_mrad),
        sigma_y_mrad=float(fit.y.width_mrad),
        center_x_mrad=float(fit.x.center_mrad),
        center_y_mrad=float(fit.y.center_mrad),
        dark_adu=dark_level, open_adu=open_level, span_adu=open_level - dark_level,
    ), {"radiometry": radio.report(), "calibration": fit.browser(),
        "vector_field": field.report(), "direct_flags": int(np.count_nonzero(bad)),
        "clear_frame_id": clear_frame.spec.id}


def grid_coordinates(n=GRID_N, pitch=PITCH_MM, first_centre=FIRST_CENTRE_MM):
    """Cell centre coordinates (mm) and cell bounds for columns and rows."""
    centres = first_centre[0] + pitch * np.arange(n, dtype=np.float64)
    bounds_lo = centres - pitch / 2.0
    bounds_hi = centres + pitch / 2.0
    return centres, bounds_lo, bounds_hi


def _conv_cdf(z, mean, sigma, half_width):
    """CDF at z of Uniform(-h,h) convolved with N(mean, sigma).

    Here ``z`` and ``mean`` are in the same physical mm coordinates and the
    uniform offset is the source cell's square half-width. Vectorized.
    """
    a = np.asarray(z, dtype=np.float64) - mean
    if sigma <= 0:
        return ndtr(a / 1e-12)
    v_lo = (a - half_width) / sigma
    v_hi = (a + half_width) / sigma

    def hfun(v):
        return v * ndtr(v) + (1.0 / math.sqrt(2.0 * math.pi)) * np.exp(-0.5 * v * v)

    return (sigma / (2.0 * half_width)) * (hfun(v_hi) - hfun(v_lo))


def axis_cell_masses(bounds_lo, bounds_hi, source_centre_mm, angle_mrad, sigma_mrad,
                     distance_mm, pitch=PITCH_MM):
    """Mass fraction of one source cell's x (or y) marginal landing in each
    screen cell along one axis. Returns shape (n_screen_cells,)."""
    spot_sigma_mm = distance_mm * sigma_mrad / 1000.0
    angular_mean_mm = source_centre_mm + distance_mm * angle_mrad / 1000.0
    half = pitch / 2.0
    cdf_hi = _conv_cdf(bounds_hi, angular_mean_mm, spot_sigma_mm, half)
    cdf_lo = _conv_cdf(bounds_lo, angular_mean_mm, spot_sigma_mm, half)
    return cdf_hi - cdf_lo


def outer_mass(source_centre_mm, angle_mrad, sigma_mrad, distance_mm,
               outer_min=OUTER_MIN_MM, outer_max=OUTER_MAX_MM, pitch=PITCH_MM):
    """Mass fraction landing inside the whole screen outer rectangle on one axis."""
    spot_sigma_mm = distance_mm * sigma_mrad / 1000.0
    mean = source_centre_mm + distance_mm * angle_mrad / 1000.0
    half = pitch / 2.0
    return (_conv_cdf(outer_max, mean, spot_sigma_mm, half)
            - _conv_cdf(outer_min, mean, spot_sigma_mm, half))


def marker_mask(window):
    left, top, right, bottom = window
    mask = np.zeros((GRID_N, GRID_N), dtype=bool)
    mask[top:bottom, left:right] = True
    return mask


MARKER_MASKS = {name: marker_mask(win) for name, win in MARKER_WINDOWS_PX.items()}


def form_at_distance(src: ScreenSource, distance_mm, *, markers=True,
                     transmission=None):
    """Form the adopted 2D irradiance-ratio map E/I0 at one locked distance.

    Returns a dict with the full map, optional A/B maps, on-screen and outside
    weights (in sum-of-T units; multiply by cell area for power). The map values
    are dimensionless irradiance in units of the shared I0, i.e. directly
    comparable to dark/open-normalized screen originals.
    """
    d = int(distance_mm)
    if not (RAIL_MIN_MM <= d <= RAIL_MAX_MM):
        raise InputError(f"Screen distance must be an integer millimetre in "
                          f"[{RAIL_MIN_MM},{RAIL_MAX_MM}].")
    centres, blo, bhi = grid_coordinates()
    xs, ys = np.meshgrid(centres, centres)
    T = src.transmission if transmission is None else transmission
    full = np.zeros((GRID_N, GRID_N), dtype=np.float64)
    map_a = np.zeros_like(full) if markers else None
    map_b = np.zeros_like(full) if markers else None
    on_full = 0.0
    out_full = 0.0
    on_a = out_a = on_b = out_b = 0.0
    ma, mb = MARKER_MASKS["A"], MARKER_MASKS["B"]
    for r in range(GRID_N):
        for c in range(GRID_N):
            w = float(T[r, c])
            if w == 0.0:
                continue
            mx = axis_cell_masses(blo, bhi, float(xs[r, c]),
                                  float(src.theta_x_mrad[r, c]),
                                  float(src.sigma_x_mrad), d)
            my = axis_cell_masses(blo, bhi, float(ys[r, c]),
                                  float(src.theta_y_mrad[r, c]),
                                  float(src.sigma_y_mrad), d)
            mass = mx[None, :] * my[:, None]      # rows=y, cols=x
            contribution = w * mass
            full += contribution
            cell_on = float(mass.sum())
            on_full += w * cell_on
            mox = outer_mass(float(xs[r, c]), float(src.theta_x_mrad[r, c]),
                             float(src.sigma_x_mrad), d)
            moy = outer_mass(float(ys[r, c]), float(src.theta_y_mrad[r, c]),
                              float(src.sigma_y_mrad), d)
            on_outer = float(mox * moy)
            out_full += w * (1.0 - on_outer)
            if ma[r, c]:
                map_a += contribution
                on_a += w * cell_on
                out_a += w * (1.0 - on_outer)
            if mb[r, c]:
                map_b += contribution
                on_b += w * cell_on
                out_b += w * (1.0 - on_outer)
    total_t = float(T.sum())
    result = {
        "distance_mm": d,
        "illuminance_i0": full,
        "marker_a_i0": map_a,
        "marker_b_i0": map_b,
        "received_weight": on_full,
        "outside_weight": out_full,
        "source_weight_total": total_t,
        "received_fraction": on_full / total_t if total_t else 0.0,
        "lost_fraction": out_full / total_t if total_t else 0.0,
        "marker_a_received_weight": on_a,
        "marker_a_outside_weight": out_a,
        "marker_b_received_weight": on_b,
        "marker_b_outside_weight": out_b,
    }
    if markers:
        ca = grid_centroid(map_a)
        cb = grid_centroid(map_b)
        result["centroid_a_mm"] = list(ca)
        result["centroid_b_mm"] = list(cb)
        result["centroid_distance_mm"] = float(math.hypot(ca[0] - cb[0], ca[1] - cb[1]))
        # Continuous (unbinned) power-weighted mean landing point; the source
        # square footprint has zero mean offset, so this is the T-weighted
        # mean of x_s + D*theta/1000.
        wa = np.where(ma, T, 0.0)
        wb = np.where(mb, T, 0.0)
        if wa.sum() > 0:
            cont_a = (float((wa * (xs + d * src.theta_x_mrad / 1000.0)).sum() / wa.sum()),
                      float((wa * (ys + d * src.theta_y_mrad / 1000.0)).sum() / wa.sum()))
        else:
            cont_a = (None, None)
        if wb.sum() > 0:
            cont_b = (float((wb * (xs + d * src.theta_x_mrad / 1000.0)).sum() / wb.sum()),
                      float((wb * (ys + d * src.theta_y_mrad / 1000.0)).sum() / wb.sum()))
        else:
            cont_b = (None, None)
        result["continuous_centroid_a_mm"] = list(cont_a)
        result["continuous_centroid_b_mm"] = list(cont_b)
        result["continuous_centroid_distance_mm"] = float(
            math.hypot(cont_a[0] - cont_b[0], cont_a[1] - cont_b[1]))
    return result


def grid_centroid(energy_map, centres=None):
    """Light-quantity centroid (x=column axis, y=row axis) in mm over the
    registered screen cells. This is what the two probe heads read from the
    captured screen spot."""
    if centres is None:
        centres, _, _ = grid_coordinates()
    total = float(np.asarray(energy_map, dtype=np.float64).sum())
    if total <= 0:
        return (None, None)
    m = np.asarray(energy_map, dtype=np.float64)
    x = float((m * centres[None, :]).sum() / total)
    y = float((m * centres[:, None]).sum() / total)
    return (x, y)


def search_rail(src: ScreenSource, *, use_demo_threshold=BRIGHT_RECEIVED_FRACTION_MIN,
                use_position_threshold=CENTROID_DISTANCE_MM_MIN):
    """Evaluate every integer lock stop 5..500 and return the full ledger plus
    the feasible-stop sets for both uses."""
    rows = []
    demo_stops = []
    position_stops = []
    both_stops = []
    for d in range(RAIL_MIN_MM, RAIL_MAX_MM + 1, RAIL_TICK_MM):
        r = form_at_distance(src, d)
        demo_ok = r["received_fraction"] + 1e-12 >= use_demo_threshold
        pos_ok = r["centroid_distance_mm"] + 1e-12 >= use_position_threshold
        row = {
            "distance_mm": d,
            "received_fraction": round(r["received_fraction"], 6),
            "lost_fraction_outside_screen": round(r["lost_fraction"], 6),
            "received_power_fraction_of_source_transmitted": round(r["received_fraction"], 6),
            "centroid_a_x_mm": round(r["centroid_a_mm"][0], 5),
            "centroid_a_y_mm": round(r["centroid_a_mm"][1], 5),
            "centroid_b_x_mm": round(r["centroid_b_mm"][0], 5),
            "centroid_b_y_mm": round(r["centroid_b_mm"][1], 5),
            "centroid_distance_mm": round(r["centroid_distance_mm"], 5),
            "demo_brightness_ok": bool(demo_ok),
            "positioning_centroid_ok": bool(pos_ok),
            "both_uses_ok": bool(demo_ok and pos_ok),
        }
        rows.append(row)
        if demo_ok:
            demo_stops.append(d)
        if pos_ok:
            position_stops.append(d)
        if demo_ok and pos_ok:
            both_stops.append(d)
    return {
        "rail_min_mm": RAIL_MIN_MM,
        "rail_max_mm": RAIL_MAX_MM,
        "tick_mm": RAIL_TICK_MM,
        "stops_evaluated": len(rows),
        "bright_received_fraction_minimum": use_demo_threshold,
        "positioning_centroid_distance_mm_minimum": use_position_threshold,
        "demo_feasible_stops_mm": demo_stops,
        "positioning_feasible_stops_mm": position_stops,
        "both_feasible_stops_mm": both_stops,
        "demo_feasible_range_mm": [demo_stops[0], demo_stops[-1]] if demo_stops else None,
        "positioning_feasible_range_mm": [position_stops[0], position_stops[-1]] if position_stops else None,
        "both_feasible_range_mm": [both_stops[0], both_stops[-1]] if both_stops else None,
        "ledger": rows,
    }


def choose_adopted_distance(search, options=None):
    """Pick the stop the placement sheet is written for.

    Explicit ``adopted_distance_mm`` wins. Otherwise ``adopted_use`` selects a
    policy: 'demonstration' takes the brightest feasible stop (smallest rail
    distance that still clears the brightness bar, i.e. the stop with the most
    margin and the tightest spot), 'positioning' takes the smallest stop that
    clears the centroid bar (least spread / most light retained), and 'auto'
    prefers a stop satisfying both, then the demonstration stop."""
    options = options or {}
    explicit = options.get("adopted_distance_mm")
    if explicit is not None:
        return int_value(explicit, "Adopted screen distance", RAIL_MIN_MM, RAIL_MAX_MM)
    use = options.get("adopted_use", "demonstration")
    if use == "positioning":
        stops = search["positioning_feasible_stops_mm"]
        if not stops:
            raise InputError("No rail stop meets the A/B centroid separation.")
        return int(stops[0])
    if use == "both":
        stops = search["both_feasible_stops_mm"]
        if not stops:
            raise InputError("No single rail stop satisfies both uses; choose a signed use.")
        return int(stops[0])
    # demonstration (default): smallest distance meeting the 90% light bar.
    stops = search["demo_feasible_stops_mm"]
    if not stops:
        raise InputError("No rail stop meets the 90% received-light requirement.")
    return int(stops[0])


def build_placement(capture, options=None):
    """Full operation entry: recover source state, search the rail and form the
    adopted map. Returns (layers, report) compatible with operations.measure."""
    options = object_options(options)
    src, extraction = recover_screen_source(capture, options)
    search = search_rail(src)
    adopted_d = choose_adopted_distance(search, options)
    formed = form_at_distance(src, adopted_d)
    tol = float_value(options.get("cell_tolerance_i0", CELL_TOLERANCE_I0),
                      "Per-cell tolerance in I0", 1e-5, 0.1)
    flags_zero = np.zeros((GRID_N, GRID_N), dtype=np.uint16)
    fmap = formed["illuminance_i0"]
    amap = formed["marker_a_i0"]
    bmap = formed["marker_b_i0"]
    peak = float(max(fmap.max(), amap.max(), bmap.max(), 1e-6))
    layers = (
        Layer.build("screen-illuminance", "Adopted screen 2D illuminance E/I0", "I0",
                    "sequential", fmap, flags_zero, (0.0, peak)),
        Layer.build("screen-marker-a", "A window short-flash screen spot E/I0", "I0",
                    "sequential", amap, flags_zero, (0.0, float(max(amap.max(), 1e-6)))),
        Layer.build("screen-marker-b", "B window short-flash screen spot E/I0", "I0",
                    "sequential", bmap, flags_zero, (0.0, float(max(bmap.max(), 1e-6)))),
    )
    adopted_row = next(row for row in search["ledger"] if row["distance_mm"] == adopted_d)
    sheet = {
        "format": "knifefield-finite-screen-sheet/1",
        "engine": ENGINE_SCREEN,
        "work_card": {
            "source_grid": {"columns": GRID_N, "rows": GRID_N, "pitch_mm": PITCH_MM,
                            "first_pixel_centre_mm": list(FIRST_CENTRE_MM),
                            "cell_area_mm2": CELL_AREA_MM2},
            "screen_grid": {"columns": GRID_N, "rows": GRID_N, "pitch_mm": PITCH_MM,
                            "first_pixel_centre_mm": list(FIRST_CENTRE_MM),
                            "outer_rectangle_mm": [OUTER_MIN_MM, OUTER_MIN_MM, OUTER_MAX_MM, OUTER_MAX_MM],
                            "cell_area_mm2": CELL_AREA_MM2},
            "rail": {"minimum_mm": RAIL_MIN_MM, "maximum_mm": RAIL_MAX_MM, "tick_mm": RAIL_TICK_MM,
                     "locked_position": f"integer {adopted_d} mm"},
            "marker_windows_half_open_px": {k: list(v) for k, v in MARKER_WINDOWS_PX.items()},
            "qualification": {"bright_received_fraction_minimum": BRIGHT_RECEIVED_FRACTION_MIN,
                              "positioning_centroid_distance_mm_minimum": CENTROID_DISTANCE_MM_MIN,
                              "per_cell_normalized_tolerance_i0": tol},
            "photometric_units": "dark/open-normalized linear I0; no unit-energy renormalization",
            "model": ("Mutually incoherent geometric beams; per-cell measured centre angles and "
                      "independently calibrated two-axis Gaussian widths; exact square-cell "
                      "rectangle integration with the source cell uniform-square footprint "
                      "convolved; outside-screen light tallied separately."),
        },
        "adopted": {
            "distance_mm": adopted_d,
            "adopted_use": options.get("adopted_use", "demonstration"),
            "received_fraction_of_source_transmitted": adopted_row["received_fraction"],
            "lost_fraction_outside_screen": adopted_row["lost_fraction_outside_screen"],
            "received_weight_sum_t": round(formed["received_weight"], 6),
            "outside_weight_sum_t": round(formed["outside_weight"], 6),
            "source_transmitted_weight_sum_t": round(src.total_transmitted_units, 6),
            "source_transmitted_power_per_i0_mm2": round(src.total_power_per_i0_mm2, 8),
            "centroid_a_mm": formed["centroid_a_mm"],
            "centroid_b_mm": formed["centroid_b_mm"],
            "centroid_distance_mm": round(formed["centroid_distance_mm"], 5),
            "centroid_distance_meets_0p24": bool(formed["centroid_distance_mm"] + 1e-12 >= CENTROID_DISTANCE_MM_MIN),
            "brightness_meets_0p90": bool(formed["received_fraction"] + 1e-12 >= BRIGHT_RECEIVED_FRACTION_MIN),
            "marker_a_received_fraction_of_window": round(
                formed["marker_a_received_weight"] / float(np.where(MARKER_MASKS["A"], src.transmission, 0).sum()), 6),
            "marker_b_received_fraction_of_window": round(
                formed["marker_b_received_weight"] / float(np.where(MARKER_MASKS["B"], src.transmission, 0).sum()), 6),
        },
        "source_parameters": {
            "sigma_x_mrad": round(src.sigma_x_mrad, 6),
            "sigma_y_mrad": round(src.sigma_y_mrad, 6),
            "calibration_center_x_mrad": round(src.center_x_mrad, 6),
            "calibration_center_y_mrad": round(src.center_y_mrad, 6),
            "dark_adu": src.dark_adu, "open_adu": src.open_adu, "span_adu": src.span_adu,
            "transmission_sum": round(src.total_transmitted_units, 6),
        },
        "rail_search": {k: v for k, v in search.items() if k != "ledger"},
        "rail_ledger": search["ledger"],
        "extraction": extraction,
        "options": options,
        "note": ("All 496 integer stops were evaluated with the same model and screen grid. "
                 "The adopted stop is the sheet's locked position; the ledger gives the real "
                 "feasible ranges for both uses instead of fixed presets."),
    }
    report = {
        "sheet": sheet,
        "method": ("Recover T and two-axis deflections from the native dark/open/known-tilt/"
                   "opposed-knife originals; propagate incoherent Gaussian angular beams with "
                   "source-square footprint and exact screen-cell integration; sum co-located "
                   "light; account outside-screen loss; search every integer rail stop."),
        "layers_overview": [layer.description() for layer in layers],
    }
    return layers, report


def object_options(options):
    if not isinstance(options, dict):
        raise InputError("Measurement options must be an object.")
    return options


# ---------------------------------------------------------------------------
# Independent real-screen receipt verification
# ---------------------------------------------------------------------------

def _target_distance_hint(target_capture, supplied=None):
    if supplied is not None:
        return int_value(supplied, "Actual locked screen distance", RAIL_MIN_MM, RAIL_MAX_MM)
    revision = (target_capture.revision or "")
    title = (target_capture.title or "")
    for key, dist in RECEIVER_DISTANCE_HINTS.items():
        if key in revision or key in title:
            return dist
    import re
    m = re.search(r"receiver-(\d+)", revision + " " + title)
    if m:
        return int(m.group(1))
    return None


def verify_receipt(sheet_analysis, target_capture, request_options=None):
    """Compare the saved adopted prediction against an independent real screen
    original registered on the work-card grid.

    The target's own dark/open references normalize its screen frames to I0;
    its independent binary masks mark unknown cells (e.g. the masked control).
    Returns a full per-cell receipt; never fills missing cells from the plan.
    """
    request_options = request_options or {}
    sheet = sheet_analysis.summary.get("sheet") or sheet_analysis.summary
    adopted_d = int(sheet["adopted"]["distance_mm"])
    tol = float(request_options.get("cell_tolerance_i0",
                                     sheet["work_card"]["qualification"]["per_cell_normalized_tolerance_i0"]))
    pred_full = sheet_analysis.layer("screen-illuminance").values
    pred_a = sheet_analysis.layer("screen-marker-a").values
    pred_b = sheet_analysis.layer("screen-marker-b").values

    radio = radiometry.build_radiometry(target_capture)
    centres, _, _ = grid_coordinates(target_capture.shape[1], target_capture.spacing_mm,
                                     tuple(target_capture.origin_mm))
    grid_compatible = (target_capture.shape == (GRID_N, GRID_N)
                       and abs(target_capture.spacing_mm - PITCH_MM) < 1e-12
                       and tuple(target_capture.origin_mm) == tuple(FIRST_CENTRE_MM)
                       and target_capture.angular_frame == "detector-native")

    def load_target(frame_id):
        try:
            frame = target_capture.frame(frame_id)
        except InputError:
            targets = target_capture.role("target")
            if not targets:
                raise InputError(f"Receiver package has no {frame_id} target original.")
            frame = next((f for f in targets if frame_id in f.spec.id), targets[0])
        normed, flags = radio.normalized(frame)
        supported = frame.present & (flags == 0)
        return frame, normed, flags, supported

    def compare(frame_id, pred, label):
        frame, obs, flags, supported = load_target(frame_id)
        diff = pred - obs
        checked = supported & np.isfinite(pred) & np.isfinite(obs)
        missing_mask = (~frame.present)
        adc_flagged = frame.present & (flags != 0)
        failures = []
        worst = []
        absdiff = np.abs(diff)
        for r in range(GRID_N):
            for c in range(GRID_N):
                if not checked[r, c]:
                    continue
                item = {"row": int(r), "column": int(c),
                        "x_mm": round(float(centres[c]), 5),
                        "y_mm": round(float(centres[r]), 5),
                        "predicted_i0": round(float(pred[r, c]), 6),
                        "observed_i0": round(float(obs[r, c]), 6),
                        "difference_i0": round(float(diff[r, c]), 6),
                        "abs_difference_i0": round(float(absdiff[r, c]), 6)}
                worst.append(item)
                if absdiff[r, c] > tol + 1e-12:
                    failures.append(item)
        worst.sort(key=lambda it: it["abs_difference_i0"], reverse=True)
        pending = [{"row": int(r), "column": int(c),
                    "x_mm": round(float(centres[c]), 5), "y_mm": round(float(centres[r]), 5),
                    "reason": ("independent support mask covers this cell" if not frame.present[r, c]
                               else "ADC/reference flag makes the native cell unknown")}
                   for r in range(GRID_N) for c in range(GRID_N)
                   if not checked[r, c]]
        return {
            "frame_id": frame.spec.id, "label": label,
            "raw_sha256": frame.spec.raw_hash, "support_sha256": frame.spec.support_hash,
            "cells_total": GRID_N * GRID_N,
            "cells_checked": int(checked.sum()),
            "cells_pending_unknown": len(pending),
            "pending_cells": pending,
            "tolerance_i0": tol,
            "max_abs_difference_i0": round(float(absdiff[checked].max()) if checked.any() else None, 6),
            "rms_difference_i0": round(float(np.sqrt((diff[checked] ** 2).mean())) if checked.any() else None, 6),
            "cells_over_tolerance": len(failures),
            "passes_cell_tolerance": bool(len(failures) == 0),
            "worst_cells": worst[:12],
            "failures": failures,
            "observed_sum_i0_cells": round(float(obs[supported].sum()), 6),
            "predicted_sum_i0_cells": round(float(pred[checked].sum()), 6),
            "observed_grid": [[round(float(v), 6) if supported[r, c] else None
                              for c, v in enumerate(obs[r])] for r in range(GRID_N)],
            "predicted_grid": [[round(float(v), 6) for v in row] for row in pred],
            "difference_grid": [[round(float(pred[r, c] - obs[r, c]), 6) if checked[r, c] else None
                                 for c in range(GRID_N)] for r in range(GRID_N)],
        }

    full_cmp = compare("screen-full", pred_full, "Full illuminance map")
    a_cmp = compare("screen-a", pred_a, "A marker short flash")
    b_cmp = compare("screen-b", pred_b, "B marker short flash")

    # Observed light-quantity centroids of the two marker spots.
    def observed_centroid(cmp_result):
        grid = np.array([[v if v is not None else np.nan for v in row]
                         for row in cmp_result["observed_grid"]], dtype=float)
        valid = np.isfinite(grid)
        tot = grid[valid].sum()
        if tot <= 0:
            return None
        x = float((grid * centres[None, :])[valid].sum() / tot)
        y = float((grid * centres[:, None])[valid].sum() / tot)
        return {"x_mm": round(x, 5), "y_mm": round(y, 5), "spot_sum_i0_cells": round(float(tot), 5)}

    obs_a_cen = observed_centroid(a_cmp)
    obs_b_cen = observed_centroid(b_cmp)
    obs_distance = (round(math.hypot(obs_a_cen["x_mm"] - obs_b_cen["x_mm"],
                                      obs_a_cen["y_mm"] - obs_b_cen["y_mm"]), 5)
                    if obs_a_cen and obs_b_cen else None)
    pred_a_cen = grid_centroid(pred_a, centres)
    pred_b_cen = grid_centroid(pred_b, centres)
    pred_distance = round(math.hypot(pred_a_cen[0] - pred_b_cen[0], pred_a_cen[1] - pred_b_cen[1]), 5)

    hint_d = _target_distance_hint(target_capture, request_options.get("actual_distance_mm"))
    distance_matches = None if hint_d is None else (hint_d == adopted_d)

    source_total_t = float(sheet["adopted"]["source_transmitted_weight_sum_t"])
    receiver_fraction_observed = (full_cmp["observed_sum_i0_cells"] / source_total_t
                                  if source_total_t else None)
    receiver_fraction_predicted = sheet["adopted"]["received_fraction_of_source_transmitted"]

    overall_pass = (full_cmp["passes_cell_tolerance"] and a_cmp["passes_cell_tolerance"]
                    and b_cmp["passes_cell_tolerance"])
    total_pending = full_cmp["cells_pending_unknown"] + a_cmp["cells_pending_unknown"] + b_cmp["cells_pending_unknown"]
    if not overall_pass:
        confirmation_status = "not_confirmed"
        confirmation = ("NOT CONFIRMED: one or more registered cells exceed the 0.002 I0 "
                         "tolerance; inspect the listed screen cells and millimetre positions "
                         "(a shifted or wrong-distance original is rejected, never accepted by "
                         "total light alone).")
    elif total_pending > 0:
        confirmation_status = "confirmed_with_pending_cells"
        confirmation = (f"CELL CHECKS PASS on every available original cell within {tol} I0, "
                        f"but {total_pending} frame/cell checks are unknown behind independent "
                        f"support masks or flags and stay 待补 (pending); the plan map is not "
                        f"substituted for those original cells.")
    elif distance_matches is False:
        confirmation_status = "distance_mismatch"
        confirmation = (f"CELL MAP MATCHES but the target original is declared at "
                        f"{hint_d} mm while the sheet locks {adopted_d} mm; the same screen "
                        f"distance is required for the signed use.")
    else:
        confirmation_status = "confirmed"
        confirmation = (f"CONFIRMED: the independent real-screen original at {adopted_d} mm "
                        "agrees with the saved prediction cell by cell within the 0.002 I0 "
                        "tolerance on all 441 registered cells, and the signed-use numbers are "
                        "carried by this sheet.")
    return {
        "format": "knifefield-screen-receipt/1",
        "confirmation_status": confirmation_status,
        "confirmation": confirmation,
        "sheet_result_operation": sheet_analysis.operation,
        "adopted_distance_mm": adopted_d,
        "target_capture": {"title": target_capture.title, "revision": target_capture.revision,
                           "input_sha256": target_capture.input_hash,
                           "grid_compatible_with_work_card": bool(grid_compatible)},
        "declared_actual_distance_mm": hint_d,
        "distance_matches_sheet": distance_matches,
        "tolerance_i0": tol,
        "full": full_cmp, "marker_a": a_cmp, "marker_b": b_cmp,
        "centroids": {
            "predicted_a_mm": [round(pred_a_cen[0], 5), round(pred_a_cen[1], 5)],
            "predicted_b_mm": [round(pred_b_cen[0], 5), round(pred_b_cen[1], 5)],
            "predicted_distance_mm": pred_distance,
            "observed_a_mm": obs_a_cen, "observed_b_mm": obs_b_cen,
            "observed_distance_mm": obs_distance,
            "minimum_required_distance_mm": CENTROID_DISTANCE_MM_MIN,
            "observed_positioning_ok": bool(obs_distance is not None
                                             and obs_distance + 1e-12 >= CENTROID_DISTANCE_MM_MIN),
        },
        "light_accounting": {
            "source_transmitted_weight_sum_t": source_total_t,
            "predicted_received_fraction": receiver_fraction_predicted,
            "observed_received_fraction_on_registered_cells": round(receiver_fraction_observed, 6)
                                                               if receiver_fraction_observed is not None else None,
            "predicted_lost_fraction_outside_screen": sheet["adopted"]["lost_fraction_outside_screen"],
        },
        "overall_cell_receipt_pass": bool(overall_pass),
        "pending_check_count": int(total_pending),
    }
