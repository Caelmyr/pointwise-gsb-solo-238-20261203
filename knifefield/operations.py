"""Dispatch ordinary workbench measurements from immutable native captures."""

from dataclasses import dataclass
from types import MappingProxyType

from . import acceptance, angles, calibration, calibration_review, instrument, observations, profiles, radiometry, repeat, screen_placement
from . import source_checks, stations, verification
from .geometry import Box
from .layers import Analysis
from .native import InputError, float_value, object_value

ENGINE = "knifefield-1.0"

OPERATIONS = MappingProxyType({
    "raw-review": {"title":"Original & mask", "group":"Input","requirement":"one"},
    "coverage": {"title":"Joint native coverage", "group":"Input","requirement":"one"},
    "source-check": {"title":"Reference image diagnostics", "group":"Input","requirement":"one"},
    "radiometry": {"title":"Dark / empty-cell correction", "group":"Measure","requirement":"one"},
    "radiometry-coverage": {"title":"Reference coverage", "group":"Measure","requirement":"one"},
    "reference-stability": {"title":"Reference exposure stability","group":"Measure","requirement":"one"},
    "reference-witness": {"title":"Known-tilt witness","group":"Verify","requirement":"one"},
    "stations": {"title":"Native station ledger","group":"Measure","requirement":"one"},
    "axis-calibration": {"title":"Known-tilt calibration", "group":"Measure","requirement":"one"},
    "single-axis": {"title":"One-axis deflection", "group":"Map","requirement":"one"},
    "transmission": {"title":"Direct transmission", "group":"Map","requirement":"one"},
    "vector-field": {"title":"Two-axis deflection", "group":"Map","requirement":"one"},
    "profile": {"title":"Native cross-section", "group":"Measure","requirement":"one"},
    "verification": {"title":"Independent cutoff check", "group":"Verify","requirement":"one"},
    "acceptance": {"title":"Angular acceptance", "group":"Verify","requirement":"one"},
    "screen-placement": {"title":"Finite-screen placement sheet & 2D illuminance", "group":"Map","requirement":"one"},
    "repeat": {"title":"Compare a repeat scan", "group":"Verify","requirement":"two"},
})


def _choose(capture, identity, role):
    if identity is not None:
        return capture.frame(identity,{role})
    preferred = capture.role(role)
    if not preferred:
        raise InputError(f"Choose an original {role} frame for this measurement.")
    return preferred[0]


@dataclass
class Workspace:
    capture: object
    options: dict

    def radiometric(self):
        return radiometry.build_radiometry(self.capture, self.options.get("minimum_span_adu",96),
                                           self.options.get("guard_adu",3))

    def calibration(self, radio):
        return calibration.fit_geometry(radio,self.options.get("reference_roi"))

    def clear(self):
        return _choose(self.capture,self.options.get("clear_frame_id"),"clear")

    def limits(self):
        minimum_sum = float_value(self.options.get("minimum_pair_signal",.08),"Minimum summed response",.02,.65)
        tail = float_value(self.options.get("tail_minimum",angles.MIN_FRACTION),"Minimum angular fraction",.01,.18)
        return minimum_sum,tail

    def make_field(self, radio, fit):
        minimum_sum,tail = self.limits()
        return angles.vector_field(radio,fit,self.options.get("x_pair"),self.options.get("y_pair"),minimum_sum,tail)


def _raw(context):
    default = context.capture.role("cutoff") or tuple(context.capture.exposures.values())
    frame = context.capture.frame(context.options.get("frame_id",default[0].spec.id))
    return observations.read_original(context.capture,frame,context.options)


def _coverage(context):
    default = [frame.spec.id for frame in context.capture.role("cutoff")[:4]]
    chosen = context.options.get("frame_ids",default)
    return observations.capture_intersection(context.capture,chosen,context.options)


def _source_check(context):
    return source_checks.inspect_source(context.capture,context.options)


def _radio(context):
    instrument = context.radiometric()
    default = context.capture.role("cutoff") or context.capture.role("open")
    measured = context.capture.frame(context.options.get("frame_id",default[0].spec.id))
    return radiometry.layers(instrument,measured),instrument.report() | {"frame_id":measured.spec.id}


def _ref_coverage(context):
    instrument = context.radiometric()
    return observations.reference_matrix(context.capture,instrument,context.options)


def _angular_cal(context):
    instrument = context.radiometric()
    fitted = context.calibration(instrument)
    return (),fitted.browser() | {"radiometry":instrument.report()}


def _stability(context):
    return instrument.detector_stability(context.capture,context.options)


def _calibration_check(context):
    return calibration_review.check_known_tilt(context.radiometric(),context.options)


