"""3D primitive geometry + edge extraction.

Each primitive returns a list of 3D edges (pairs of points) that represent
the visible wireframe of the shape. Edges are later projected to 2D SVG.
"""
from __future__ import annotations
import math
from typing import Iterable

import numpy as np


Vec3 = tuple[float, float, float]
Edge = tuple[Vec3, Vec3]


def _ring(cx: float, cy: float, cz: float, r: float, axis: str, segments: int = 48) -> list[Vec3]:
    """Generate points on a circle in the plane perpendicular to `axis`."""
    pts: list[Vec3] = []
    for i in range(segments):
        t = 2 * math.pi * i / segments
        if axis == "y":  # ring lies in XZ plane
            pts.append((cx + r * math.cos(t), cy, cz + r * math.sin(t)))
        elif axis == "x":  # ring lies in YZ plane
            pts.append((cx, cy + r * math.cos(t), cz + r * math.sin(t)))
        else:  # z axis -> ring in XY plane
            pts.append((cx + r * math.cos(t), cy + r * math.sin(t), cz))
    return pts


def _ring_edges(pts: list[Vec3]) -> list[Edge]:
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def box_edges(w: float, h: float, d: float) -> list[Edge]:
    """Box centered at origin, axis-aligned. w=X, h=Y, d=Z."""
    hx, hy, hz = w / 2, h / 2, d / 2
    v = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
        (-hx, -hy,  hz), (hx, -hy,  hz), (hx, hy,  hz), (-hx, hy,  hz),
    ]
    idx = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]
    return [(v[a], v[b]) for a, b in idx]


def cylinder_edges(r: float, h: float, segments: int = 48) -> list[Edge]:
    """Cylinder along Y axis, centered at origin."""
    top = _ring(0, h / 2, 0, r, axis="y", segments=segments)
    bot = _ring(0, -h / 2, 0, r, axis="y", segments=segments)
    edges = _ring_edges(top) + _ring_edges(bot)
    # 4 silhouette lines (will look reasonable from any orthographic view)
    for i in (0, segments // 4, segments // 2, 3 * segments // 4):
        edges.append((bot[i], top[i]))
    return edges


def sphere_edges(r: float, segments: int = 36, rings: int = 3) -> list[Edge]:
    """Sphere approximated with latitude + longitude rings."""
    edges: list[Edge] = []
    # three orthogonal great circles (silhouette from any view)
    edges += _ring_edges(_ring(0, 0, 0, r, axis="x", segments=segments))
    edges += _ring_edges(_ring(0, 0, 0, r, axis="y", segments=segments))
    edges += _ring_edges(_ring(0, 0, 0, r, axis="z", segments=segments))
    return edges


def cone_edges(r: float, h: float, segments: int = 48) -> list[Edge]:
    """Cone: circular base on XZ plane (y=-h/2), apex at (0, h/2, 0)."""
    base = _ring(0, -h / 2, 0, r, axis="y", segments=segments)
    apex = (0.0, h / 2, 0.0)
    edges = _ring_edges(base)
    for i in (0, segments // 4, segments // 2, 3 * segments // 4):
        edges.append((base[i], apex))
    return edges


def torus_edges(R: float, r: float, segs_major: int = 36, segs_minor: int = 12) -> list[Edge]:
    """Torus along Y axis. R=major radius, r=minor radius."""
    edges: list[Edge] = []
    # Major ring (outer silhouette)
    outer = _ring(0, 0, 0, R + r, axis="y", segments=segs_major)
    inner = _ring(0, 0, 0, R - r, axis="y", segments=segs_major)
    edges += _ring_edges(outer)
    edges += _ring_edges(inner)
    # A few minor rings (tube cross-sections)
    for i in range(0, segs_major, max(1, segs_major // 8)):
        t = 2 * math.pi * i / segs_major
        cx, cz = R * math.cos(t), R * math.sin(t)
        ring = []
        for j in range(segs_minor):
            u = 2 * math.pi * j / segs_minor
            # tube cross-section in the plane containing y and radial direction
            rx = math.cos(t) * (r * math.cos(u))
            rz = math.sin(t) * (r * math.cos(u))
            ring.append((cx + rx, r * math.sin(u), cz + rz))
        edges += _ring_edges(ring)
    return edges


PRIMITIVES = {
    "box":     lambda p: box_edges(p.get("w", 10), p.get("h", 10), p.get("d", 10)),
    "cylinder": lambda p: cylinder_edges(p.get("r", 5), p.get("h", 10), p.get("segments", 48)),
    "sphere":  lambda p: sphere_edges(p.get("r", 5), p.get("segments", 36)),
    "cone":    lambda p: cone_edges(p.get("r", 5), p.get("h", 10), p.get("segments", 48)),
    "torus":   lambda p: torus_edges(p.get("R", 10), p.get("r", 3)),
}


def _rot_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    """Euler XYZ rotation in degrees."""
    ax, ay, az = math.radians(rx), math.radians(ry), math.radians(rz)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def transform_edges(edges: list[Edge], pos: Vec3, rot: Vec3, scale: Vec3 = (1, 1, 1)) -> list[Edge]:
    R = _rot_matrix(*rot)
    S = np.diag(scale)
    M = R @ S
    out: list[Edge] = []
    for a, b in edges:
        pa = M @ np.array(a) + np.array(pos)
        pb = M @ np.array(b) + np.array(pos)
        out.append((tuple(pa), tuple(pb)))
    return out


def build_object(obj: dict) -> list[Edge]:
    """Build edges for one scene object dict."""
    t = obj.get("type", "box")
    fn = PRIMITIVES.get(t)
    if not fn:
        return []
    edges = fn(obj.get("params", {}))
    tr = obj.get("transform", {})
    pos = tuple(tr.get("pos", [0, 0, 0]))
    rot = tuple(tr.get("rot", [0, 0, 0]))
    scale = tuple(tr.get("scale", [1, 1, 1]))
    return transform_edges(edges, pos, rot, scale)


def scene_bounds(scene: dict) -> tuple[Vec3, Vec3]:
    """Compute bounding box over all objects' edges."""
    mn = [float("inf")] * 3
    mx = [float("-inf")] * 3
    for obj in scene.get("objects", []):
        for a, b in build_object(obj):
            for p in (a, b):
                for i in range(3):
                    mn[i] = min(mn[i], p[i])
                    mx[i] = max(mx[i], p[i])
    if mn[0] == float("inf"):
        return (0, 0, 0), (0, 0, 0)
    return tuple(mn), tuple(mx)
