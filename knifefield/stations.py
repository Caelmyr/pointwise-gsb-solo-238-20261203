"""Read small native apertures with one shared support set at each optical station."""

from dataclasses import dataclass
from itertools import pairwise
from math import hypot

import numpy as np

from .geometry import physical_point
from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value, key_value, object_value, points, string_value
from .radiometry import transmission_layer

CAP = 28
STATION_CLASSES = {"0":"Outside station","1":"No joint optical measurement",
                   "2":"Enough joint optical support","3":"Partial optical support"}


@dataclass(frozen=True)
class Station:
    identity: str
    label: str
    position: tuple[int, int]
    radius: float

    @classmethod
    def parse(cls,row,shape):
        row = object_value(row,"Aperture station")
        identity = key_value(row.get("id"),"Aperture station ID")
        title = string_value(row.get("label",identity),"Native station label",60)
        where = points(row.get("position"),shape,"Aperture center")
        size = float_value(row.get("radius_px",3.0),"Aperture radius",0,26)
        return cls(identity,title,where,size)

    def aperture(self,shape):
        x,y = self.position
        rows,cols = np.ogrid[:shape[0],:shape[1]]
        measured = ((rows-y)**2 + (cols-x)**2) <= self.radius**2
        filled = int(measured.sum())
        radius = int(np.ceil(self.radius))
        span = np.arange(-radius,radius+1)
        nominal = int(np.count_nonzero(span[:,None]**2 + span[None,:]**2 <= self.radius**2))
        return measured,filled,nominal

    def location(self,capture):
        column,row = self.position
        return {"id":self.identity,"label":self.label,"column":column,"row":row,
                "radius_px":self.radius,"radius_mm":self.radius*capture.spacing_mm
               } | physical_point(capture,column,row)


@dataclass(frozen=True)
class ObservationSet:
    joint: np.ndarray
    radius_mask: np.ndarray
    actual: int
    nominal: int
    observed: int
    retained: bool

    @property
    def support_fraction(self):
        return self.observed/self.nominal

    def public(self):
        return {"supported_pixels":self.observed,"grid_pixels_inside_aperture":self.actual,
                "total_requested_pixels":self.nominal,
                "aperture_past_acquired_edge":self.nominal-self.actual,
                "joint_support_fraction":self.support_fraction,
                "meets_minimum_support":self.retained}


