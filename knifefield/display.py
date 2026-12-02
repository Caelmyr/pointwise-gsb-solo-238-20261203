"""Scientific image displays retain missingness and distinguish signed directions."""

from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw

from .layers import Layer, Reason, mark
from .native import InputError, float_value

GRADIENTS = {
    "gray": ((13,19,31),(69,80,101),(152,166,190),(239,244,250)),
    "magnitude": ((16,16,38),(62,40,116),(168,69,127),(241,142,94),(255,226,162)),
    "diverging": ((13,105,144),(65,185,207),(224,237,242),(237,143,108),(163,46,80)),
    "sequential": ((16,22,38),(41,60,107),(73,112,155),(116,186,191),(216,244,218)),
    "phase": ((238,124,99),(225,196,104),(112,198,164),(90,166,222),
              (147,120,223),(201,97,158),(238,124,99)),
}
ZONE_COLORS = ((40,49,66),(104,156,208),(225,179,95),(106,205,177),(237,119,127))


def _interpolated(scaled, stops):
    stops = np.asarray(stops, dtype=float)
    flat = scaled.ravel()
    locations = np.linspace(0,1,len(stops))
    channels = [np.interp(flat,locations,stops[:,channel]) for channel in range(3)]
    pixels = np.column_stack(channels)
    return np.rint(pixels).astype(np.uint8).reshape(scaled.shape + (3,))


def _underlay(shape):
    row,column = np.indices(shape)
    alternate = ((row//3 + column//3) % 2).astype(np.uint8)
    return alternate[...,None]*np.array([10,10,14],dtype=np.uint8) + np.array([24,28,42],dtype=np.uint8)


def paint(layer, low=None, high=None, palette=None):
    lo = layer.display_min if low is None else float_value(low,"Display minimum",-100000,100000)
    hi = layer.display_max if high is None else float_value(high,"Display maximum",-100000,100000)
    if hi <= lo:
        raise InputError("The display maximum must exceed its minimum.")
    chosen = palette or layer.palette
    valid = layer.valid
    pixels = _underlay(layer.values.shape)
    if chosen == "zones":
        values = np.nan_to_num(layer.values,nan=0.0)
        indices = np.clip(np.rint(values),0,len(ZONE_COLORS)-1).astype(np.int8)
        pixels[valid] = np.asarray(ZONE_COLORS,dtype=np.uint8)[indices[valid]]
    elif chosen in GRADIENTS:
        values = np.nan_to_num(layer.values,nan=lo)
        scaled = np.clip((values-lo)/(hi-lo),0,1)
        displayed = _interpolated(scaled,GRADIENTS[chosen])
        pixels[valid] = displayed[valid]
    else:
        raise InputError("The selected image palette is unknown.")
    return pixels


def png_image(pixels):
    output = BytesIO()
    Image.fromarray(pixels).save(output,format="PNG",compress_level=6)
    return output.getvalue()


def preview_original(capture, frame, mark_hidden=True):
    flags = np.zeros(capture.shape,dtype=np.uint16)
    if mark_hidden:
        mark(flags,~frame.present,Reason.MISSING_FRAME)
    native = Layer.build("raw","Native detector original","ADU","gray",frame.raw,flags,
                         (capture.code_min,capture.code_max))
    return png_image(paint(native))


def show_mask(frame):
    pixels = np.zeros(frame.present.shape+(3,),dtype=np.uint8)
    pixels[frame.present] = (155,212,205)
    pixels[~frame.present] = _underlay(frame.present.shape)[~frame.present]
    return png_image(pixels)


@dataclass(frozen=True)
class ArrowOptions:
    step: int
    saturation: float
    scale: int

    @classmethod
    def from_args(cls, args):
        step = args.get("stride",9)
        size = args.get("scale",3)
        saturation = args.get("full_arrow_mrad",.7)
        if type(step) is not int or not 5 <= step <= 40:
            raise InputError("Arrow spacing must be 5–40 native pixels.")
        if type(size) is not int or not 2 <= size <= 5:
            raise InputError("Arrow image scale must be 2–5.")
        saturation = float_value(saturation,"Full arrow deflection",.10,4.5)
        return cls(step,saturation,size)


def _arrow_length(vector, bearing, length, center):
    ux,uy = bearing
    sx,sy = center
    ex,ey = sx+length*ux,sy+length*uy
    wing = max(2.5,min(6.0,length*.36))
    ax,ay = ex-wing*ux+wing*.52*uy,ey-wing*uy-wing*.52*ux
    bx,by = ex-wing*ux-wing*.52*uy,ey-wing*uy+wing*.52*ux
    vector.line((sx,sy,ex,ey),fill=(226,246,246),width=1)
    vector.polygon([(ex,ey),(ax,ay),(bx,by)],fill=(226,246,246))


def overlay_arrows(horizontal, vertical, base_layer, cfg):
    """Draw a display-only vector field, with no arrows on unsupported native cells."""
    if any(layer.values.shape != base_layer.values.shape for layer in (horizontal,vertical)):
        raise InputError("The angular components do not occupy the same image grid.")
    rgb = Image.fromarray(paint(base_layer))
    h,w = base_layer.values.shape
    image = rgb.resize((w*cfg.scale,h*cfg.scale),resample=Image.Resampling.NEAREST)
    vector = ImageDraw.Draw(image)
    valid = horizontal.valid & vertical.valid
    for row in range(cfg.step//2,h,cfg.step):
        for col in range(cfg.step//2,w,cfg.step):
            if not valid[row,col]:
                continue
            x,y = horizontal.values[row,col], vertical.values[row,col]
            direction_scale = np.hypot(x,y)
            at = ((col+.5)*cfg.scale,(row+.5)*cfg.scale)
            if direction_scale < .018:
                scale = cfg.scale*.58
                vector.ellipse((at[0]-scale,at[1]-scale,at[0]+scale,at[1]+scale),
                               outline=(228,243,247))
                continue
            length = min(direction_scale/cfg.saturation,1)*cfg.step*cfg.scale*.71
            if length >= 3:
                _arrow_length(vector,(x/direction_scale,y/direction_scale),length,at)
    out = BytesIO()
    image.save(out,format="PNG")
    return out.getvalue()
