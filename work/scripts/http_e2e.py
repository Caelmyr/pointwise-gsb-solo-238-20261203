#!/usr/bin/env python3
"""HTTP end-to-end against the running KnifeField service on :23843.
Mirrors the documented native upload / results / Save / reopen flow and the
new screen-receipt endpoint."""
import json
import uuid
import urllib.request
import urllib.error
from pathlib import Path

BASE = "http://127.0.0.1:23843"
IN = Path("/workspace/data/finite-screen-inputs")
OUT = Path("/workspace/work/out")

def call(method, path, payload=None, raw=None, ctype=None):
    url = BASE + path
    headers = {}
    data = None
    if raw is not None:
        data = raw
        headers["Content-Type"] = ctype or "application/octet-stream"
    elif payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = resp.read()
            return resp.status, json.loads(body.decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try: return e.code, json.loads(body)
        except Exception: return e.code, {"raw": body}

def multipart(path, file_path, field="file"):
    boundary = "----knife" + uuid.uuid4().hex
    content = Path(file_path).read_bytes()
    name = Path(file_path).name
    parts = []
    parts.append(f"--{boundary}\r\n".encode())
    parts.append(f'Content-Disposition: form-data; name="{field}"; filename="{name}"\r\n'.encode())
    parts.append(b"Content-Type: application/zip\r\n\r\n")
    parts.append(content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    raw = b"".join(parts)
    return call("POST", path, raw=raw, ctype=f"multipart/form-data; boundary={boundary}")

results = {}
# 1. upload captures
caps = {}
for key, fname in [("source","source.zip"), ("r025","return-025.zip"), ("r100","return-100.zip"),
                   ("shift","return-025-shift.zip"), ("masked","return-025-masked.zip")]:
    status, resp = multipart("/api/captures", IN / fname)
    cid = resp.get("capture",{}).get("id") or resp.get("id")
    caps[key] = cid
    print(f"upload {fname:24s} -> HTTP {status} id={cid} new={resp.get('new')}")
    results["upload_"+key] = {"status": status, "id": cid, "title": resp.get("capture",{}).get("title")}

# 2. create D=25 sheet (demonstration)
status, rec25 = call("POST", "/api/results", {
    "capture_id": caps["source"], "operation": "screen-placement",
    "options": {"adopted_distance_mm": 25, "adopted_use": "demonstration", "cell_tolerance_i0": 0.002}})
id25 = rec25["id"]
print("\nD25 sheet preview:", status, id25, "status=", rec25.get("status"))
sheet25 = rec25["result"]["summary"]["sheet"]
print(" adopted:", json.dumps(sheet25["adopted"], ensure_ascii=False)[:600])

# 3. Save D=25
status, saved25 = call("POST", f"/api/results/{id25}/save", {
    "label": "有限屏摆位单 D=25mm · 展演用途（return-025 回执逐格通过）",
    "notes": "同屏距25mm：屏上接收92.29%原透过光(≥90达标)，落出屏边7.71%另记；A心(-0.1100,-0.0025) B心(0.1100,0.0025)，心距0.2201mm<0.24，定位用途差0.0199mm。预测与return-025实屏逐格max|Δ|≈2e-5 I0。"})
print("save D25:", status, saved25.get("status"), saved25.get("label"))
results["saved_d25"] = {"id": id25, "status": status, "label": saved25.get("label")}

# 4. receipts on D25 sheet
for key, target_key, dist in [("receipt_r025","r025",25), ("receipt_shift","shift",25),
                              ("receipt_masked","masked",25)]:
    status, rcpt = call("POST", f"/api/results/{id25}/screen-receipt",
                        {"target_capture_id": caps[target_key], "actual_distance_mm": dist})
    (OUT / f"api-{key}.json").write_text(json.dumps(rcpt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{key}: HTTP {status} status={rcpt.get('confirmation_status')} pass={rcpt.get('overall_cell_receipt_pass')}")
    for fk in ["full","marker_a","marker_b"]:
        c = rcpt.get(fk,{})
        print(f"   {fk:9s} checked={c.get('cells_checked')} pending={c.get('cells_pending_unknown')} "
              f"max={c.get('max_abs_difference_i0')} over={c.get('cells_over_tolerance')} pass={c.get('passes_cell_tolerance')}")
    print("   centroids:", json.dumps(rcpt.get("centroids",{}).get("observed_distance_mm")),
          "obs ok:", rcpt.get("centroids",{}).get("observed_positioning_ok"))
    results[key] = {"status": status, "confirmation": rcpt.get("confirmation_status"),
                    "overall_pass": rcpt.get("overall_cell_receipt_pass")}

# 5. D=100 positioning alternative sheet + save + receipt
status, rec100 = call("POST", "/api/results", {
    "capture_id": caps["source"], "operation": "screen-placement",
    "options": {"adopted_distance_mm": 100, "adopted_use": "positioning", "cell_tolerance_i0": 0.002}})
id100 = rec100["id"]
sheet100 = rec100["result"]["summary"]["sheet"]
print("\nD100 sheet:", id100, json.dumps(sheet100["adopted"], ensure_ascii=False)[:400])
status, saved100 = call("POST", f"/api/results/{id100}/save", {
    "label": "有限屏摆位单 D=100mm · 定位测试备选（return-100 回执逐格通过）",
    "notes": "D=100mm：A/B实测心距0.2478mm≥0.24定位达标；但全图仅接收72.27%原透过光，低于展演90%门槛17.73个百分点。全轨搜索：展演可行5–33mm，定位可行52–125mm，无共同档。"})
print("save D100:", status, saved100.get("status"))
results["saved_d100"] = {"id": id100, "status": status, "label": saved100.get("label")}
status, rcpt100 = call("POST", f"/api/results/{id100}/screen-receipt",
                        {"target_capture_id": caps["r100"], "actual_distance_mm": 100})
(OUT / "api-receipt-r100.json").write_text(json.dumps(rcpt100, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"receipt r100: HTTP {status} {rcpt100.get('confirmation_status')} pass={rcpt100.get('overall_cell_receipt_pass')} "
      f"full max={rcpt100['full']['max_abs_difference_i0']} obs d={rcpt100['centroids']['observed_distance_mm']}")
results["receipt_r100"] = {"status": status, "confirmation": rcpt100.get("confirmation_status"),
                           "overall_pass": rcpt100.get("overall_cell_receipt_pass")}

# 6. reopen via GET and library catalog
status, reopened = call("GET", f"/api/results/{id25}")
print("\nreopen D25 GET:", status, "operation=", reopened.get("operation"),
      "has sheet=", bool(reopened.get("result",{}).get("summary",{}).get("sheet")))
status, lib = call("GET", "/api/library")
saved_ops = [(r["id"], r["operation"], r["label"], r["status"]) for r in lib.get("saved",[]) if r["operation"]=="screen-placement"]
print("library saved screen sheets:", json.dumps(saved_ops, ensure_ascii=False, indent=1))
print("captures in library:", len(lib.get("captures",[])))
(OUT / "api-e2e-summary.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nDONE")
