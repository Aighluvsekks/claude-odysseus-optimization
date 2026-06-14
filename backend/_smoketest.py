"""Smoke test: imports every new module and runs the core operations on
synthetic data. Exits non-zero on first failure. Run with the venv:

    backend/.venv/Scripts/python.exe backend/_smoketest.py
"""
from __future__ import annotations
import io
import sys
from pathlib import Path

# allow `python backend/_smoketest.py` from repo root
sys.path.insert(0, str(Path(__file__).resolve().parent))


def step(name):
    print(f"  • {name} ... ", end="", flush=True)


def ok():
    print("ok")


# ---------- 1. imports ----------
print("[imports]")
step("vectorize, cad_io, cad_assembly, ai_planner, main")
import vectorize
import cad_io
import cad_assembly
import ai_planner
import main  # ensures FastAPI app builds without exceptions
ok()


# ---------- 2. vectorize ----------
print("[vectorize]")
import numpy as np
import cv2

step("synthesize a 256×256 PNG with shapes")
img = np.full((256, 256, 3), 250, dtype=np.uint8)
cv2.rectangle(img, (40, 40), (120, 120), (30, 30, 30), thickness=-1)
cv2.circle(img, (180, 90), 35, (30, 30, 200), thickness=-1)
cv2.rectangle(img, (60, 160), (200, 220), (60, 180, 60), thickness=-1)
ok_img, buf = cv2.imencode(".png", img)
assert ok_img
png_bytes = buf.tobytes()
ok()

step("vectorize_line_art")
svg_line = vectorize.vectorize_line_art(png_bytes)
assert svg_line.startswith("<?xml")
assert "<svg" in svg_line
assert "<path" in svg_line
ok()

step("vectorize_color (4 colors)")
svg_color = vectorize.vectorize_color(png_bytes, colors=4)
assert "<path" in svg_color
ok()

step("vectorize_auto")
svg_auto = vectorize.vectorize_auto(png_bytes, mode="auto")
assert "<svg" in svg_auto
ok()


# ---------- 3. cad: build two STL meshes in memory and round-trip ----------
print("[cad_io]")
import trimesh

step("create two trimesh boxes (body 40×20×30, dial 12×6×12)")
body = trimesh.creation.box(extents=(40, 20, 30))
dial = trimesh.creation.box(extents=(12, 6, 12))
ok()

import tempfile, os

def to_stl_bytes(m):
    return m.export(file_type="stl")

step("load_part_bytes for both")
body_part = cad_io.load_part_bytes(to_stl_bytes(body), "body.stl", name="body")
dial_part = cad_io.load_part_bytes(to_stl_bytes(dial), "dial.stl", name="dial")
assert body_part.kind == "mesh"
assert dial_part.size().tolist() == [12.0, 6.0, 12.0]
ok()


# ---------- 4. assembly ops ----------
print("[cad_assembly]")
step("edit_properties: translate dial up 5mm + set color")
cad_assembly.edit_properties(dial_part, [
    {"op": "translate", "dx": 0, "dy": 5, "dz": 0},
    {"op": "set_color", "value": "#cc3333"},
])
mn, mx = dial_part.bounds()
# dial was centered at origin, after +5mm dy: y bounds = -3+5 .. 3+5 = 2 .. 8
assert abs(mn[1] - 2.0) < 1e-6, f"y min after translate: {mn[1]}"
assert abs(mx[1] - 8.0) < 1e-6, f"y max after translate: {mx[1]}"
assert dial_part.properties["color"] == "#cc3333"
ok()

step("face_point sanity check")
top_of_body = cad_assembly.face_point(body_part, "top")
# body box extents 40×20×30 centered at origin -> top face center at (0, 10, 0)
assert abs(top_of_body[0]) < 1e-6
assert abs(top_of_body[1] - 10.0) < 1e-6
ok()

step("auto_mate: dial.bottom -> body.top, gap 1mm, align x+z")
parts = {"body": body_part, "dial": dial_part}
log = cad_assembly.auto_mate(parts, [{
    "target": "dial",
    "reference": "body",
    "target_face": "bottom",
    "reference_face": "top",
    "gap": 1.0,
    "align_axes": ["x", "z"],
}])
mn, mx = dial_part.bounds()
# dial bottom should now be at body top (y=10) + gap 1 = y=11
assert abs(mn[1] - 11.0) < 1e-3, f"dial bottom expected at 11, got {mn[1]}"
# dial Y extent is 6mm, so top = bottom + 6 = 17
assert abs(mx[1] - 17.0) < 1e-3, f"dial top expected at 17, got {mx[1]}"
# x+z alignment -> dial centered on body x+z (both at origin)
center = (mn + mx) / 2
assert abs(center[0]) < 1e-6 and abs(center[2]) < 1e-6
ok()

step("interference check (none expected after gap mate)")
inter = cad_assembly.check_interference(parts, tol=0.01)
assert inter == [], f"unexpected interference: {inter}"
ok()

step("combine into one mesh + export STL bytes")
merged = cad_assembly.combine([body_part, dial_part], name="assembly")
assert merged.kind == "mesh"
out = cad_io.save_part_bytes(merged, "stl")
assert len(out) > 100
ok()

step("combine + export DXF wireframe of the merged mesh")
out_dxf = cad_io.save_part_bytes(merged, "dxf")
assert b"SECTION" in out_dxf and b"LINE" in out_dxf
ok()


# ---------- 5. DXF round-trip ----------
print("[cad_io DXF]")
import ezdxf
step("synthesize a tiny DXF in memory and round-trip via load_part_bytes")
doc = ezdxf.new(setup=True)
msp = doc.modelspace()
msp.add_lwpolyline([(0, 0), (10, 0), (10, 5), (0, 5), (0, 0)])
msp.add_circle((5, 2.5), 1.0)
with tempfile.NamedTemporaryFile(delete=False, suffix=".dxf") as tmp:
    doc.saveas(tmp.name)
    raw = Path(tmp.name).read_bytes()
os.unlink(tmp.name)
draw = cad_io.load_part_bytes(raw, "rect.dxf", name="rect")
assert draw.kind == "drawing"
mn, mx = draw.bounds()
assert abs(mx[0] - 10.0) < 1e-3 and abs(mx[1] - 5.0) < 1e-3
ok()

step("translate DXF +100 in X, then verify bbox moved")
cad_assembly.edit_properties(draw, [{"op": "translate", "dx": 100, "dy": 0, "dz": 0}])
mn2, mx2 = draw.bounds()
assert abs(mn2[0] - 100.0) < 1e-3, f"DXF translate broken: x_min={mn2[0]} (expected 100)"
assert abs(mx2[0] - 110.0) < 1e-3, f"DXF translate broken: x_max={mx2[0]} (expected 110)"
ok()


# ---------- 6. AI planner schema validator (offline) ----------
print("[ai_planner.validate]")
step("plan validation accepts a well-formed plan")
plan = {
    "edits": [{"part": "body", "ops": [{"op": "set_color", "value": "#000000"}]}],
    "mates": [{"target": "dial", "reference": "body",
               "target_face": "bottom", "reference_face": "top"}],
    "notes": "ok",
}
parts_dict = {"body": body_part, "dial": dial_part}
ai_planner._validate_plan(plan, parts_dict)
ok()

step("plan validation rejects unknown part name")
try:
    ai_planner._validate_plan({"edits": [{"part": "ghost", "ops": []}], "mates": []}, parts_dict)
    raise AssertionError("validator should have raised")
except ValueError:
    pass
ok()


print()
print("ALL SMOKE TESTS PASSED")
