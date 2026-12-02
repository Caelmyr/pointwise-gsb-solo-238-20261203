#!/usr/bin/env python3
"""Prototype finite-screen formation: recover source params, propagate Gaussian
angular beams with exact square-cell rectangle integration, validate against
independent real screen originals."""
import json
import numpy as np
from PIL import Image
from pathlib import Path
from scipy.special import ndtr, ndtri

INSPECT = Path("/workspace/work/inspect")
OUT = Path("/workspace/work/out")
PITCH = 0.02
ORIGIN = -0.2
N = 21
AREA = PITCH * PITCH
TILTS_X = [-1.2, -0.9, -0.6, -0.3, 0.0, 0.3, 0.6, 0.9, 1.2]

# ---- screen/source geometry (same registered grid per work card) ----
cc = ORIGIN + PITCH * np.arange(N)          # cell centre coords mm (columns=x)
rc = ORIGIN + PITCH * np.arange(N)          # rows=y
cb = cc - PITCH/2; cb_hi = cc + PITCH/2     # cell bounds
rb = rc - PITCH/2; rb_hi = rc + PITCH/2
Xs, Ys = np.meshgrid(cc, rc)                # source cell centres (row,col)

def raw(pkg, fid):
    return np.asarray(Image.open(INSPECT / pkg / "frames" / f"{fid}.png")).astype(np.float64)

def norm_frame(pkg, fid, dark=None, open_=None):
    if dark is None:
        dark = raw(pkg, "dark")
        open_ = raw(pkg, "open")
    return (raw(pkg, fid) - dark) / (open_ - dark)

dark = raw("source", "dark")
open_ = raw("source", "open")
assert np.all(dark == dark[0, 0]) and np.all(open_ == open_[0, 0])
D0, O0 = float(dark[0, 0]), float(open_[0, 0])
SPAN = O0 - D0
print(f"dark={D0:.0f} open={O0:.0f} span={SPAN:.0f}")

# ---- calibration from uniform known-tilt refs (probit LS on central points,
#      mirroring knifefield.calibration._solve_curve) ----
ref_y = []
for k, t in enumerate(TILTS_X):
    code = raw("source", f"ref-x-{k}")[0, 0]
    y = (code - D0) / SPAN
    ref_y.append(y)
    print(f"ref-x-{k} tilt={t:+.1f} code={code:6.0f} norm={y:.6f}  Phi(t/0.6)={ndtr(t/0.6):.6f}")
ref_y = np.array(ref_y)
used = np.array([0.04 <= y <= 0.96 for y in ref_y])
print("used central points:", used.tolist())
tt = np.array(TILTS_X)
probit = ndtri(ref_y[used])
A = np.column_stack((tt[used], np.ones(used.sum())))
slope, intercept = np.linalg.lstsq(A, probit, rcond=None)[0]
cx, sx = -intercept / slope, 1 / slope
# all-points fit too
probit_all = ndtri(np.clip(ref_y, 1e-12, 1 - 1e-12))
Aall = np.column_stack((tt, np.ones(9)))
slope_a, int_a = np.linalg.lstsq(Aall, probit_all, rcond=None)[0]
print(f"central fit: center={cx:.6f} mrad sigma={sx:.6f} mrad")
print(f"all-point fit: center={-int_a/slope_a:.6f} sigma={1/slope_a:.6f}")
# same for y refs
ref_y_y = np.array([(raw("source", f"ref-y-{k}")[0,0]-D0)/SPAN for k in range(9)])
print("y refs identical to x?", np.allclose(ref_y_y, ref_y))
cy, sy = cx, sx

# ---- direct transmission and per-cell deflections from opposed pairs ----
T = norm_frame("source", "clear", dark, open_)
nxp = norm_frame("source", "x-plus", dark, open_)
nxm = norm_frame("source", "x-minus", dark, open_)
nyp = norm_frame("source", "y-plus", dark, open_)
nym = norm_frame("source", "y-minus", dark, open_)
print("pair sums vs T: max|xp+xm-T| =", np.abs(nxp+nxm-T).max(),
      " max|yp+ym-T| =", np.abs(nyp+nym-T).max())
rx = nxp / (nxp + nxm)
ry = nyp / (nyp + nym)
print(f"ratio x range [{rx.min():.5f},{rx.max():.5f}]  y range [{ry.min():.5f},{ry.max():.5f}]")
thx = cx + sx * ndtri(rx)
thy = cy + sy * ndtri(ry)
print("theta_x map (mrad):")
np.set_printoptions(precision=3, suppress=True, linewidth=230)
print(thx)
print("theta_y map (mrad):")
print(thy)
print(f"theta_x stats min/max/mean: {thx.min():.4f}/{thx.max():.4f}/{thx.mean():.4f}")
print(f"theta_y stats min/max/mean: {thy.min():.4f}/{thy.max():.4f}/{thy.mean():.4f}")
print("T sum =", T.sum(), " source power (I0*mm2) =", T.sum()*AREA)

