#!/usr/bin/env python3
"""Explore screen target frames across return packages."""
import numpy as np
from PIL import Image
from pathlib import Path

INSPECT = Path("/workspace/work/inspect")
np.set_printoptions(precision=4, suppress=True, linewidth=230, threshold=10000)

def load(pkg, fid):
    return np.asarray(Image.open(INSPECT / pkg / "frames" / f"{fid}.png"))

def mask(pkg, fid):
    return np.asarray(Image.open(INSPECT / pkg / "masks" / f"{fid}.png")) != 0

def norm(pkg, fid):
    d = load(pkg, "dark").astype(float)
    o = load(pkg, "open").astype(float)
    a = load(pkg, fid).astype(float)
    return (a - d) / (o - d)

for pkg in ["return-025", "return-100", "return-025-shift", "return-025-masked"]:
    print("#"*110)
    print("PACKAGE", pkg)
    for fid in ["screen-full", "screen-a", "screen-b"]:
        n = norm(pkg, fid)
        m = mask(pkg, fid)
        raw = load(pkg, fid)
        print("="*100)
        print(f"{pkg}/{fid}: raw min/max {raw.min()}/{raw.max()}  mask coverage {m.sum()}/441")
        print(f"  norm over masked: min {n[m].min():.5f} max {n[m].max():.5f} sum {n[m].sum():.4f} mean {n[m].mean():.5f}")
        print(n)
    mm = mask(pkg, "screen-full")
    if not mm.all():
        print("screen-full mask holes (row,col):", list(zip(*np.where(~mm))))
        ma = mask(pkg, "screen-a"); mb = mask(pkg, "screen-b")
        print("screen-a holes:", list(zip(*np.where(~ma))))
        print("screen-b holes:", list(zip(*np.where(~mb))))
