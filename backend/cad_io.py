"""Format-agnostic CAD IO.

Loads DXF / STL / OBJ / STEP* into an internal `Part` structure that the
assembly engine understands, and writes it back out in any supported format.

Internal representation per part:

    Part(
        name: str,
        kind: "mesh" | "drawing",
        mesh: trimesh.Trimesh | None,      # for 3D formats
        dxf: ezdxf.document.Drawing | None, # for DXF
        properties: dict,                  # user-editable metadata (material,
                                           # color, layer, density, mass_g...)
        source_path: str,
        source_format: str,                # "dxf" | "stl" | "obj" | "step"
    )

STEP support is optional (requires OCP/cadquery). If unavailable we attempt to
mesh via trimesh's STEP loader or tell the caller the file type is unsupported.
"""
from __future__ import annotations
import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

try:
    import trimesh
except ImportError as e:  # pragma: no cover
    raise ImportError("trimesh is required. pip install -r requirements.txt") from e

try:
    import ezdxf
    from ezdxf import bbox as ezbbox
except ImportError as e:  # pragma: no cover
    raise ImportError("ezdxf is required. pip install -r requirements.txt") from e


MESH_FORMATS = {"stl", "obj", "ply", "glb", "gltf", "3mf", "dae"}
DRAWING_FORMATS = {"dxf"}
ALL_FORMATS = MESH_FORMATS | DRAWING_FORMATS | {"step", "stp", "iges", "igs"}


@dataclass
class Part:
    name: str
    kind: str  # "mesh" or "drawing"
    mesh: Any = None           # trimesh.Trimesh
    dxf: Any = None            # ezdxf.document.Drawing
    properties: dict = field(default_factory=dict)
    source_path: str = ""
    source_format: str = ""

    # ------------- bounding box helpers -------------
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """Return (min_xyz, max_xyz). Drawings have Z=0."""
        if self.kind == "mesh" and self.mesh is not None:
            mn, mx = self.mesh.bounds
            return np.asarray(mn, dtype=float), np.asarray(mx, dtype=float)
        if self.kind == "drawing" and self.dxf is not None:
            ext = ezbbox.extents(self.dxf.modelspace())
            if ext.has_data:
                mn = np.array([ext.extmin.x, ext.extmin.y, 0.0])
                mx = np.array([ext.extmax.x, ext.extmax.y, 0.0])
                return mn, mx
        return np.zeros(3), np.zeros(3)

    def size(self) -> np.ndarray:
        mn, mx = self.bounds()
        return mx - mn

    def center(self) -> np.ndarray:
        mn, mx = self.bounds()
        return (mn + mx) / 2.0

    # ------------- serialization -------------
    def to_info(self) -> dict:
        mn, mx = self.bounds()
        return {
            "name": self.name,
            "kind": self.kind,
            "source_format": self.source_format,
            "bounds": {"min": mn.tolist(), "max": mx.tolist(),
                       "size": (mx - mn).tolist()},
            "properties": self.properties,
            "stats": self._stats(),
        }

    def _stats(self) -> dict:
        if self.kind == "mesh" and self.mesh is not None:
            return {
                "vertices": int(len(self.mesh.vertices)),
                "faces": int(len(self.mesh.faces)),
                "volume": float(self.mesh.volume) if self.mesh.is_volume else None,
                "watertight": bool(self.mesh.is_watertight),
            }
        if self.kind == "drawing" and self.dxf is not None:
            ms = self.dxf.modelspace()
            counts: dict[str, int] = {}
            for e in ms:
                counts[e.dxftype()] = counts.get(e.dxftype(), 0) + 1
            return {"entities": counts, "layers": [l.dxf.name for l in self.dxf.layers]}
        return {}


# ---------------------- loaders ----------------------

def format_of(path: str) -> str:
    return Path(path).suffix.lower().lstrip(".")