# marker windows half-open px [left,top,right,bottom]
WA = (4, 9, 7, 12)
WB = (14, 9, 17, 12)
def window_mask(w):
    l, t, r, b = w
    m = np.zeros((N, N), bool)
    m[t:b, l:r] = True
    return m
MA, MB = window_mask(WA), window_mask(WB)
print("T_A sum =", T[MA].sum(), " T_B sum =", T[MB].sum())
def src_centroid(mask, ang_x=None, ang_y=None):
    W = np.where(mask, T, 0.0)
    tot = W.sum()
    xm = (W * Xs).sum() / tot
    ym = (W * Ys).sum() / tot
    return xm, ym
print("T-weighted A source centroid mm:", src_centroid(MA), " B:", src_centroid(MB))
# exact check: fit clean linear planes to recovered angles
cg = np.arange(N)[None, :] * np.ones((N, N))
rg = np.arange(N)[:, None] * np.ones((N, N))
design = np.column_stack([cg.ravel(), rg.ravel(), np.ones(N*N)])
bx, *_ = np.linalg.lstsq(design, thx.ravel(), rcond=None)
by, *_ = np.linalg.lstsq(design, thy.ravel(), rcond=None)
plane_x = (design @ bx).reshape(N, N)
plane_y = (design @ by).reshape(N, N)
print(f"theta_x plane: {bx[0]:.5f}*c + ({bx[1]:.5f})*r + ({bx[2]:.5f}) mrad")
print(f"theta_y plane: {by[0]:.5f}*c + ({by[1]:.5f})*r + ({by[2]:.5f}) mrad")
print("theta_x residual vs fitted plane max abs:", np.abs(thx - plane_x).max(), " rms:", np.sqrt(((thx-plane_x)**2).mean()))
print("theta_y residual vs fitted plane max abs:", np.abs(thy - plane_y).max(), " rms:", np.sqrt(((thy-plane_y)**2).mean()))
# exact codes at A/B centers
for (r,c) in [(10,5),(10,15),(10,4),(10,6),(9,5),(11,5)]:
    print(f"cell(r={r},c={c}): T={T[r,c]:.5f} xp={raw('source','x-plus')[r,c]:.0f} xm={raw('source','x-minus')[r,c]:.0f} "
          f"yp={raw('source','y-plus')[r,c]:.0f} ym={raw('source','y-minus')[r,c]:.0f} thx={thx[r,c]:.5f} thy={thy[r,c]:.5f}")

# ---- screen geometry already defined above ----
Xb_lo = cb[None, :]; Xb_hi = cb_hi[None, :]
Yb_lo = rb[:, None]; Yb_hi = rb_hi[:, None]

def form_map(D, cell_mask=None, theta_x_map=None, theta_y_map=None, sigma_x=None, sigma_y=None,
             weights=None):
    """Deposit every source cell's independent Cartesian Gaussian angular
    radiance into the 21x21 screen cells via exact rectangle CDF products.
    Returns irradiance-ratio map E/I0 (same units as normalized screen photo),
    total on-screen weight, total outside weight."""
    tx = thx if theta_x_map is None else theta_x_map
    ty = thy if theta_y_map is None else theta_y_map
    sx_ = sx if sigma_x is None else sigma_x
    sy_ = sy if sigma_y is None else sigma_y
    W = T if weights is None else weights
    if cell_mask is not None:
        W = np.where(cell_mask, W, 0.0)
    F = np.zeros((N, N))
    on = 0.0; out = 0.0
    for r in range(N):
        for c in range(N):
            w = W[r, c]
            if w == 0:
                continue
            xs_, ys_ = Xs[r, c], Ys[r, c]
            # mrad bounds of each screen cell as seen from this source cell
            qx_lo = 1000.0 * (Xb_lo - xs_) / D
            qx_hi = 1000.0 * (Xb_hi - xs_) / D
            qy_lo = 1000.0 * (Yb_lo - ys_) / D
            qy_hi = 1000.0 * (Yb_hi - ys_) / D
            mx = ndtr((qx_hi - tx[r, c]) / sx_) - ndtr((qx_lo - tx[r, c]) / sx_)
            my = ndtr((qy_hi - ty[r, c]) / sy_) - ndtr((qy_lo - ty[r, c]) / sy_)
            mass = mx * my
            F += w * mass
            on += w * mass.sum()
            # outer rectangle mass
            qx_o0 = 1000.0 * ((ORIGIN - PITCH/2) - xs_) / D
            qx_o1 = 1000.0 * ((ORIGIN + N*PITCH - PITCH/2) - xs_) / D
            qy_o0 = 1000.0 * ((ORIGIN - PITCH/2) - ys_) / D
            qy_o1 = 1000.0 * ((ORIGIN + N*PITCH - PITCH/2) - ys_) / D
            mon = ((ndtr((qx_o1 - tx[r,c])/sx_) - ndtr((qx_o0 - tx[r,c])/sx_)) *
                   (ndtr((qy_o1 - ty[r,c])/sy_) - ndtr((qy_o0 - ty[r,c])/sy_)))
            out += w * (1 - mon)
    return F, on, out

