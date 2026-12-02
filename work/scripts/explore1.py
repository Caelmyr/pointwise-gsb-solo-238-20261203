#!/usr/bin/env python3
"""Explore the finite-screen fixture raw data."""
import sys
import numpy as np
from PIL import Image
from pathlib import Path

INSPECT = Path("/workspace/work/inspect")

def load(pkg, fid):
    p = INSPECT / pkg / "frames" / f"{fid}.png"
    im = Image.open(p)
    a = np.asarray(im)
    return a

def mask(pkg, fid):
    p = INSPECT / pkg / "masks" / f"{fid}.png"
    return np.asarray(Image.open(p)) != 0

for pkg in ["source", "return-025"]:
    print("="*70)
    print("PACKAGE", pkg)
    dark = load(pkg, "dark"); opn = load(pkg, "open"); clear = load(pkg, "clear")
    print("dark dtype/shape", dark.dtype, dark.shape, "min/max/mean", dark.min(), dark.max(), round(dark.mean(),2))
    print("open dtype/shape", opn.dtype, opn.shape, "min/max/mean", opn.min(), opn.max(), round(opn.mean(),2))
    print("clear min/max/mean", clear.min(), clear.max(), round(clear.mean(),2))
    md = mask(pkg,"dark"); mo = mask(pkg,"open"); mc = mask(pkg,"clear")
    print("mask dark all?", md.all(), "open all?", mo.all(), "clear all?", mc.all())
    print("dark unique count", len(np.unique(dark)), "sample row0", dark[0,:6])
    print("open unique count", len(np.unique(opn)), "sample row0", opn[0,:6])
    # per-pixel span stats
    span = opn.astype(float) - dark.astype(float)
    print("span min/max/mean", span.min(), span.max(), round(span.mean(),1))
    # normalized clear
    nclear = (clear.astype(float)-dark.astype(float))/span
    print("normalized clear: min %.4f max %.4f mean %.4f" % (nclear.min(), nclear.max(), nclear.mean()))
    np.set_printoptions(precision=3, suppress=True, linewidth=200)
    print("clear normalized map (rows=y 0..20, cols=x 0..20):")
    print(nclear)
