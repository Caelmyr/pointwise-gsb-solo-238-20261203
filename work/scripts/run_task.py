#!/usr/bin/env python3
"""End-to-end driver for the finite-screen placement task using the shipped
knifefield package code (not a separate model). Loads the native ZIPs, runs the
screen-placement operation for the adopted stop(s), verifies receipts against
every independent real-screen package, and writes the placement sheet + report.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "/workspace")
from knifefield.native import parse_capture
from knifefield import operations, screen_placement as sp

IN = Path("/workspace/data/finite-screen-inputs")
OUT = Path("/workspace/work/out")
OUT.mkdir(parents=True, exist_ok=True)

def load_zip(name):
    return parse_capture((IN / name).read_bytes())

source = load_zip("source.zip")
print("source loaded:", source.title, source.revision, source.shape, source.spacing_mm, source.origin_mm)

def run_sheet(distance, use="demonstration"):
    options = {"adopted_distance_mm": distance, "adopted_use": use}
    analysis = operations.measure("screen-placement", source, options)
    sheet = analysis.summary["sheet"]
    return analysis, sheet

analysis25, sheet25 = run_sheet(25)
analysis100, sheet100 = run_sheet(100)

search = sheet25["rail_search"]
ledger = sheet25["rail_ledger"]
print("\n=== SEARCH SUMMARY ===")
print("stops evaluated:", search["stops_evaluated"])
print("demo feasible range:", search["demo_feasible_range_mm"], "count", len(search["demo_feasible_stops_mm"]))
print("positioning feasible range:", search["positioning_feasible_range_mm"], "count", len(search["positioning_feasible_stops_mm"]))
print("both feasible:", search["both_feasible_range_mm"], "count", len(search["both_feasible_stops_mm"]))

# Key stops around the thresholds
print("\nledger near brightness boundary (received fraction):")
for row in ledger:
    if 20 <= row["distance_mm"] <= 40 and (row["distance_mm"] % 1 == 0):
        print(f"  D={row['distance_mm']:3d} recv={row['received_fraction']:.4f} "
              f"lost={row['lost_fraction_outside_screen']:.4f} dAB={row['centroid_distance_mm']:.4f} "
              f"demo={row['demo_brightness_ok']} pos={row['positioning_centroid_ok']} both={row['both_uses_ok']}")
print("ledger near centroid boundary:")
for row in ledger:
    if 40 <= row["distance_mm"] <= 70:
        print(f"  D={row['distance_mm']:3d} recv={row['received_fraction']:.4f} "
              f"dAB={row['centroid_distance_mm']:.4f} demo={row['demo_brightness_ok']} pos={row['positioning_centroid_ok']}")
# first positioning-ok stop and last demo-ok stop
print("last demo-ok D:", search["demo_feasible_stops_mm"][-1])
print("first pos-ok D:", search["positioning_feasible_stops_mm"][0])
print("D=25 row:", next(r for r in ledger if r["distance_mm"] == 25))
print("D=100 row:", next(r for r in ledger if r["distance_mm"] == 100))
print("D=50 row:", next(r for r in ledger if r["distance_mm"] == 50))

print("\n=== ADOPTED D=25 SHEET ===")
print(json.dumps(sheet25["adopted"], ensure_ascii=False, indent=2))
print("source params:", sheet25["source_parameters"])

# ---- receipts against all receiver packages with the D=25 sheet ----
receipts = {}
for pkg, dist in [("return-025.zip", 25), ("return-025-shift.zip", 25),
                  ("return-025-masked.zip", 25), ("return-100.zip", 100)]:
    cap = load_zip(pkg)
    if pkg == "return-100.zip":
        analysis = analysis100
    else:
        analysis = analysis25
    rcpt = sp.verify_receipt(analysis, cap, {"actual_distance_mm": dist})
    receipts[pkg] = rcpt
    print("\n=== RECEIPT", pkg, "against D", rcpt["adopted_distance_mm"], "sheet ===")
    print(" grid compatible:", rcpt["target_capture"]["grid_compatible_with_work_card"],
          " distance match:", rcpt["distance_matches_sheet"], " hint:", rcpt["declared_actual_distance_mm"])
    for key in ["full", "marker_a", "marker_b"]:
        c = rcpt[key]
        print(f"  {key:9s} checked={c['cells_checked']:3d} pending={c['cells_pending_unknown']} "
              f"max|d|={c['max_abs_difference_i0']} rms={c['rms_difference_i0']} "
              f"over_tol={c['cells_over_tolerance']} pass={c['passes_cell_tolerance']}")
        if c["failures"][:5]:
            for f in c["failures"][:5]:
                print("    FAIL", f)
    print("  centroids:", json.dumps(rcpt["centroids"], ensure_ascii=False))
    print("  light:", json.dumps(rcpt["light_accounting"], ensure_ascii=False))
    print("  overall_pass:", rcpt["overall_cell_receipt_pass"])

# ---- save artifacts ----
(OUT / "placement-sheet-d25.json").write_text(json.dumps(sheet25, ensure_ascii=False, indent=2), encoding="utf-8")
(OUT / "placement-sheet-d100.json").write_text(json.dumps(sheet100, ensure_ascii=False, indent=2), encoding="utf-8")
(OUT / "receipts.json").write_text(json.dumps(receipts, ensure_ascii=False, indent=2), encoding="utf-8")
# predicted maps CSV
for name, analysis in [("d25", analysis25), ("d100", analysis100)]:
    for layer_id, fname in [("screen-illuminance", f"pred-full-{name}.csv"),
                            ("screen-marker-a", f"pred-a-{name}.csv"),
                            ("screen-marker-b", f"pred-b-{name}.csv")]:
        arr = analysis.layer(layer_id).values
        np.savetxt(OUT / fname, arr, delimiter=",", fmt="%.8f")
# ledger CSV
import csv
with (OUT / "rail-ledger.csv").open("w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(ledger[0].keys()))
    w.writeheader(); w.writerows(ledger)
# pack the analysis to confirm pack/unpack works
packed = analysis25.pack()
from knifefield.layers import unpack_analysis
restored = unpack_analysis(packed)
assert restored.layer("screen-illuminance").values.shape == (21, 21)
print("\nanalysis pack/unpack OK, pack bytes:", len(packed))
print("ARTIFACTS WRITTEN to", OUT)
