"""Multi-file CAD assembly engine.

Three capabilities:

1. `edit_properties(part, ops)` -- apply a batch of property edits (translate,
   rotate, scale, set-layer, set-color, set-material, rename, ...) to a single
   Part. Edits mutate the part in place AND normalize the internal geometry,
   so saving the part back out reflects the edits (i.e. mates "bake in").

2. `auto_mate(parts, mates)` -- compute transforms for a list of parts based on
   declarative mate records. Each mate references a *face* of a part using its
   bounding-box side (`top`, `bottom`, `left`, `right`, `front`, `back`) and
   optionally a center-alignment axis set. This is the "bypass manual CAD
   assembly" path: you describe how parts should meet, the tool does the math.

3. `combine(parts)` -- merge multiple parts into one output. Meshes become a
   single concatenated mesh; DXF drawings merge into a single document with
   per-part layers preserved.

All of this operates on the `Part` dataclass from cad_io. Meshes use
trimesh.Trimesh, drawings use ezdxf.
"""
from __future__ import annotations
import math

import numpy as np

try:
    import trimesh
except ImportError as e:  # pragma: no cover
    raise ImportError("trimesh is required") from e

try:
    import ezdxf
except ImportError as e:  # pragma: no cover
    raise ImportError("ezdxf is required") from e

from cad_io import Part


# ---------- math helpers ----------

def _rot_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    ax, ay, az = math.radians(rx), math.radians(ry), math.radians(rz)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def _homog(R: np.ndarray, t: np.ndarray) -> np.ndarray:
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = t
    return M


def _translate(dx: float, dy: float, dz: float) -> np.ndarray:
    return _homog(np.eye(3), np.array([dx, dy, dz], dtype=float))


def _scale(sx: float, sy: float, sz: float) -> np.ndarray:
    M = np.eye(4)
    M[0, 0], M[1, 1], M[2, 2] = sx, sy, sz
    return M


def _rotation(rx: float, ry: float, rz: float) -> np.ndarray:
    return _homog(_rot_matrix(rx, ry, rz), np.zeros(3))


# ---------- low-level transforms that actually bake into the geometry ----------

def apply_matrix(part: Part, M4: np.ndarray) -> None:
    """Bake a 4x4 transform into the part's underlying geometry."""
    if part.kind == "mesh" and part.mesh is not None:
        part.mesh.apply_transform(M4)
        return
    if part.kind == "drawing" and part.dxf is not None:
        # ezdxf uses ROW-vector convention (translation lives in the bottom
        # row of the 4x4); our M4 follows numpy's column-vector convention
        # (translation in the right column). Transpose before handing it over.
        from ezdxf.math import Matrix44
        m = Matrix44(M4.T.flatten().tolist())
        for entity in list(part.dxf.modelspace()):
            try:
                entity.transform(m)
            except Exception:
                # not every entity supports transform (e.g. some text variants)
                pass
        return


# ---------- property editing ----------

_FACES = {"top", "bottom", "left", "right", "front", "back"}

# axis conventions: X=right, Y=up, Z=depth (toward viewer)
_FACE_AXIS = {
    "right":  (0, +1),
    "left":   (0, -1),
    "top":    (1, +1),
    "bottom": (1, -1),
    "front":  (2, +1),
    "back":   (2, -1),
}


def face_point(part: Part, face: str) -> np.ndarray:
    """Return the centroid of a bounding-box face.

    face is one of top/bottom/left/right/front/back. Used by the mate engine
    to compute the contact point between two parts.
    """
    if face not in _FACES:
        raise ValueError(f"unknown face '{face}'. Choose from {_FACES}")
    mn, mx = part.bounds()
    center = (mn + mx) / 2.0
    axis, sign = _FACE_AXIS[face]
    p = center.copy()
    p[axis] = mx[axis] if sign > 0 else mn[axis]
    return p


