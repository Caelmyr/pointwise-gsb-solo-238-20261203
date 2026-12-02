"""Independent angular reference commissioning in the declared native frame."""

from dataclasses import dataclass

import numpy as np

from .calibration import fit_axis
from .geometry import Box, same_angle
from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value


@dataclass(frozen=True)
class Witness:
    frame: object
    withheld: tuple[str, ...]
    native_axis: int
    bracketed: bool
    fitted_source: object
    region: Box

    @classmethod
    def read(cls, reference, options):
        capture = reference.capture
        default = [frame for frame in capture.role("reference") if same_angle(frame.spec.angle_deg,0)]
        requested = options.get("witness_id")
        if requested is None and not default:
            raise InputError("Choose an original with an independently known aim.")
        chosen = capture.frame(requested or default[len(default)//2].spec.id,{"reference"})
        own_axis = 0 if same_angle(chosen.spec.angle_deg,0) else 90 if same_angle(chosen.spec.angle_deg,90) else None
        if own_axis is None:
            raise InputError("The reference witness must report the horizontal or vertical calibrated normal.")
        roi = Box.parse(options.get("reference_roi"),capture.shape)
        duplicates = [candidate.spec.id for candidate in capture.role("reference")
                      if candidate.spec.raw_hash == chosen.spec.raw_hash]
        calibrated = fit_axis(reference,own_axis,roi,excluded=duplicates)
        target = chosen.spec.known_tilt_mrad - chosen.spec.cutoff_mrad
        learn_poses = [point.effective_tilt for point in calibrated.points if point.used]
        bracketed = min(learn_poses) <= target <= max(learn_poses)
        return cls(chosen,tuple(duplicates),own_axis,bracketed,calibrated,roi)

    def expected_fraction(self):
        return float(self.fitted_source.estimate(self.frame.spec.known_tilt_mrad,self.frame.spec.cutoff_mrad))

    def certified_sources(self):
        return [point.frame_id for point in self.fitted_source.points if point.used]


def _holdout_layer_flags(radio, field, window):
    normalized, flags = radio.normalized(field)
    mark(flags,~window,Reason.OUTSIDE_REGION)
    return normalized,flags


def _recorded_geometry(witness):
    spec = witness.frame.spec
    return {"frame_id":spec.id, "frame_sha256":spec.raw_hash, "mask_sha256":spec.support_hash,
            "native_axis_degrees":witness.native_axis, "known_tilt_mrad":spec.known_tilt_mrad,
            "cutoff_mrad":spec.cutoff_mrad, "excluded_matching_raw_bytes":list(witness.withheld),
            "used_training_ids":witness.certified_sources(),
            "inside_fitted_tilt_domain":witness.bracketed}


def _source_summary(witness, radio, selection, fraction_limit):
    f = witness.expected_fraction()
    spot, flags = _holdout_layer_flags(radio,witness.frame,selection)
    available = flags == 0
    difference = spot - f
    residual = witness.frame.raw-radio.predicted_code(f)
    disagreement = available & (np.abs(difference) > fraction_limit)
    row = {"count_within_limit":int(np.count_nonzero(available & ~disagreement)),
           "count_outside_limit":int(disagreement.sum()), "count_masked_or_unusable":int(np.sum(selection & ~available)),
           "observed_fraction":finite_stats(spot[available]),
           "residual_fraction":finite_stats(difference[available]),
           "residual_adu":finite_stats(residual[available]),
           "expected_detector_fraction":f}
    return row, available, difference, disagreement, flags


def _result_outcome(witness, checks, available):
    if not np.any(available):
        return "no independent support"
    if not witness.bracketed:
        return "outside fitted reference angles"
    if checks["count_outside_limit"]:
        return "reference disagrees"
    if checks["count_masked_or_unusable"]:
        return "partial support"
    return "reference agrees"


def _holdout_maps(witness, radios, selection, available, diff, failure, flags, tolerance):
    grid = selection.shape
    classes = np.zeros(grid,dtype=np.uint8)
    if witness.bracketed:
        classes[available & ~failure] = 1
        classes[failure] = 2
    else:
        classes[available] = 3
    restricted = np.zeros(grid,dtype=np.uint16)
    mark(restricted,~selection,Reason.OUTSIDE_REGION)
    code_min,code_max = radios.capture.code_min,radios.capture.code_max
    source = witness.frame.raw
    bound = max(.025,tolerance*2)
    return (
        Layer.build("reference-receipt","Known-tilt receipt","class","zones",classes,restricted,(0,3)),
        Layer.build("reference-residual","Independent reference − prediction","fraction","diverging",diff,flags,(-bound,bound)),
        Layer.build("reference-original","Independent known-tilt raw image","ADU","gray",source,flags,(code_min,code_max)),
    )


def _calibration_variation(reference, witness, maximum):
    employed = witness.certified_sources()[:maximum]
    full = witness.fitted_source
    trends = []
    for name in employed:
        try:
            partial = fit_axis(reference,witness.native_axis,witness.region,
                               excluded=witness.withheld+(name,))
        except InputError as exc:
            trends.append({"also_omitted":name,"can_refit":False,"reason":str(exc)})
            continue
        original = witness.frame.spec
        prediction = partial.estimate(original.known_tilt_mrad,original.cutoff_mrad)
        trends.append({"also_omitted":name,"can_refit":True,"center_shift_mrad":partial.center_mrad-full.center_mrad,
                       "width_shift_mrad":partial.width_mrad-full.width_mrad,
                       "expected_fraction_shift":float(prediction-witness.expected_fraction())})
    return trends


def check_known_tilt(reference, options):
    witness = Witness.read(reference,options)
    fraction_limit = float_value(options.get("fraction_tolerance",.012),"Known-tilt tolerance",.001,.2)
    receipt = Box.parse(options.get("roi"),reference.capture.shape)
    selection = receipt.mask(reference.capture.shape)
    observations,available,diff,fail,flags = _source_summary(witness,reference,selection,fraction_limit)
    notes = _recorded_geometry(witness) | observations | {
        "status":_result_outcome(witness,observations,available),"reference_roi":witness.region.as_list(),
        "review_roi":receipt.as_list(),"fraction_tolerance":fraction_limit,
        "axis_fit":witness.fitted_source.browser(),
        "additional_omission_sensitivity":_calibration_variation(reference,witness,12),
        "legend":{"0":"No usable review original","1":"Within tolerance","2":"Outside tolerance","3":"Extrapolation"},
        "method":"Withhold the known-tilt original and any duplicate before fitting the angle response."
    }
    return _holdout_maps(witness,reference,selection,available,diff,fail,flags,fraction_limit),notes
