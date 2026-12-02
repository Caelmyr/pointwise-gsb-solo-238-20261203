"""Compare an independently encoded cutoff with the recovered native angular fields."""

import numpy as np
from scipy.special import ndtr

from .geometry import Box
from .layers import Layer, Reason, finite_stats, mark
from .native import float_value
from .radiometry import transmission_layer


def _window(array, flags, region):
    copy = flags.copy()
    mark(copy, ~region.mask(array.shape), Reason.OUTSIDE_REGION)
    return copy


def _categories(observed_flags,prediction_flags,common,mismatch,region):
    inside = region.mask(common.shape)
    known_only = inside & (observed_flags == 0) & (prediction_flags != 0)
    predicted_only = inside & (observed_flags != 0) & (prediction_flags == 0)
    codes = np.zeros(common.shape,dtype=float)
    codes[known_only] = 1
    codes[predicted_only] = 2
    codes[common & ~mismatch] = 3
    codes[mismatch] = 4
    flags = np.zeros(common.shape,dtype=np.uint16)
    mark(flags, ~inside, Reason.OUTSIDE_REGION)
    return Layer.build("verification","Independent cutoff verification","evidence class","zones",codes,flags,(0,4))


def compare_cutoff(radiometry, calibration, vector, clear_frame, blind_frame,
                   allowed_adu=24, requested_region=None):
    tolerance = float_value(allowed_adu,"Independent raw-code tolerance",1,1000)
    region = Box.parse(requested_region,radiometry.capture.shape)
    neutral = transmission_layer(radiometry,clear_frame)
    projected,pflags = vector.project(blind_frame.spec.angle_deg)
    center,width = calibration.project(blind_frame.spec.angle_deg)
    safe_neutral = np.nan_to_num(neutral.values,nan=0)
    _, record_flags = radiometry.normalized(blind_frame)
    predict_flags = _window(projected,pflags | neutral.flags,region)
    record_flags = _window(projected,record_flags,region)
    passed_fraction = ndtr((projected-center-blind_frame.spec.cutoff_mrad)/width)
    predicted = radiometry.predicted_code(safe_neutral*passed_fraction)
    observed = blind_frame.raw.astype(float)
    residual = observed-predicted
    common = (predict_flags == 0) & (record_flags == 0)
    mismatch = common & (np.abs(residual) > tolerance)
    codes = _categories(record_flags,predict_flags,common,mismatch,region)
    code_min,code_max = radiometry.capture.code_min,radiometry.capture.code_max
    display_error = max(25.,tolerance*1.5)
    images = (
        codes,
        Layer.build("prediction","Predicted independent cutoff count","ADU","gray",
                    predicted,predict_flags,(code_min,code_max)),
        Layer.build("independent","Observed independent cutoff count","ADU","gray",
                    observed,record_flags,(code_min,code_max)),
        Layer.build("residual","Independent observed − predicted","ADU","diverging",
                    residual,predict_flags|record_flags,(-display_error,display_error)),
    )
    accepted = int(np.count_nonzero(common & ~mismatch))
    unknown = int(region.pixel_count-np.count_nonzero(common))
    rejected = int(np.count_nonzero(mismatch))
    status = "mismatch" if rejected else "partial" if unknown else "all within tolerance"
    report = {"status":status,"independent_capture_id":blind_frame.spec.id,
              "independent_angle_deg":blind_frame.spec.angle_deg,
              "independent_cutoff_mrad":blind_frame.spec.cutoff_mrad,
              "clear_frame_id":clear_frame.spec.id,"tolerance_adu":tolerance,
              "region":region.as_list(),"within_tolerance":accepted,
              "outside_tolerance":rejected,"unverifiable":unknown,
              "legend":{"0":"No source and prediction","1":"Observed only","2":"Prediction only",
                        "3":"Compared within tolerance","4":"Compared outside tolerance"},
              "residual_adu":finite_stats(residual[common])}
    return images,report
