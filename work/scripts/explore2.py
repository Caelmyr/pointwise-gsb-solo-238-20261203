#!/usr/bin/env python3
"""Explore knife / reference / screen frames."""
import numpy as np
from PIL import Image
from pathlib import Path

INSPECT = Path("/workspace/work/inspect")
np.set_printoptions(precision=3, suppress=True, linewidth=230, threshold=10000)

def load(pkg, fid):
    return np.asarray(Image.open(INSPECT / pkg / "frames" / f"{fid}.png"))

def norm(pkg, fid):
    d = load(pkg, "dark").astype(float)
    o = load(pkg, "open").astype(float)
    a = load(pkg, fid).astype(float)
    return (a - d) / (o - d), a

for pkg in ["source"]:
    for fid in ["x-plus","x-minus","y-plus","y-minus","ref-x-0","ref-x-4","ref-x-8",
                "ref-y-0","ref-y-4","ref-y-8","blind"]:
        n, raw = norm(pkg, fid)
        print("="*100)
        print(f"{pkg}/{fid}  raw min/max {raw.min():.0f}/{raw.max():.0f}  norm min/med/max "
              f"{n.min():.4f}/{np.median(n):.4f}/{n.max():.4f}  uniq_raw={len(np.unique(raw))}")
        print(n)
