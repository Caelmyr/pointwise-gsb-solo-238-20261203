#!/usr/bin/env python3
"""Fit the effective screen deposition kernel width from the real A flashes
at D=25 and D=100; test angular-sigma vs fixed spatial-blur hypotheses."""
import numpy as np
from PIL import Image
from pathlib import Path
from scipy.special import ndtr

INSPECT = Path("/workspace/work/inspect"); OUT = Path("/workspace/work/out")
PITCH = 0.02; ORIGIN = -0.2; N = 21
d = np.load(OUT / "params.npz")
T, thx, thy = d["T"], d["thx"], d["thy"]
DARK, OPEN = 1000.0, 51000.0
def raw(pkg, fid): return np.asarray(Image.open(INSPECT/pkg/"frames"/f"{fid}.png")).astype(float)
def obs(pkg, fid): return (raw(pkg,fid)-DARK)/(OPEN-DARK)
cc = ORIGIN + PITCH*np.arange(N)
b_lo = cc - PITCH/2; b_hi = cc + PITCH/2
Xs, Ys = np.meshgrid(cc, cc)
MA = np.zeros((N,N), bool); MA[9:12,4:7] = True
Mall = np.ones((N,N), bool)
oA25 = obs("return-025","screen-a"); oA100 = obs("return-100","screen-a")
oF25 = obs("return-025","screen-full"); oF100 = obs("return-100","screen-full")

def deposit_phys(D, mask, sig_ang=0.6, extra_mm=0.0, thx_m=None, thy_m=None):
    """Cell-integrated Gaussian in physical screen coords with per-emitter
    sigma = sqrt((D*sig_ang/1000)^2 + extra_mm^2) per axis."""
    tx = thx if thx_m is None else thx_m; ty = thy if thy_m is None else thy_m
    W = np.where(mask, T, 0.0); F = np.zeros((N,N))
    sx = np.sqrt((D*sig_ang/1000.0)**2 + extra_mm**2)
    sy = sx
    for r in range(N):
        for c in range(N):
            w = W[r,c]
            if not w: continue
            xl = Xs[r,c] + D*tx[r,c]/1000.0
            yl = Ys[r,c] + D*ty[r,c]/1000.0
            mx = ndtr((b_hi[None,:]-xl)/sx) - ndtr((b_lo[None,:]-xl)/sx)
            my = ndtr((b_hi[:,None]-yl)/sy) - ndtr((b_lo[:,None]-yl)/sy)
            F += w*mx*my
    return F

def rms(F, O, mask=None):
    e = F-O if mask is None else (F-O)[mask]
    return np.sqrt((e**2).mean()), np.abs(e).max()

print("Grid search: pure angular sigma (extra=0), A flash")
best = []
for sa in np.arange(0.50, 0.901, 0.01):
    F25 = deposit_phys(25, MA, sig_ang=sa)
    F100 = deposit_phys(100, MA, sig_ang=sa)
    r25, m25 = rms(F25, oA25); r100, m100 = rms(F100, oA100)
    best.append((r25+r100, sa, r25, m25, r100, m100))
for row in sorted(best)[:6]:
    print(f"  sig={row[1]:.2f}  rms25={row[2]:.6f} max25={row[3]:.6f} | rms100={row[4]:.6f} max100={row[5]:.6f}")

print("\nGrid search: fixed spatial extra_mm with sig_ang=0.6, A flash")
best = []
for ex in np.arange(0.0, 0.0501, 0.002):
    F25 = deposit_phys(25, MA, 0.6, ex)
    F100 = deposit_phys(100, MA, 0.6, ex)
    r25, m25 = rms(F25, oA25); r100, m100 = rms(F100, oA100)
    best.append((r25+r100, ex, r25, m25, r100, m100))
for row in sorted(best)[:8]:
    print(f"  extra={row[1]:.3f}mm  rms25={row[2]:.6f} max25={row[3]:.6f} | rms100={row[4]:.6f} max100={row[5]:.6f}")

print("\nJoint 2D fit sig_ang x extra (A flashes both distances), coarse")
best2 = None
for sa in np.arange(0.55, 0.701, 0.01):
    for ex in np.arange(0.0, 0.0301, 0.002):
        F25 = deposit_phys(25, MA, sa, ex); F100 = deposit_phys(100, MA, sa, ex)
        r25,_ = rms(F25,oA25); r100,_ = rms(F100,oA100)
        score = r25+r100
        if best2 is None or score < best2[0]:
            best2 = (score, sa, ex, r25, r100)
print("  best:", best2)

print("\nEvaluate candidate params on FULL maps:")
for name, kw in [("sig0.60 ex0", dict(sig_ang=0.6, extra_mm=0.0)),
                 ("sig0.60 ex0.006", dict(sig_ang=0.6, extra_mm=0.00577)),
                 ("sig0.60 ex0.010", dict(sig_ang=0.6, extra_mm=0.010)),
                 ("sig0.68 ex0", dict(sig_ang=0.68, extra_mm=0.0)),
                 ("sig0.64 ex0.004", dict(sig_ang=0.64, extra_mm=0.004))]:
    F25 = deposit_phys(25, Mall, **kw); F100 = deposit_phys(100, Mall, **kw)
    r25,m25 = rms(F25,oF25); r100,m100 = rms(F100,oF100)
    print(f"  {name:18s} FULL25 rms={r25:.6f} max={m25:.6f} sum={F25.sum():.4f} | "
          f"FULL100 rms={r100:.6f} max={m100:.6f} sum={F100.sum():.4f}")
    FA25 = deposit_phys(25, MA, **kw)
    print(f"  {'':18s} A25    rms={rms(FA25,oA25)[0]:.6f} max={rms(FA25,oA25)[1]:.6f}")