def edit_properties(part: Part, ops: list[dict]) -> Part:
    """Apply a list of property edits to a part (in place).

    Supported ops (each is a dict with `op` plus fields):
      {op: "translate", dx, dy, dz}
      {op: "rotate", rx, ry, rz}                 # degrees, XYZ order, about origin
      {op: "scale", sx, sy, sz}
      {op: "center_on_origin"}                    # shift bbox center to (0,0,0)
      {op: "place_at", x, y, z, anchor?: "center"|"min"|"max"|face-name}
      {op: "set_color", value: "#RRGGBB"}
      {op: "set_material", value: "ABS"}
      {op: "set_layer", value: "ELECTRONICS"}     # drawing only
      {op: "rename", value: "new_name"}
      {op: "set_property", key, value}            # arbitrary metadata
    """
    for op in ops:
        kind = op.get("op")
        if kind == "translate":
            apply_matrix(part, _translate(
                float(op.get("dx", 0)), float(op.get("dy", 0)), float(op.get("dz", 0))))
        elif kind == "rotate":
            apply_matrix(part, _rotation(
                float(op.get("rx", 0)), float(op.get("ry", 0)), float(op.get("rz", 0))))
        elif kind == "scale":
            apply_matrix(part, _scale(
                float(op.get("sx", 1)), float(op.get("sy", 1)), float(op.get("sz", 1))))
        elif kind == "center_on_origin":
            c = part.center()
            apply_matrix(part, _translate(-c[0], -c[1], -c[2]))
        elif kind == "place_at":
            anchor = op.get("anchor", "center")
            target = np.array([float(op.get("x", 0)),
                               float(op.get("y", 0)),
                               float(op.get("z", 0))], dtype=float)
            if anchor == "center":
                cur = part.center()
            elif anchor == "min":
                cur, _ = part.bounds()
            elif anchor == "max":
                _, cur = part.bounds()
            elif anchor in _FACES:
                cur = face_point(part, anchor)
            else:
                raise ValueError(f"unknown anchor '{anchor}'")
            d = target - cur
            apply_matrix(part, _translate(d[0], d[1], d[2]))
        elif kind == "set_color":
            part.properties["color"] = op.get("value", "#777")
            if part.kind == "drawing":
                _dxf_set_color(part, op.get("value", "#777"))
        elif kind == "set_material":
            part.properties["material"] = op.get("value", "")
            # refresh mass if we know density
            _refresh_mass(part)
        elif kind == "set_density":
            part.properties["density_g_cm3"] = float(op.get("value", 1.0))
            _refresh_mass(part)
        elif kind == "set_layer":
            part.properties["current_layer"] = op.get("value", "0")
            if part.kind == "drawing":
                _dxf_set_layer(part, op.get("value", "0"))
        elif kind == "rename":
            part.name = str(op.get("value", part.name))
        elif kind == "set_property":
            part.properties[op["key"]] = op["value"]
        else:
            raise ValueError(f"unknown op '{kind}'")
    return part


def _refresh_mass(part: Part) -> None:
    if part.kind != "mesh" or part.mesh is None or not part.mesh.is_volume:
        return
    density = float(part.properties.get("density_g_cm3", 1.0))
    part.properties["mass_g"] = (float(part.mesh.volume) / 1000.0) * density


def _dxf_set_color(part: Part, hex_color: str) -> None:
    """Set a true-color override on every entity and on the current layer."""
    r, g, b = _hex_to_rgb(hex_color)
    true = (r << 16) | (g << 8) | b
    for e in part.dxf.modelspace():
        try:
            e.dxf.true_color = true
        except Exception:
            pass


def _dxf_set_layer(part: Part, layer_name: str) -> None:
    if layer_name not in [l.dxf.name for l in part.dxf.layers]:
        part.dxf.layers.add(layer_name)
    for e in part.dxf.modelspace():
        try:
            e.dxf.layer = layer_name
        except Exception:
            pass


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# ---------- auto-mate ----------

def mate_two(a: Part, b: Part, *,
             face_a: str = "top",
             face_b: str = "bottom",
             gap: float = 0.0,
             align_axes: tuple[str, ...] = ("x", "z"),
             extra_offset: tuple[float, float, float] = (0, 0, 0)) -> np.ndarray:
    """Compute the translation that brings `b`'s face_b into contact with `a`'s face_a.

    - Contact normal is along the axis of face_a.
    - `align_axes` lists additional axes to center on (e.g. for placing part B
      on top of part A, you typically want their X and Z centers aligned).
    - `gap` is a positive offset along the contact normal after touching.
    - Returns the 3-vector translation; apply with apply_matrix(b, _translate(*t)).
    """
    pa = face_point(a, face_a)
    pb = face_point(b, face_b)
    # translation so that pb lands on pa
    t = pa - pb

    # axis alignment: overwrite component where requested, but only on axes
    # orthogonal to the contact normal (otherwise you undo the contact!)
    normal_axis = _FACE_AXIS[face_a][0]
    for ax in align_axes:
        i = {"x": 0, "y": 1, "z": 2}[ax]
        if i == normal_axis:
            continue
        ca = a.center()[i]
        cb = b.center()[i]
        t[i] = ca - cb

    # apply the contact gap along the normal direction of face_a
    _, sign = _FACE_AXIS[face_a]
    t[normal_axis] += sign * gap

    # user-supplied extra offset
    t[0] += extra_offset[0]
    t[1] += extra_offset[1]
    t[2] += extra_offset[2]
    return t