def _stations(context):
    radio = context.radiometric()
    fit = context.calibration(radio)
    return stations.station_book(context.capture,radio,context.make_field(radio,fit),context.clear(),context.options)


def _one_pair(context):
    instrument = context.radiometric()
    fitted = context.calibration(instrument)
    minimum,tail = context.limits()
    direction = context.options.get("direction_deg")
    if direction is not None:
        direction = float_value(direction,"Default cutoff normal",0,359.999)
    observed = angles.build_opposed(instrument,direction,context.options.get("pair"),minimum)
    return angles.pair_maps(observed,fitted,tail),angles.branch_report(observed,fitted,tail)


def _neutral(context):
    instrument = context.radiometric()
    frame = context.clear()
    measured = radiometry.transmission_layer(instrument,frame)
    reference = angles.build_opposed(instrument,0,context.options.get("x_pair"),context.limits()[0])
    closure = radiometry.closure_layer(instrument,frame,reference.primary,reference.secondary)
    return (measured,closure),{"direct_original_id":frame.spec.id,"comparison_pair_ids":reference.source_ids(),
                              "method":"Independent no-cutoff transmission; opposed sum shown as a separate closure check.",
                              "radiometry":instrument.report()}


def _vector(context):
    instrument = context.radiometric()
    fit = context.calibration(instrument)
    field = context.make_field(instrument,fit)
    return field.array_maps(),field.report() | {"calibration":fit.browser()}


def _profile(context):
    instrument = context.radiometric()
    fitted = context.calibration(instrument)
    field = context.make_field(instrument,fitted)
    clear = radiometry.transmission_layer(instrument,context.clear())
    options = context.options
    result,readout = profiles.profile(context.capture,field,clear,options.get("start"),options.get("end"),
                                     options.get("frame_ids"))
    return result,readout | {"vectors":field.report()}


def _verification(context):
    instrument = context.radiometric()
    fitted = context.calibration(instrument)
    field = context.make_field(instrument,fitted)
    frame = _choose(context.capture,context.options.get("blind_frame_id"),"verify")
    images,report = verification.compare_cutoff(instrument,fitted,field,context.clear(),frame,
        context.options.get("tolerance_adu",24),context.options.get("roi"))
    return images,report | {"angular_sources":field.report()}


def _acceptance(context):
    instrument = context.radiometric()
    fitted = context.calibration(instrument)
    field = context.make_field(instrument,fitted)
    masks,report = acceptance.angular_acceptance(context.capture,field,context.options)
    return masks,report | {"angular_sources":field.report()}


def _screen_placement(context):
    return screen_placement.build_placement(context.capture, context.options)


def _repeat(initial, later):
    base_radio,repeat_radio = initial.radiometric(),later.radiometric()
    base_fit,repeat_fit = initial.calibration(base_radio),later.calibration(repeat_radio)
    base_vector,repeat_vector = initial.make_field(base_radio,base_fit),later.make_field(repeat_radio,repeat_fit)
    base_light = radiometry.transmission_layer(base_radio,initial.clear())
    repeat_light = radiometry.transmission_layer(repeat_radio,later.clear())
    images,report = repeat.difference(initial.capture,later.capture,base_vector,repeat_vector,base_light,
                                     repeat_light,initial.options)
    return images,report | {"first_vectors":base_vector.report(),"repeat_vectors":repeat_vector.report(),
                            "first_light":initial.clear().spec.id,"repeat_light":later.clear().spec.id}


DISPATCH = {"raw-review":_raw,"source-check":_source_check,"coverage":_coverage,"radiometry":_radio,"radiometry-coverage":_ref_coverage,
            "axis-calibration":_angular_cal,"reference-stability":_stability,
            "reference-witness":_calibration_check,"stations":_stations,"single-axis":_one_pair,"transmission":_neutral,"vector-field":_vector,
            "profile":_profile,"verification":_verification,"acceptance":_acceptance,
            "screen-placement":_screen_placement}


def measure(operation, capture, options, repeat_capture=None):
    if operation not in OPERATIONS:
        raise InputError("Choose a workbench operation.")
    inputs = (capture.input_hash,)
    options = object_value(options,"Measurement options")
    main = Workspace(capture,options)
    if operation == "repeat":
        if repeat_capture is None:
            raise InputError("Choose an independent repeat capture.")
        second_options = object_value(options.get("repeat_settings",options),"Repeat settings")
        layers, summary = _repeat(main,Workspace(repeat_capture,second_options))
        inputs += (repeat_capture.input_hash,)
    else:
        layers,summary = DISPATCH[operation](main)
    recipe = {"operation":operation,"parameters":options,"input_sha256":list(inputs)}
    return Analysis(operation,ENGINE,inputs,options,summary | {"recipe":recipe},layers)
