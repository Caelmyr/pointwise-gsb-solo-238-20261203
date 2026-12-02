"""Deterministic software generated optical images; no equipment is controlled."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.special import ndtr

from .native import build_capture

DATA_SOURCE = "KnifeField finite-source visible-light model. All images and independent covers are synthetic."
SHAPE = (122, 178)
PITCH = .18
SIGNAL_CEILING = 4095


@dataclass(frozen=True)
class TeachingScene:
    revision: str
    seed: int
    scene_shift: float
    label: str


SCENES = (
    TeachingScene("initial", 149, 0, "Vellum cell · first scan"),
    TeachingScene("repeat", 208, .12, "Vellum cell · repeat scan"),
)


def components(revision):
    index = {"initial": 0, "repeat": 1}[revision]
    scene = SCENES[index]
    rows, columns = np.indices(SHAPE, dtype=float)
    x = (columns - SHAPE[1] * .51) * PITCH
    y = (rows - SHAPE[0] * .51) * PITCH
    return scene, x, y


def _field(x, y, shift):
    u = x + 4.2 - shift * 11
    v = y + 1.1
    main = np.exp(-((u/4.8)**2 + (v/3.7)**2))
    secondary = np.exp(-(((x-4.4)/4.3)**2 + ((y-1.8)/5.6)**2))
    bar = np.exp(-(((x-8.5)/2.3)**2 + ((y+4.6)/1.85)**2))
    dx = (-5.55 * u / 4.8**2 * main + 5.2 * (x-4.4) / 4.3**2 * secondary
          + 1.80 * (x-8.5) / 2.3**2 * bar)
    dy = (-5.55 * v / 3.7**2 * main + 5.2 * (y-1.8) / 5.6**2 * secondary
          + 1.80 * (y+4.6) / 1.85**2 * bar)
    neutral_patch = np.exp(-(((x+1.1)/6.7)**2 + ((y-4.9)/1.8)**2))
    neutral_disk = np.exp(-(((x-7.5)/2.0)**2 + ((y-3.85)/2.0)**2))
    trans = .935 - (.42 + shift*.20) * neutral_patch - .33 * neutral_disk
    trans -= .18 * np.exp(-(((x+8)/1.8)**2 + ((y+4.7)/2.1)**2))
    return dx, dy, trans


def _reference_levels(x, y):
    offset = 96 + 3 * np.sin(y/2 + .4) + 1.4 * np.cos(x/2.4)
    lit_signal = 3340 - 24*np.hypot(x*.70, y) + 22 * np.cos(x/3) + 37*np.sin(y/4)
    return offset, lit_signal


def _projection(dx, dy, angle):
    theta = np.deg2rad(angle)
    return np.cos(theta)*dx + np.sin(theta)*dy


def _render_code(rng, analog, noise_scale=0.9):
    source = analog + rng.normal(0, noise_scale, analog.shape)
    return np.clip(np.rint(source), 0, SIGNAL_CEILING).astype(np.uint16)


def _mask(x, y, frame_id, index, seed):
    supported = np.ones(x.shape, dtype=bool)
    # These are separately encoded as independent covers and never inferred from the image values.
    if frame_id != "dark-b":
        supported[(x < -14) & (y > 7.0)] = False
    if frame_id != "open-b":
        supported[(x > 14.0) & (y < -7.4)] = False
    if frame_id in {"x-minus","y-plus","clear","blind-ne"}:
        scale = .88 if frame_id == "blind-ne" else 1
        i = {"x-minus": 0, "y-plus": 1, "clear": 2, "blind-ne": 3}[frame_id]
        supported[((x+4.85-i*3.0)**2 + (y-2.5+i*.84)**2) < (scale+.24*(seed % 3))**2] = False
    if frame_id == "y-minus":
        supported[(x > 8.45) & (x < 10.45) & (y > 1.35) & (y < 7.65)] = False
    if frame_id == "open-a":
        supported[(x > 2.55) & (x < 4.58) & (y > 1.35) & (y < 3.05)] = False
    if frame_id == "cross-stop":
        supported[(x > -1) & (x < 2) & (y < -5)] = False
    if frame_id.startswith("ref") and index % 3 == 1:
        supported[(x > 12) & (y > 5)] = False
    return supported


def _metadata(frame_id, role, label, angle=None, cutoff=None, known_tilt=None):
    packet = {"id": frame_id, "role": role, "label": label}
    if angle is not None:
        packet.update(angle_deg=angle, cutoff_mrad=cutoff)
    if known_tilt is not None:
        packet["known_tilt_mrad"] = known_tilt
    return packet


def _angles():
    return (
        ("x-plus", "cutoff", "East-facing cutoff · X+", 0, 0),
        ("x-minus", "cutoff", "West-facing cutoff · X−", 180, 0),
        ("y-plus", "cutoff", "South-facing cutoff · Y+", 90, 0),
        ("y-minus", "cutoff", "North-facing cutoff · Y−", 270, 0),
        ("blind-ne", "verify", "Independent 34° cutoff", 34, .15),
        ("blind-nw", "verify", "Independent 143° cutoff", 143, -.095),
    )


def _capture_images(scene, x, y):
    rng = np.random.default_rng(scene.seed)
    zero, lamp = _reference_levels(x, y)
    dx, dy, trans = _field(x, y, scene.scene_shift)
    index = 0
    for exposure, role, label, level in (
        ("dark-a", "dark", "Covered reference A", zero),
        ("dark-b", "dark", "Covered reference B", zero),
        ("open-a", "open", "Empty cell reference A", zero+lamp),
        ("open-b", "open", "Empty cell reference B", zero+lamp),
        ("clear", "clear", "Cell · no angular cutoff", zero+lamp*trans),
    ):
        yield _metadata(exposure, role, label), _render_code(rng, level), _mask(x,y,exposure,index,scene.seed)
        index += 1
    # A separately imaged synthetic edge card provides a practical focus and
    # scale check without using an unknown sample as a resolution witness.
    horizontal = x + .18*y + 2.60
    reference_step = ndtr(horizontal/.235)
    bands = .012*np.cos((2*np.pi/.95) * y) * np.exp(-((x-4)/9)**4)
    card = zero + lamp*(.18 + .57*reference_step + bands)
    for frame_id,label,shift in (("edge-target","Independent slanted-edge target",0),
                                 ("edge-check","Reseat check on the same target",.36)):
        target = card if shift == 0 else zero + lamp*(.18 + .57*ndtr((horizontal-shift)/.235)+bands)
        yield (_metadata(frame_id,"target",label),
               _render_code(rng,target),_mask(x,y,frame_id,index,scene.seed))
    # The X and Y source profiles differ. Each direction is constrained by known native aims.
    sigmas = {0: .47, 90: .54}
    centers = {0: .047, 90: -.032}
    poses = [-.96, -.62, -.34, -.13, .09, .28, .55, .88]
    for direction in (0, 90):
        code = "x" if direction == 0 else "y"
        for i, tilt in enumerate(poses):
            frame_id = f"ref-{code}-{i+1}"
            grade = ndtr((tilt-centers[direction]) / sigmas[direction])
            label = f"Known {code.upper()} tilt {tilt:+.2f} mrad"
            yield (_metadata(frame_id,"reference",label,direction,0,known_tilt=tilt),
                   _render_code(rng,zero+lamp*grade), _mask(x,y,frame_id,i,scene.seed))
    for frame_id, role, label, angle, threshold in _angles():
        t = np.deg2rad(angle)
        sigma = np.hypot(sigmas[0]*np.cos(t), sigmas[90]*np.sin(t))
        center = _projection(centers[0], centers[90], angle)
        aim = _projection(dx, dy, angle)
        level = zero + lamp * trans * ndtr((aim - center - threshold)/sigma)
        yield _metadata(frame_id,role,label,angle,threshold), _render_code(rng,level), _mask(x,y,frame_id,index,scene.seed)
        index += 1
    east = ndtr((dx-centers[0]-.10)/sigmas[0])
    south = ndtr((dy-centers[90]+.08)/sigmas[90])
    # This teaching receiver is an independent software exposure. Its joint source
    # distribution is deliberately not assumed by the ordinary angular workbench.
    available = np.minimum(east,south) - .37*(np.minimum(east,south)-np.maximum(0,east+south-1))
    yield (_metadata("cross-stop","receiver","Independent two-edge receiver",0,.10),
           _render_code(rng,zero+lamp*trans*available), _mask(x,y,"cross-stop",index,scene.seed))


@lru_cache(maxsize=2)
def capture_bytes(revision="initial"):
    scene, x, y = components(revision)
    header = {"title": scene.label, "source_kind":"synthetic", "source":DATA_SOURCE,
              "specimen_id":"vellum-cell", "revision":scene.revision,
              "width":SHAPE[1], "height":SHAPE[0], "spacing_mm":PITCH,
              "origin_mm":[-16.02,-10.98], "angular_frame":"detector-native",
              "code_min":0,"code_max":SIGNAL_CEILING}
    return build_capture(header, _capture_images(scene,x,y))
