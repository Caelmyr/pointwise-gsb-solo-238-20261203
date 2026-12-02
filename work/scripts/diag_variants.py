#!/usr/bin/env python3
"""Diagnose the D=25 deposition kernel: compare candidate operators against
the observed screen-a flash (known 9 source cells)."""
import numpy as np
from PIL import Image
from pathlib import Path
from scipy.special import ndtr

INSPECT = Path("/workspace/work/inspect")
OUT = Path("/workspace/work/out")
PITCH = 0.02; ORIGIN = -0.2; N = 21
d = np.load(OUT / "params.npz")
T, thx, thy, sx, sy = d["T"], d["thx"], d["thy"], float(d["sx"]), float(d["sy"])
DARK, OPEN = 1000.0, 51000.0; SPAN = OPEN - DARK

def raw(pkg, fid):
    return np.asarray(Image.open(INSPECT / pkg / "frames" / f"{fid}.png")).astype(np.float64)

def obs(pkg, fid):
    return (raw(pkg, fid) - DARK) / SPAN

cc = ORIGIN + PITCH*np.arange(N); rc = cc
cb_lo = cc - PITCH/2; cb_hi = cc + PITCH/2
Xs, Ys = np.meshgrid(cc, rc)
MA = np.zeros((N,N), bool); MA[9:12, 4:7] = True
MB = np.zeros((N,N), bool); MB[9:12, 14:17] = True

obsA25 = obs("return-025", "screen-a")
obsA100 = obs("return-100", "screen-a")

def deposit_exact(D, mask, sig_x=None, sig_y=None, thx_m=None, thy_m=None,
                  src_footprint=0.0):
    """V1: exact rectangle CDF integration over screen cells.
    Optional convolution with uniform source-cell square footprint (mm)."""
    sxx = sx if sig_x is None else sig_x
    syy = sy if sig_y is None else sig_y
    tx = thx if thx_m is None else thx_m
    ty = thy if thy_m is None else thy_m
    W = np.where(mask, T, 0.0)
    F = np.zeros((N,N))
    # effective angular sigma after convolving source square footprint variance
    if src_footprint > 0:
        # footprint uniform over [-f/2,f/2] -> var f^2/12 mm^2 at source plane;
        # adds to screen spatial variance; convert to mrad-equivalent.
        add_mrad2_x = (src_footprint**2/12.0) * (1000.0/D)**2
        add_mrad2_y = add_mrad2_x
        sxx = np.sqrt(sxx**2 + add_mrad2_x)
        syy = np.sqrt(syy**2 + add_mrad2_y)
    for r in range(N):
        for c in range(N):
            w = W[r,c]
            if w == 0: continue
            xs_, ys_ = Xs[r,c], Ys[r,c]
            qx_lo = 1000.0*(cb_lo[None,:] - xs_)/D
            qx_hi = 1000.0*(cb_hi[None,:] - xs_)/D
            qy_lo = 1000.0*(cb_lo[:,None] - ys_)/D
            qy_hi = 1000.0*(cb_hi[:,None] - ys_)/D
            mx = ndtr((qx_hi-tx[r,c])/sxx) - ndtr((qx_lo-tx[r,c])/sxx)   # (1,21)
            my = ndtr((qy_hi-ty[r,c])/syy) - ndtr((qy_lo-ty[r,c])/syy)   # (21,1)
            F += w*(mx*my)
    return F

def deposit_center(D, mask, sig_x=None, sig_y=None):
    """V2: midpoint/center sampling: Gaussian angular PDF at cell-center angle
    times angular cell width (equivalent to physical PDF x cell area)."""
    sxx = sx if sig_x is None else sig_x
    syy = sy if sig_y is None else sig_y
    W = np.where(mask, T, 0.0)
    F = np.zeros((N,N))
    dq = 1000.0*PITCH/D  # mrad width of one screen cell in angle
    for r in range(N):
        for c in range(N):
            w = W[r,c]
            if w == 0: continue
            qx_c = 1000.0*(cc[None,:] - Xs[r,c])/D          # mrad to each screen col center
            qy_c = 1000.0*(rc[:,None] - Ys[r,c])/D
            px = np.exp(-0.5*((qx_c - thx[r,c])/sxx)**2)/(sxx*np.sqrt(2*np.pi))
            py = np.exp(-0.5*((qy_c - thy[r,c])/syy)**2)/(syy*np.sqrt(2*np.pi))
            F += w * (px*dq) * (py*dq)
    return F

def report(name, F, O):
    diff = F - O
    print(f"{name:38s} sumF={F.sum():.5f} sumO={O.sum():.5f} max|d|={np.abs(diff).max():.6f} "
          f"rms={np.sqrt((diff**2).mean()):.6f} maxcode={np.abs(np.rint(DARK+SPAN*F)-raw('return-025','screen-a')).max():.0f}"
          if O is obsA25 else
          f"{name:38s} sumF={F.sum():.5f} sumO={O.sum():.5f} max|d|={np.abs(diff).max():.6f} rms={np.sqrt((diff**2).mean()):.6f}")

print("=== D=25 screen-a variants vs obsA25 ===")
F1 = deposit_exact(25, MA)
report("V1 exact rect CDF", F1, obsA25)
F2 = deposit_center(25, MA)
report("V2 center sampling", F2, obsA25)
for fp in [0.01, 0.02, 0.04, 0.06]:
    report(f"V1 + src footprint f={fp}mm", deposit_exact(25, MA, src_footprint=fp), obsA25)
for sg in [0.55, 0.58, 0.60, 0.62, 0.65, 0.70]:
    report(f"V1 sigma={sg}", deposit_exact(25, MA, sig_x=sg, sig_y=sg), obsA25)

print("\n=== D=100 screen-a variants vs obsA100 ===")
F1b = deposit_exact(100, MA)
report("V1 exact rect CDF", F1b, obsA100)
F2b = deposit_center(100, MA)
report("V2 center sampling", F2b, obsA100)

print("\n--- obsA25 block (rows 6-14, cols 0-9) ---")
np.set_printoptions(precision=4, suppress=True, linewidth=200)
print(obsA25[6:15, 0:10])
print("--- V1 exact block ---")
print(F1[6:15, 0:10])
print("--- V1 - obs block ---")
print(F1[6:15, 0:10] - obsA25[6:15, 0:10])
print("--- V2 center block ---")
print(F2[6:15, 0:10])
print("--- V2 - obs block ---")
print(F2[6:15, 0:10] - obsA25[6:15, 0:10])