def centroid(F):
    tot = F.sum()
    xb = (F * cc[None, :]).sum() / tot
    yb = (F * rc[:, None]).sum() / tot
    return xb, yb, tot

# ---- validate at D=25 against return-025 ----
for pkg, Dtest in [("return-025", 25), ("return-100", 100)]:
    F, on, out = form_map(Dtest)
    obs = norm_frame(pkg, "screen-full", dark, open_)
    diff = F - obs
    print("="*100)
    print(f"[{pkg}] D={Dtest}  pred sum={F.sum():.4f} obs sum={obs.sum():.4f} "
          f"on={on:.4f} out={out:.4f} sourceT={T.sum():.4f} recv_frac={on/T.sum():.5f}")
    print(f"  cell diff pred-obs: max abs {np.abs(diff).max():.6f}  rms {np.sqrt((diff**2).mean()):.6f}")
    # compare rounded-code prediction vs observed raw codes
    pred_code = np.rint(D0 + SPAN * F)
    obs_code = raw(pkg, "screen-full")
    print(f"  code diff: max {np.abs(pred_code-obs_code).max():.0f} ADU, "
          f"exact-match cells {int((pred_code==obs_code).sum())}/441")
    # A/B flashes
    FA, onA, outA = form_map(Dtest, cell_mask=MA)
    FB, onB, outB = form_map(Dtest, cell_mask=MB)
    obsA = norm_frame(pkg, "screen-a", dark, open_)
    obsB = norm_frame(pkg, "screen-b", dark, open_)
    dA = FA - obsA; dB = FB - obsB
    print(f"  screen-a: pred sum {FA.sum():.4f} obs {obsA.sum():.4f} maxdiff {np.abs(dA).max():.6f} "
          f"code maxdiff {np.abs(np.rint(D0+SPAN*FA)-raw(pkg,'screen-a')).max():.0f}")
    print(f"  screen-b: pred sum {FB.sum():.4f} obs {obsB.sum():.4f} maxdiff {np.abs(dB).max():.6f} "
          f"code maxdiff {np.abs(np.rint(D0+SPAN*FB)-raw(pkg,'screen-b')).max():.0f}")
    xA, yA, sA = centroid(FA); xB, yB, sB = centroid(FB)
    oxA, oyA, _ = centroid(obsA); oxB, oyB, _ = centroid(obsB)
    print(f"  PRED A centroid mm=({xA:+.4f},{yA:+.4f}) B=({xB:+.4f},{yB:+.4f}) d={np.hypot(xA-xB,yA-yB):.4f}")
    print(f"  OBS  A centroid mm=({oxA:+.4f},{oyA:+.4f}) B=({oxB:+.4f},{oyB:+.4f}) d={np.hypot(oxA-oxB,oyA-oyB):.4f}")
    # continuous model centroid (power-weighted mean landing position)
    def cont_centroid(mask):
        W = np.where(mask, T, 0.0)
        xm = (W * (Xs + Dtest*thx/1000.0)).sum()/W.sum()
        ym = (W * (Ys + Dtest*thy/1000.0)).sum()/W.sum()
        return xm, ym
    cA = cont_centroid(MA); cB = cont_centroid(MB)
    print(f"  CONT A=({cA[0]:+.4f},{cA[1]:+.4f}) B=({cB[0]:+.4f},{cB[1]:+.4f}) d={np.hypot(cA[0]-cB[0],cA[1]-cB[1]):.4f}")

# save recovered parameters for the search step
np.savez(OUT / "params.npz", T=T, thx=thx, thy=thy, cx=cx, cy=cy, sx=sx, sy=sy)
print("saved params")
