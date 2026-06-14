"""End-to-end HTTP test against a running backend.

Usage: backend/.venv/Scripts/python.exe backend/_httptest.py [base_url]
"""
from __future__ import annotations
import io
import json
import sys
from pathlib import Path

import numpy as np
import cv2
import trimesh
import urllib.request
import urllib.error
from urllib.parse import urlencode

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766"


def step(name):
    print(f"  • {name} ... ", end="", flush=True)


def ok():
    print("ok")


def post_multipart(path, fields=None, files=None):
    """Minimal multipart/form-data POST without external deps."""
    fields = fields or {}
    files = files or {}
    boundary = "----IDAITest" + str(np.random.randint(10**9))
    parts = []
    for k, v in fields.items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        parts.append(str(v).encode())
        parts.append(b"\r\n")
    for k, (filename, data, mime) in files.items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(
            f'Content-Disposition: form-data; name="{k}"; filename="{filename}"\r\n'.encode()
        )
        parts.append(f"Content-Type: {mime}\r\n\r\n".encode())
        parts.append(data)
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        BASE + path,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read(), r.headers.get("Content-Type", "")


def post_json(path, body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read(), r.headers.get("Content-Type", "")


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return r.status, r.read(), r.headers.get("Content-Type", "")


print("[/api/health]")
step("GET /api/health")
status, body, _ = get("/api/health")
assert status == 200 and json.loads(body) == {"ok": True}
ok()


print("[/api/vectorize]")
step("synthesize PNG and POST /api/vectorize (auto)")
img = np.full((200, 200, 3), 240, dtype=np.uint8)
cv2.rectangle(img, (30, 30), (90, 90), (40, 40, 40), -1)
cv2.circle(img, (140, 70), 30, (200, 50, 50), -1)
ok2, buf = cv2.imencode(".png", img)
assert ok2
status, body, ct = post_multipart(
    "/api/vectorize",
    fields={"mode": "auto", "colors": "4", "simplify": "0.005", "min_area": "20"},
    files={"file": ("test.png", buf.tobytes(), "image/png")},
)
assert status == 200
assert ct.startswith("image/svg+xml")
assert b"<svg" in body and b"<path" in body
ok()


print("[/api/cad/upload + edit + mate + combine]")
step("create + upload body STL")
body_mesh = trimesh.creation.box(extents=(40, 20, 30))
status, resp, _ = post_multipart(
    "/api/cad/upload",
    fields={"name": "body"},
    files={"file": ("body.stl", body_mesh.export(file_type="stl"), "model/stl")},
)
assert status == 200
body_info = json.loads(resp)
body_id = body_info["id"]
assert body_info["kind"] == "mesh"
ok()

step("create + upload dial STL")
dial_mesh = trimesh.creation.box(extents=(12, 6, 12))
status, resp, _ = post_multipart(
    "/api/cad/upload",
    fields={"name": "dial"},
    files={"file": ("dial.stl", dial_mesh.export(file_type="stl"), "model/stl")},
)
dial_info = json.loads(resp)
dial_id = dial_info["id"]
ok()

step("GET /api/cad/parts (should list 2)")
status, resp, _ = get("/api/cad/parts")
parts_listed = json.loads(resp)
assert len(parts_listed) >= 2
ok()

step("POST /api/cad/edit: set color + density on dial")
status, resp, _ = post_json("/api/cad/edit", {
    "part_id": dial_id,
    "ops": [
        {"op": "set_color", "value": "#cc3333"},
        {"op": "set_density", "value": 1.05},
    ],
})
assert status == 200
edited = json.loads(resp)
assert edited["properties"]["color"] == "#cc3333"
assert abs(edited["properties"]["density_g_cm3"] - 1.05) < 1e-9
ok()

step("POST /api/cad/mate: dial.bottom -> body.top, gap 1, align x+z")
status, resp, _ = post_json("/api/cad/mate", {
    "part_ids": {"body": body_id, "dial": dial_id},
    "mates": [{
        "target": "dial",
        "reference": "body",
        "target_face": "bottom",
        "reference_face": "top",
        "gap": 1.0,
        "align_axes": ["x", "z"],
    }],
})
assert status == 200
mate_resp = json.loads(resp)
dial_bounds = mate_resp["parts"]["dial"]["bounds"]
# dial bottom should be at y=11 (body top y=10 + gap 1)
assert abs(dial_bounds["min"][1] - 11.0) < 1e-3, f"y_min={dial_bounds['min'][1]}"
assert mate_resp["interference"] == []
ok()

step("POST /api/cad/combine -> STL")
status, resp, _ = post_json("/api/cad/combine", {
    "part_ids": [body_id, dial_id],
    "name": "test_assembly",
    "format": "stl",
})
assert status == 200
combined = json.loads(resp)
download_url = combined["download_url"]
ok()

step(f"GET {download_url}")
status, raw, ct = get(download_url)
assert status == 200
# trimesh STL header is 80 bytes; binary STL or ASCII both valid
assert len(raw) > 100, f"download too small: {len(raw)} bytes"
ok()

step("verify downloaded STL parses")
loaded = trimesh.load(io.BytesIO(raw), file_type="stl")
assert len(loaded.vertices) >= 16  # body 8 + dial 8
ok()


print("[/api/cad/delete]")
step("DELETE both parts")
for pid in (body_id, dial_id, combined["id"]):
    req = urllib.request.Request(BASE + f"/api/cad/parts/{pid}", method="DELETE")
    urllib.request.urlopen(req, timeout=10).read()
ok()


print()
print("ALL HTTP TESTS PASSED")
