#!/usr/bin/env python3
"""Kernel identification round 2 for D=25 A flash."""
import numpy as np
from PIL import Image
from pathlib import Path
from scipy.special import ndtr

INSPECT = Path("/workspace/work/inspect"); OUT = Path("/workspace/work/out")
PITCH = 0.02; ORIGIN = -0.2; N = 21
d = np.load(OUT / "params.npz")
T, thx, thy, sx, sy = d["T"], d["thx"], d["thy"], float(d["sx"]), float(d["sy"])
DARK, OPEN = 1000.0, 51000.0; SPAN = OPEN - DARK

def raw(pkg, fid):
    return np.asarray(Image.open(INSPECT / pkg / "frames" / f"{fid}.png")).astype(np.float64)
def obs(pkg, fid):
    return (raw(pkg, fid) - DARK) / SPAN

cc = ORIGIN + PITCH*np.arange(N)
cb_lo = cc - PITCH/2; cb_hi = cc + PITCH/2
Xs, Ys = np.meshgrid(cc, cc)
MA = np.zeros((N,N), bool); MA[9:12, 4:7] = True
obsA25 = obs("return-025", "screen-a")
obsFull25 = obs("return-025", "screen-full")

def v1_exact(D, mask):
    W = np.where(mask, T, 0.0); F = np.zeros((N,N))
    for r in range(N):
        for c in range(N):
            w = W[r,c]
            if not w: continue
            qx0 = 1000*(cb_lo[None,:]-Xs[r,c])/D; qx1 = 1000*(cb_hi[None,:]-Xs[r,c])/D
            qy0 = 1000*(cb_lo[:,None]-Ys[r,c])/D; qy1 = 1000*(cb_hi[:,None]-Ys[r,c])/D
            mx = ndtr((qx1-thx[r,c])/sx)-ndtr((qx0-thx[r,c])/sx)
            my = ndtr((qy1-thy[r,c])/sy)-ndtr((qy0-thy[r,c])/sy)
            F += w*mx*my
    return F

def v3_fine(D, mask, K=16):
    """Fine subcell midpoint integration of the physical 2D Gaussian density;
    approximates v1 (exact rectangle CDF). Returns full screen map."""
    W = np.where(mask, T, 0.0); F = np.zeros((N,N))
    off = (np.arange(K)+0.5)/K - 0.5                       # fractions of pitch
    Xsub = cc[None, :] + off[:, None]*PITCH                # (K,N) screen col sub-x
    Ysub = cc[None, :] + off[:, None]*PITCH                # (K,N) screen row sub-y
    sx_mm = D*sx/1000.0; sy_mm = D*sy/1000.0
    for r in range(N):
        for c in range(N):
            w = W[r,c]
            if not w: continue
            xland = Xs[r,c] + D*thx[r,c]/1000.0
            yland = Ys[r,c] + D*thy[r,c]/1000.0
            dx = (Xsub.T[None, :, None, :] - xland)/sx_mm  # (1,Ncol,1,K)
            dy = (Ysub.T[:, None, :, None] - yland)/sy_mm  # (Nrow,1,K,1)
            dens = np.exp(-0.5*(dx**2 + dy**2))/(2*np.pi*sx_mm*sy_mm)
            mass = PITCH*PITCH*dens.mean(axis=(2,3))         # (Nrow,Ncol)
            F += w*mass
    return F

def v4_discrete_splat(D, mask, normalize_grid=True, sigma_scale=1.0):
    """Simple reference-style splat: project each source cell to fractional
    screen pixel coords; evaluate normalized 2D Gaussian on the 21x21 grid
    with sigma in pixels; optionally renormalize kernel over grid."""
    W = np.where(mask, T, 0.0); F = np.zeros((N,N))
    sig_pix_x = D*sx/1000.0/PITCH*sigma_scale
    sig_pix_y = D*sy/1000.0/PITCH*sigma_scale
    gcol = np.arange(N)[None,:]; grow = np.arange(N)[:,None]
    for r in range(N):
        for c in range(N):
            w = W[r,c]
            if not w: continue
            px = (Xs[r,c] + D*thx[r,c]/1000.0 - ORIGIN)/PITCH
            py = (Ys[r,c] + D*thy[r,c]/1000.0 - ORIGIN)/PITCH
            k = np.exp(-0.5*(((gcol-px)/sig_pix_x)**2 + ((grow-py)/sig_pix_y)**2))
            if normalize_grid:
                k = k/k.sum()
            F += w*k
    return F

def stats(name, F, O):
    diff = F-O
    print(f"{name:42s} sum={F.sum():.5f} max|d|={np.abs(diff).max():.6f} rms={np.sqrt((diff**2).mean()):.6f} "
          f"p99|d|={np.quantile(np.abs(diff),0.99):.6f}")
    return diff

F1 = v1_exact(25, MA)
print("=== screen-a D=25 ===")
stats("V1 exact rect CDF", F1, obsA25)
for K in [4, 8, 16]:
    stats(f"V3 fine K={K}", v3_fine(25, MA, K), obsA25)
for ss in [1.0]:
    stats("V4 discrete splat grid-norm", v4_discrete_splat(25, MA, True, ss), obsA25)
stats("V4b discrete splat unnorm", v4_discrete_splat(25, MA, False), obsA25)

print("\n=== full screen D=25 ===")
Mall = np.ones((N,N), bool)
F1full = v1_exact(25, Mall)
stats("V1 exact full", F1full, obsFull25)
F4full = v4_discrete_splat(25, Mall, True)
stats("V4 splat full grid-norm", F4full, obsFull25)
F4bfull = v4_discrete_splat(25, Mall, False)
stats("V4 splat full unnorm", F4bfull, obsFull25)

# where are V1 full worst cells?
diff = F1full - obsFull25
idx = np.dstack(np.unravel_index(np.argsort(np.abs(diff).ravel())[::-1][:12], (N,N)))[0]
print("\nV1 full worst cells (r,c, pred, obs, diff):")
for r,c in idx:
    print(f"  ({r:2d},{c:2d}) pred={F1full[r,c]:.5f} obs={obsFull25[r,c]:.5f} d={diff[r,c]:+.5f}")
diffA = F1 - obsA25
idxA = np.dstack(np.unravel_index(np.argsort(np.abs(diffA).ravel())[::-1][:10], (N,N)))[0]
print("V1 A worst cells:")
for r,c in idxA:
    print(f"  ({r:2d},{c:2d}) pred={F1[r,c]:.5f} obs={obsA25[r,c]:.5f} d={diffA[r,c]:+.5f}")
np.savez(OUT/"variant_maps.npz", F1A=F1, F4A=v4_discrete_splat(25,MA,True),
         F1full=F1full, F4full=F4full)
