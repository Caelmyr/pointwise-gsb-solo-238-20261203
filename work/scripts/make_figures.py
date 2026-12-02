#!/usr/bin/env python3
"""Render evidence figures with PIL (no matplotlib):
1. 3x3 predicted/observed/difference maps for the D=25 return-025 receipt.
2. Rail tradeoff curves (light fraction + A/B centroid distance) over 5..500.
3. Shift-control rejection panel."""
import csv
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path("/workspace/work/out")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def font(sz, bold=False):
    try: return ImageFont.truetype(FONT_B if bold else FONT, sz)
    except Exception: return ImageFont.load_default()

VIRIDIS = [(68,1,84),(72,40,120),(62,73,137),(49,104,142),(38,130,142),(31,158,137),
           (53,183,121),(110,206,88),(181,222,43),(253,231,37)]
def viridis(t):
    t = max(0.0, min(1.0, t)) * (len(VIRIDIS)-1)
    i = min(int(t), len(VIRIDIS)-2); f = t-i
    a, b = VIRIDIS[i], VIRIDIS[i+1]
    return tuple(int(a[k]+(b[k]-a[k])*f) for k in range(3))
def diverge(v, vmax):
    t = max(-1.0, min(1.0, v/max(vmax,1e-12)))
    if t >= 0:  # white -> red
        return (int(245 + (200-245)*t), int(245 + (60-245)*t), int(245 + (60-245)*t))
    t = -t
    return (int(245 + (50-245)*t), int(245 + (110-245)*t), int(245 + (210-245)*t))