def _default_stations(capture):
    h,w = capture.shape
    return [{"id":"west","label":"West station","position":[w//4,2*h//5],"radius_px":4},
            {"id":"center","label":"Center station","position":[w//2,h//2],"radius_px":4},
            {"id":"east","label":"East station","position":[3*w//4,3*h//5],"radius_px":4}]


def _unpack_stations(capture,options):
    list_rows = options.get("stations",_default_stations(capture))
    if not isinstance(list_rows,list) or not 1 <= len(list_rows) <= CAP:
        raise InputError(f"Place between one and {CAP} native apertures.")
    stations = [Station.parse(item,capture.shape) for item in list_rows]
    if len({station.identity for station in stations}) != len(stations):
        raise InputError("Each native station needs a unique ID.")
    return stations


def _original_selection(capture, vector, clear_id, options):
    chosen = options.get("source_ids",vector.x_pair.source_ids()+vector.y_pair.source_ids()+[clear_id])
    if not isinstance(chosen,list) or not 1 <= len(chosen) <= 12:
        raise InputError("Choose one to twelve matching native originals for station detail.")
    items = [capture.frame(identity) for identity in chosen]
    if len({item.spec.id for item in items}) != len(items):
        raise InputError("A station cannot count the same original exposure twice.")
    return tuple(items)


def _supported(station,capture,field,neutral,limit):
    circle,physical_count,nominal = station.aperture(capture.shape)
    jointly_read = circle & (field.joint_flags == 0) & neutral.valid
    count = int(jointly_read.sum())
    usable = count > 0 and count/nominal >= limit
    return ObservationSet(jointly_read,circle,physical_count,nominal,count,usable)


def _native_station(frame, sites):
    reads = sites.radius_mask & frame.present
    return {"frame_id":frame.spec.id,"role":frame.spec.role,"azimuth_deg":frame.spec.angle_deg,
            "raw_supported_count":int(reads.sum()),"native_codes_adu":finite_stats(frame.raw[reads].astype(float)),
            "observed_in_joint_subset":int(np.count_nonzero(sites.joint & frame.present)),
            "raw_frame_sha256":frame.spec.raw_hash,"independent_mask_sha256":frame.spec.support_hash}


def _read_aperture(field,neutral,sites):
    names = (("deflection_x_mrad",field.px),("deflection_y_mrad",field.py),
             ("magnitude_mrad",field.magnitude),("direct_transmission",neutral.values))
    records = {label:finite_stats(values[sites.joint]) for label,values in names}
    if sites.observed:
        x = float(field.px[sites.joint].mean())
        y = float(field.py[sites.joint].mean())
        vector = {"x_mrad":x,"y_mrad":y,"resultant_mrad":hypot(x,y),
                  "bearing_deg":float(np.degrees(np.arctan2(y,x))%360) if hypot(x,y)>=.012 else None}
    else:
        vector = {"x_mrad":None,"y_mrad":None,"resultant_mrad":None,"bearing_deg":None}
    return records,vector


def _pairs(stations, readings, spacing):
    available = {record["id"]:record for record in readings}
    comparisons = []
    for first,second in pairwise(stations):
        a,b = available[first.identity],available[second.identity]
        left,right = a["angular_resultant"],b["angular_resultant"]
        equivalent = a["meets_minimum_support"] and b["meets_minimum_support"]
        x_delta = right["x_mrad"]-left["x_mrad"] if equivalent else None
        y_delta = right["y_mrad"]-left["y_mrad"] if equivalent else None
        native_distance = hypot(first.position[0]-second.position[0],first.position[1]-second.position[1])
        comparisons.append({"first":first.identity,"second":second.identity,
                            "physical_distance_mm":native_distance*spacing,"comparable":equivalent,
                            "difference_x_mrad":x_delta,"difference_y_mrad":y_delta,
                            "resultant_change_mrad":hypot(x_delta,y_delta) if equivalent else None})
    return comparisons


def _mark_station(layers,station,sites):
    code_mask,locations,overlap = layers
    old = overlap.copy()
    overlap[sites.radius_mask] += 1
    previously_uncovered = sites.radius_mask & (old == 0)
    code = 2 if sites.retained else 3 if sites.observed else 1
    code_mask[previously_uncovered] = code
    same = sites.radius_mask & (old > 0)
    code_mask[same & (code_mask != code)] = 3
    x,y = station.position
    locations[y,x] = 1


def station_book(capture, radiometry, vector, clear, controls):
    limit = float_value(controls.get("station_minimum_support",.72),"Aperture minimum support",.05,1)
    picks = _unpack_stations(capture,controls)
    original_frames = _original_selection(capture,vector,clear.spec.id,controls)
    neutral = transmission_layer(radiometry,clear)
    classes = np.zeros(capture.shape,dtype=np.uint8)
    pins = np.zeros(capture.shape,dtype=np.uint8)
    counts = np.zeros(capture.shape,dtype=np.uint8)
    readings = []
    for station in picks:
        sites = _supported(station,capture,vector,neutral,limit)
        distribution,resultant = _read_aperture(vector,neutral,sites)
        station_data = station.location(capture) | sites.public() | {
            "optical_distribution":distribution,"angular_resultant":resultant,
            "source_count_details":[_native_station(original,sites) for original in original_frames]}
        readings.append(station_data)
        _mark_station((classes,pins,counts),station,sites)
    flags = np.zeros(capture.shape,dtype=np.uint16)
    layers = (
        Layer.build("native-apertures","Native aperture support","class","zones",classes,flags,(0,3)),
        Layer.build("station-centers","Original sample positions","class","zones",pins,flags,(0,1)),
        Layer.build("station-overlap","Number of chosen station apertures","apertures","sequential",
                    counts,flags,(0,max(int(counts.max()),1))),neutral
    )
    summary = {"station_count":len(picks),"accepted_station_count":sum(row["meets_minimum_support"] for row in readings),
               "overlap_cells":int(np.count_nonzero(counts > 1)),"minimum_support_fraction":limit,
               "stations":readings,"comparisons":_pairs(picks,readings,capture.spacing_mm),
               "measurement_original_ids":[frame.spec.id for frame in original_frames],
               "legend":STATION_CLASSES,
               "method":"All optical means share the joint set of direction and transmission observations within each aperture."}
    return layers,summary
