"""Native line readings preserve pixel addresses and unsupported intervals."""

from dataclasses import dataclass
from itertools import groupby
from math import hypot

import numpy as np

from .geometry import PixelLine, physical_point
from .layers import Layer, Reason, explain, finite_stats, mark
from .native import InputError, int_value


@dataclass(frozen=True)
class ProfileLayer:
    identity: str
    label: str
    unit: str
    values: np.ndarray
    reasons: np.ndarray

    @classmethod
    def from_image(cls, layer, rows, columns):
        return cls(layer.identity,layer.title,layer.unit,
                   layer.values[rows,columns], layer.flags[rows,columns])

    def value(self, index):
        return float(self.values[index]) if self.reasons[index] == 0 else None

    def reason_codes(self, index):
        return explain(int(self.reasons[index]))

    def summary(self):
        valid = self.reasons == 0
        return {"id":self.identity,"title":self.label,"unit":self.unit,
                "usable_samples":int(np.count_nonzero(valid)),
                "missing_samples":int(np.count_nonzero(~valid)),
                "statistics":finite_stats(self.values[valid])}


def _point_covers(capture, ids, rows, columns):
    captures = [capture.frame(frame_id) for frame_id in ids]
    return [(frame.spec.id,frame.raw[rows,columns],frame.present[rows,columns]) for frame in captures]


def _line_xy(direction):
    dc = direction.end[0] - direction.start[0]
    dr = direction.end[1] - direction.start[1]
    norm = hypot(dc,dr)
    return dc/norm,dr/norm


def _line_band(vector, direction):
    run, rise = _line_xy(direction)
    twoway = vector.joint_flags
    if rise == 0:
        along_flags,cross_flags = vector.xflags,vector.yflags
    elif run == 0:
        along_flags,cross_flags = vector.yflags,vector.xflags
    else:
        along_flags,cross_flags = twoway,twoway
    along = run*vector.px + rise*vector.py
    cross = -rise*vector.px + run*vector.py
    extent = max(vector.xb,vector.yb)*np.sqrt(2)
    return (
        Layer.build("along","Angular deflection tangent to path","mrad","diverging",
                    along,along_flags,(-extent,extent)),
        Layer.build("across","Angular deflection towards path right","mrad","diverging",
                    cross,cross_flags,(-extent,extent))
    )


def _spans(accumulated, projected):
    grouped = groupby(enumerate(accumulated), key=lambda entry: entry[1] == 0)
    owned = []
    for good, records in grouped:
        indices = [index for index,_ in records]
        p0,p1 = indices[0],indices[-1]
        owned.append({"first_sample":p0,"last_sample":p1,
                      "from_mm":projected[p0],"to_mm":projected[p1],
                      "samples":len(indices),"supported":bool(good)})
    return owned


def _crossings(series, distances):
    """Report neighboring measured signed crossings without interpolating over a mask."""
    changes = []
    last = None
    for index,value in enumerate(series):
        if not np.isfinite(value):
            last = None
            continue
        if last is not None and value*last[1] < 0:
            previous = last[0]
            f = float(abs(last[1])/(abs(last[1])+abs(value)))
            low,high = distances[previous], distances[index]
            changes.append({"first_sample":previous,"last_sample":index,
                            "bracket_mm":[low,high],"linear_estimate_mm":low+f*(high-low)})
        last = (index,value)
    return changes


def profile(capture, vector, clear_layer, start, end, show_ids=None):
    line = PixelLine.from_options(start,end,capture.shape)
    coordinates = list(line.cells())
    columns,rows = np.transpose(coordinates)
    distances = list(line.distances(capture.spacing_mm))
    variants = _line_band(vector,line)
    raw_ids = show_ids
    if raw_ids is None:
        raw_ids = vector.x_pair.source_ids()+vector.y_pair.source_ids()
    if (not isinstance(raw_ids,list) or len(raw_ids) > 8
        or any(not isinstance(value,str) for value in raw_ids) or len(set(raw_ids)) != len(raw_ids)):
        raise InputError("Choose up to eight different original frames for line readout.")
    raw = _point_covers(capture,raw_ids,rows,columns)
    plot_layers = [ProfileLayer.from_image(layer,rows,columns) for layer in variants + (clear_layer,)]
    samples = []
    for index,((column,row),distance) in enumerate(zip(coordinates,distances)):
        source = {identity:int(values[index]) if present[index] else None for identity,values,present in raw}
        payload = {"index":index,"column":column,"row":row,"distance_mm":distance,
                   "raw_adu":source,"values":{layer.identity:layer.value(index) for layer in plot_layers},
                   "unavailable":{layer.identity:layer.reason_codes(index) for layer in plot_layers
                                  if layer.reasons[index] != 0}}
        samples.append(payload | physical_point(capture,column,row))
    illustration = np.zeros(capture.shape,dtype=float)
    illustration[rows,columns] = 1
    overview = Layer.build("profile-track","Native sampled pixels","path","zones",
                           illustration,np.zeros(capture.shape,dtype=np.uint16),(0,1))
    summary = {
        "start_px":list(line.start),"end_px":list(line.end),
        "length_mm":line.length_mm(capture.spacing_mm),"sample_count":len(samples),
        "raw_source_ids":list(raw_ids),"samples":samples,
        "charts":[layer.summary() for layer in plot_layers],
        "tangent_intervals":_spans(plot_layers[0].reasons,distances),
        "normal_intervals":_spans(plot_layers[1].reasons,distances),
        "tangent_signed_crossings":_crossings(plot_layers[0].values,distances),
        "normal_signed_crossings":_crossings(plot_layers[1].values,distances),
        "method":"Use exactly the touched detector cells. Distances project their centers onto the chosen line."
    }
    return (overview,variants[0],variants[1],clear_layer),summary