def heat_panel(grid, vmin, vmax, cell=26, diverging=False, pending=None):
    n = len(grid); m = len(grid[0])
    pad_l, pad_t, pad_r, pad_b = 34, 26, 10, 24
    W = pad_l + m*cell + pad_r; H = pad_t + n*cell + pad_b
    im = Image.new("RGB", (W, H), (16,19,29)); dr = ImageDraw.Draw(im)
    for r in range(n):
        for c in range(m):
            v = grid[r][c]
            x0 = pad_l + c*cell; y0 = pad_t + r*cell
            if v is None or (pending and (r,c) in pending):
                col = (58,63,82)
            elif diverging:
                col = diverge(v, max(abs(vmin),abs(vmax)))
            else:
                col = viridis((v-vmin)/max(vmax-vmin,1e-12))
            dr.rectangle([x0+1,y0+1,x0+cell-1,y0+cell-1], fill=col)
    f9 = font(9); f10 = font(10, True)
    for i in range(0, n, 5):
        dr.text((pad_l + i*cell + cell//2 - 4, pad_t + n*cell + 6), str(i), fill=(137,150,175), font=f9)
        dr.text((6, pad_t + i*cell + cell//2 - 6), str(i), fill=(137,150,175), font=f9)
    dr.text((pad_l, 6), "col", fill=(137,150,175), font=f9)
    dr.text((6, pad_t - 16), "row", fill=(137,150,175), font=f9)
    return im

def label_strip(draw, xy, text, f, fill=(237,240,247)):
    draw.text(xy, text, font=f, fill=fill)

# ---------- Figure 1: D=25 receipt maps ----------
rcpt = json.loads((OUT/"api-receipt_r025.json").read_text())
frames = [("Full screen-full", rcpt["full"]), ("Marker A screen-a", rcpt["marker_a"]),
          ("Marker B screen-b", rcpt["marker_b"])]
cell = 24
panels = {}
col_titles = ["Saved prediction E/I0", "Independent real photo (normalized)", "Difference pred−obs"]
row_labels = []
pw = ph = None
for ri,(name,cmp) in enumerate(frames):
    pg = cmp["predicted_grid"]; og = cmp["observed_grid"]; dg = cmp["difference_grid"]
    vmax = max(max(max(r) for r in pg), max(v for row in og for v in row if v is not None))
    p_pred = heat_panel(pg, 0, vmax, cell=cell)
    p_obs = heat_panel(og, 0, vmax, cell=cell)
    p_diff = heat_panel(dg, -0.002, 0.002, cell=cell, diverging=True)
    panels[ri] = (p_pred, p_obs, p_diff)
    pw, ph = p_pred.size
margin_l = 150; margin_t = 104; gap = 18; title_h = 26
W = margin_l + 3*pw + 2*gap + 20
H = margin_t + 3*(ph+title_h) + 2*gap + 40
fig = Image.new("RGB", (W,H), (16,19,29)); dr = ImageDraw.Draw(fig)
fT = font(20, True); fH = font(13, True); fS = font(11)
dr.text((20, 14), "KnifeField finite-screen receipt — adopted D = 25 mm vs independent return-025 original",
        font=fT, fill=(237,240,247))
dr.text((20, 40), "Model: measured two-axis deflections + calibrated Gaussian widths (σ=0.59999 mrad) + source-square footprint; exact 21×21 cell integration; tolerance 0.002 I0/cell.  Max |Δ| = 2.0e-5 I0 (≈1 ADU).",
        font=fS, fill=(187,198,218))
for ci, t in enumerate(col_titles):
    x = margin_l + ci*(pw+gap)
    dr.text((x, margin_t-30), t, font=fH, fill=(144,215,207))
for ri,(name,cmp) in enumerate(frames):
    y = margin_t + ri*(ph+title_h+gap)
    dr.text((16, y+ph//2-26), name, font=fH, fill=(255,200,146))
    dr.text((16, y+ph//2-6), f"max|Δ|={cmp['max_abs_difference_i0']}", font=fS, fill=(187,198,218))
    dr.text((16, y+ph//2+12), f"pass={cmp['passes_cell_tolerance']}", font=fS,
            fill=(191,240,232) if cmp['passes_cell_tolerance'] else (255,200,203))
    for ci in range(3):
        fig.paste(panels[ri][ci], (margin_l + ci*(pw+gap), y+title_h))
# diff color legend note
dr.text((margin_l, H-26), "Difference scale fixed at ±0.002 I0 (the acceptance tolerance); actual residuals are ~100× smaller and render as faint cells.",
        font=fS, fill=(137,150,175))
fig.save(OUT/"figure-maps-d25.png")
print("saved figure-maps-d25.png", fig.size)

# ---------- Figure 2: rail tradeoff ----------
rows = list(csv.DictReader((OUT/"rail-ledger.csv").open()))
D = [int(r["distance_mm"]) for r in rows]
recv = [float(r["received_fraction"]) for r in rows]
dab = [float(r["centroid_distance_mm"]) for r in rows]
by_d = {int(r["distance_mm"]): r for r in rows}
W2, H2 = 1180, 880
fig2 = Image.new("RGB",(W2,H2),(16,19,29)); dr = ImageDraw.Draw(fig2)
fT2 = font(22,True); fA = font(13,True); fL = font(11); fLb = font(11,True)
dr.text((30,18),"Rail placement trade-off — every integer stop 5…500 mm (same screen, same model)",font=fT2,fill=(237,240,247))

def plot_box(x0,y0,x1,y1, ymin,ymax, ylabel, threshold, thresh_label, feasible_lo, feasible_hi, feasible_color):
    dr.rectangle([x0,y0,x1,y1], fill=(20,24,36), outline=(52,60,83))
    def X(d): return x0 + (d-5)/(500-5)*(x1-x0)
    def Y(v): return y1 - (v-ymin)/(ymax-ymin)*(y1-y0)
    if feasible_lo is not None:
        dr.rectangle([X(feasible_lo), y0, X(feasible_hi), y1], fill=feasible_color)
    for i in range(6):
        v = ymin + (ymax-ymin)*i/5; y = Y(v)
        dr.line([x0,y,x1,y], fill=(38,44,62), width=1)
        dr.text((x0-52,y-7), f"{v:.2f}", font=fL, fill=(137,150,175))
    for d in [5,50,100,150,200,300,400,500]:
        x = X(d); dr.line([x,y1,x,y1+4], fill=(137,150,175))
        dr.text((x-12,y1+7), str(d), font=fL, fill=(137,150,175))
    dr.line([x0,y1,x1,y1], fill=(82,94,122), width=2)
    dr.line([x0,y0,x0,y1], fill=(82,94,122), width=2)
    yt = Y(threshold)
    for xx in range(x0,x1,8): dr.line([xx,yt,xx+4,yt], fill=(255,209,102), width=2)
    dr.text((x1-268, yt-18), thresh_label, font=fLb, fill=(255,209,102))
    dr.text((x0+8,y0+6), ylabel, font=fA, fill=(187,198,218))
    dr.text(((x0+x1)//2-110,y1+26), "Screen distance D (mm, integer lock stops)", font=fA, fill=(187,198,218))
    return X,Y

def draw_curve_clipped(x0,y0,x1,y1, X,Y, values, color, width=3):
    overlay = Image.new("RGBA",(x1-x0,y1-y0),(0,0,0,0))
    od = ImageDraw.Draw(overlay)
    pts = [(X(d)-x0, Y(v)-y0) for d,v in zip(D,values)]
    od.line(pts, fill=color+(255,), width=width, joint="curve")
    fig2.paste(overlay,(x0,y0),overlay)

def marker(X,Y,d,v,color,r=5):
    px,py = X(d),Y(v)
    dr.ellipse([px-r,py-r,px+r,py+r], fill=color, outline=(16,19,29), width=1)
    return px,py

def label_at(px,py,text,color,dx=10,dy=-14,anchor=None):
    dr.text((px+dx,py+dy), text, font=fLb, fill=color)

# Top plot: light fraction
x0,y0,x1,y1 = 90, 70, 1130, 360
X,Y = plot_box(x0,y0,x1,y1, 0.6, 1.0, "Received fraction of source transmitted light",
               0.90, "Demo requirement ≥ 0.90 (bright)", 5, 33, (34,86,80))
draw_curve_clipped(x0,y0,x1,y1,X,Y,recv,(144,215,207),3)
for d,col in [(25,(255,200,146)),(33,(255,209,102)),(100,(255,200,146))]:
    v = float(by_d[d]["received_fraction"]); px,py = marker(X,Y,d,v,col)
    if d==25: label_at(px,py,"D=25 adopted sheet · demo pass 0.923",col,dx=12,dy=-30)
    elif d==33: label_at(px,py,"D=33 last demo stop (0.901)",col,dx=12,dy=10)
    else: label_at(px,py,"D=100 (0.723)",col,dx=12,dy=-8)
dr.text((x0+10,y1+52), "Green shade = demo-feasible stops D 5–33 mm (29 stops). The real return-025 photo at D=25 measures 0.9229 received.",
        font=fL, fill=(191,240,232))

# Bottom plot: centroid distance
x0b,y0b,x1b,y1b = 90, 480, 1130, 770
X2,Y2 = plot_box(x0b,y0b,x1b,y1b, 0.18, 0.30, "A/B screen-spot light-centroid distance (mm)",
               0.24, "Positioning requirement ≥ 0.24 mm", 52, 125, (58,46,86))
draw_curve_clipped(x0b,y0b,x1b,y1b,X2,Y2,dab,(255,170,120),3)
for d,col in [(25,(255,120,120)),(52,(255,209,102)),(100,(191,240,232)),(125,(255,209,102))]:
    v = float(by_d[d]["centroid_distance_mm"]); px,py = marker(X2,Y2,d,v,col)
    if d==25: label_at(px,py,"D=25: d=0.220 <0.24 fails",col,dx=12,dy=12)
    elif d==52: label_at(px,py,"D=52 first position stop (0.240)",col,dx=10,dy=-32)
    elif d==100: label_at(px,py,"D=100 verified return-100 photo (0.248)",col,dx=12,dy=-30)
    else: label_at(px,py,"D=125 last position stop",col,dx=10,dy=12)
dr.text((x0b+10,y1b+52), "Purple shade = positioning-feasible stops D 52–125 mm (74 stops). No integer stop satisfies both uses: demo window ends at 33, positioning starts at 52 (gap 34–51).",
        font=fL, fill=(220,210,250))
fig2.save(OUT/"figure-rail-tradeoff.png")
print("saved figure-rail-tradeoff.png", fig2.size)

# ---------- Figure 3: shift control ----------
sh = json.loads((OUT/"api-receipt_shift.json").read_text())
sp = heat_panel(sh["full"]["observed_grid"], 0, 0.562, cell=26)
sd = heat_panel(sh["full"]["difference_grid"], -0.4, 0.4, cell=26, diverging=True)
W3 = sp.size[0]+sd.size[0]+60; H3 = sp.size[1]+90
fig3 = Image.new("RGB",(W3,H3),(16,19,29)); d3 = ImageDraw.Draw(fig3)
d3.text((20,14),"Misregistration control: return-025-shift is the correct map rolled +3 columns (+0.06 mm)",font=font(17,True),fill=(237,240,247))
d3.text((20,38),f"Receipt against the D=25 saved sheet: {sh['full']['cells_over_tolerance']} full cells over 0.002 I0; max|Δ|={sh['full']['max_abs_difference_i0']}; total sum identical — rejected cell-by-cell.",
        font=font(12),fill=(255,200,203))
d3.text((20,64),"Shifted observed full map",font=font(13,True),fill=(144,215,207))
d3.text((sp.size[0]+40,64),"Difference vs saved D=25 prediction (±0.4 I0)",font=font(13,True),fill=(144,215,207))
fig3.paste(sp,(20,84)); fig3.paste(sd,(sp.size[0]+40,84))
fig3.save(OUT/"figure-shift-control.png")
print("saved figure-shift-control.png", fig3.size)