def auto_mate(parts: dict[str, Part], mates: list[dict]) -> list[dict]:
    """Apply a list of mate records. Mutates the parts dict in place.

    Mate record schema:
      {
        "target": "part_name_to_move",
        "reference": "part_name_to_mate_against",
        "target_face": "bottom",
        "reference_face": "top",
        "gap": 0.0,
        "align_axes": ["x", "z"],
        "offset": [0, 0, 0]
      }

    Mates are applied in order (so you can chain: A stays still, B mates to A,
    C mates to B, etc). Returns a log of what was applied.
    """
    log: list[dict] = []
    for rec in mates:
        tgt_name = rec["target"]
        ref_name = rec["reference"]
        if tgt_name not in parts:
            raise KeyError(f"mate target '{tgt_name}' not found")
        if ref_name not in parts:
            raise KeyError(f"mate reference '{ref_name}' not found")
        tgt, ref = parts[tgt_name], parts[ref_name]
        t = mate_two(
            ref, tgt,
            face_a=rec.get("reference_face", "top"),
            face_b=rec.get("target_face", "bottom"),
            gap=float(rec.get("gap", 0.0)),
            align_axes=tuple(rec.get("align_axes", ["x", "z"])),
            extra_offset=tuple(rec.get("offset", [0, 0, 0])),
        )
        apply_matrix(tgt, _translate(float(t[0]), float(t[1]), float(t[2])))
        log.append({
            "target": tgt_name,
            "reference": ref_name,
            "translation": [float(t[0]), float(t[1]), float(t[2])],
            "target_face": rec.get("target_face", "bottom"),
            "reference_face": rec.get("reference_face", "top"),
        })
    return log


# ---------- combine ----------

def combine(parts: list[Part], *, name: str = "assembly") -> Part:
    """Merge a list of Parts into one.

    All parts must be the same kind (all mesh OR all drawing). Cross-kind
    merges raise ValueError -- convert drawings to meshes (extrude) or meshes
    to DXF (wireframe via save_part) first.
    """
    if not parts:
        raise ValueError("nothing to combine")
    kinds = {p.kind for p in parts}
    if len(kinds) > 1:
        raise ValueError(f"cannot combine mixed kinds: {kinds}. Convert first.")
    kind = kinds.pop()

    if kind == "mesh":
        merged = trimesh.util.concatenate([p.mesh for p in parts if p.mesh is not None])
        out = Part(name=name, kind="mesh", mesh=merged, source_format="stl")
        out.properties = {
            "parts": [p.name for p in parts],
            "material": "mixed",
            "color": "#888",
            "units": "mm",
        }
        return out

    if kind == "drawing":
        # Use ezdxf's Importer to safely merge entities across documents.
        # Direct entity.copy() / add_entity across two docs leaves dangling
        # references to linetypes / blocks / styles in the source doc.
        from ezdxf.addons.importer import Importer
        doc = ezdxf.new(setup=True)
        for p in parts:
            importer = Importer(p.dxf, doc)
            # import_modelspace pulls entities AND every resource they
            # reference (layers, linetypes, text styles, blocks, etc.)
            importer.import_modelspace()
            importer.finalize()
        out = Part(name=name, kind="drawing", dxf=doc, source_format="dxf")
        out.properties = {
            "parts": [p.name for p in parts],
            "units": "mm",
            "merge_note": "layers with identical names in different parts were merged",
        }
        return out

    raise ValueError(f"cannot combine kind '{kind}'")


# ---------- interference check (bonus, for assembly validation) ----------

def check_interference(parts: dict[str, Part], *, tol: float = 0.1) -> list[dict]:
    """Report pairs of mesh parts whose bounding boxes overlap beyond tolerance.

    This is a fast axis-aligned check -- good enough to flag obvious problems
    ("did my two parts land inside each other?") without the cost of real
    boolean intersection.
    """
    out: list[dict] = []
    items = [(n, p) for n, p in parts.items() if p.kind == "mesh"]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            na, a = items[i]
            nb, b = items[j]
            amn, amx = a.bounds()
            bmn, bmx = b.bounds()
            overlap = np.minimum(amx, bmx) - np.maximum(amn, bmn)
            if np.all(overlap > tol):
                out.append({
                    "a": na, "b": nb,
                    "overlap": overlap.tolist(),
                })
    return out