def load_part(path: str, name: Optional[str] = None) -> Part:
    """Load any supported CAD file into a Part."""
    fmt = format_of(path)
    name = name or Path(path).stem
    if fmt in MESH_FORMATS:
        m = trimesh.load(path, force="mesh")
        if isinstance(m, trimesh.Scene):
            m = trimesh.util.concatenate(tuple(m.geometry.values()))
        return Part(name=name, kind="mesh", mesh=m,
                    properties=_mesh_default_props(m),
                    source_path=path, source_format=fmt)
    if fmt in DRAWING_FORMATS:
        doc = ezdxf.readfile(path)
        return Part(name=name, kind="drawing", dxf=doc,
                    properties=_dxf_default_props(doc),
                    source_path=path, source_format=fmt)
    if fmt in {"step", "stp", "iges", "igs"}:
        # trimesh delegates STEP to OCP when available
        try:
            m = trimesh.load(path, force="mesh")
            if isinstance(m, trimesh.Scene):
                m = trimesh.util.concatenate(tuple(m.geometry.values()))
            return Part(name=name, kind="mesh", mesh=m,
                        properties=_mesh_default_props(m),
                        source_path=path, source_format=fmt)
        except Exception as e:
            raise ValueError(
                f"STEP/IGES requires OCP/cadquery. Install with "
                f"`pip install cadquery-ocp`. Original error: {e}"
            )
    raise ValueError(f"Unsupported CAD format: .{fmt}")


def load_part_bytes(data: bytes, filename: str, name: Optional[str] = None) -> Part:
    """Load a part from in-memory bytes (for HTTP uploads)."""
    # trimesh + ezdxf both prefer real paths; write to a temp file.
    import tempfile
    fmt = format_of(filename)
    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{fmt}") as tmp:
        tmp.write(data)
        tmp_path = tmp.name
    try:
        return load_part(tmp_path, name=name or Path(filename).stem)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


# ---------------------- default properties ----------------------

def _mesh_default_props(m: "trimesh.Trimesh") -> dict:
    density = 1.0  # g/cm^3 placeholder
    volume_cm3 = float(m.volume) / 1000.0 if m.is_volume else None
    return {
        "material": "",
        "color": "#777777",
        "density_g_cm3": density,
        "mass_g": (volume_cm3 * density) if volume_cm3 else None,
        "units": "mm",
        "transform": [0, 0, 0, 0, 0, 0],  # dx,dy,dz, rx,ry,rz (deg)
        "notes": "",
    }


def _dxf_default_props(doc: "ezdxf.document.Drawing") -> dict:
    return {
        "units": str(doc.header.get("$INSUNITS", 4)),  # 4 = mm per AutoCAD codes
        "layers": [l.dxf.name for l in doc.layers],
        "current_layer": doc.header.get("$CLAYER", "0"),
        "transform": [0, 0, 0, 0, 0, 0],
        "notes": "",
    }


# ---------------------- writers ----------------------

def save_part(part: Part, path: str) -> str:
    """Write a Part back to disk. Chooses format from the file extension.

    Cross-format conversion is supported: a mesh Part can be saved as STL/OBJ/PLY,
    a drawing Part can be saved as DXF. Mesh -> DXF writes a wireframe of edges.
    Drawing -> mesh is not supported (2D has no volume).
    """
    fmt = format_of(path)
    if part.kind == "mesh":
        if fmt in MESH_FORMATS:
            part.mesh.export(path)
            return path
        if fmt == "dxf":
            _mesh_to_dxf(part.mesh, path, part.name)
            return path
    if part.kind == "drawing":
        if fmt == "dxf":
            part.dxf.saveas(path)
            return path
    raise ValueError(f"Cannot save {part.kind} part as .{fmt}")


def save_part_bytes(part: Part, fmt: str) -> bytes:
    """Return the serialized bytes of a part in the requested format."""
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{fmt}") as tmp:
        tmp_path = tmp.name
    try:
        save_part(part, tmp_path)
        return Path(tmp_path).read_bytes()
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _mesh_to_dxf(mesh: "trimesh.Trimesh", path: str, name: str) -> None:
    """Export mesh edges as a DXF wireframe (POLYLINE per edge)."""
    doc = ezdxf.new(setup=True)
    msp = doc.modelspace()
    layer = doc.layers.add(name or "MESH")
    layer.color = 7
    for edge in mesh.edges_unique:
        a = mesh.vertices[edge[0]]
        b = mesh.vertices[edge[1]]
        msp.add_line(
            (float(a[0]), float(a[1]), float(a[2])),
            (float(b[0]), float(b[1]), float(b[2])),
            dxfattribs={"layer": layer.dxf.name},
        )
    doc.saveas(path)
