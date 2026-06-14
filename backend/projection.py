"""3D -> 2D orthographic projection + editable SVG output.

Produces a single SVG file containing four viewports (top / front / side / iso)
arranged in a 2x2 grid. Each object becomes its own <g> with data-* attributes
so the SVG can be edited in Inkscape/Illustrator and still round-trip its
parametric intent.
"""
from __future__ import annotations
import math
import xml.etree.ElementTree as ET
from typing import Iterable

import numpy as np

from geometry import Edge, build_object, scene_bounds


# --- View matrices (3x3, applied to 3D point; output X,Y are the 2D coords; Z is depth) ---

def _view_matrix(view: str) -> np.ndarray:
    if view == "top":      # look down -Y: screen X = world X, screen Y = world Z
        return np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])
    if view == "front":    # look down -Z: X=X, Y=Y (flipped for screen)
        return np.array([[1, 0, 0], [0, -1, 0], [0, 0, 1]])
    if view == "side":     # look down -X (from right): X=Z, Y=Y(flipped)
        return np.array([[0, 0, 1], [0, -1, 0], [-1, 0, 0]])
    if view == "iso":      # isometric
        a = math.radians(30)
        b = math.radians(35.264)  # arctan(1/sqrt(2))
        ca, sa = math.cos(a), math.sin(a)
        cb, sb = math.cos(b), math.sin(b)
        return np.array([
            [ca,      0,      -sa],
            [sa * sb, -cb, ca * sb],
            [sa * cb, sb,  ca * cb],
        ])
    raise ValueError(f"unknown view: {view}")


def project_edges(edges: list[Edge], view: str) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    M = _view_matrix(view)
    out = []
    for a, b in edges:
        pa = M @ np.array(a)
        pb = M @ np.array(b)
        out.append(((float(pa[0]), float(pa[1])), (float(pb[0]), float(pb[1]))))
    return out


# --- SVG building ---

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def _bbox_2d(segments: list) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for (x1, y1), (x2, y2) in segments:
        xs += [x1, x2]; ys += [y1, y2]
    if not xs:
        return 0, 0, 0, 0
    return min(xs), min(ys), max(xs), max(ys)


def render_svg(scene: dict, width: int = 1200, height: int = 900,
               padding: int = 24, stroke: str = "#111", stroke_width: float = 0.6) -> str:
    """Render scene as a 4-panel editable SVG."""
    objects = scene.get("objects", [])
    title = scene.get("title", "Industrial Design")
    units = scene.get("units", "mm")

    # Project every object into every view up front.
    views = ["top", "front", "side", "iso"]
    # all_segments[view] = list of (obj_index, obj_id, [(p1,p2), ...])
    per_view: dict[str, list[tuple[int, str, list, dict]]] = {v: [] for v in views}
    for i, obj in enumerate(objects):
        edges = build_object(obj)
        for v in views:
            per_view[v].append((i, obj.get("id", f"obj_{i}"), project_edges(edges, v), obj))

    # Compute bounding box per view to choose a scale.
    view_boxes: dict[str, tuple[float, float, float, float]] = {}
    for v in views:
        all_segs = []
        for _, _, segs, _ in per_view[v]:
            all_segs += segs
        view_boxes[v] = _bbox_2d(all_segs)

    # Grid layout: 2x2
    cell_w = (width - padding * 3) / 2
    cell_h = (height - padding * 3) / 2
    positions = {
        "top":   (padding, padding),
        "front": (padding * 2 + cell_w, padding),
        "side":  (padding, padding * 2 + cell_h),
        "iso":   (padding * 2 + cell_w, padding * 2 + cell_h),
    }

    svg = ET.Element("svg", {
        "xmlns": SVG_NS,
        "width": str(width),
        "height": str(height),
        "viewBox": f"0 0 {width} {height}",
        "data-units": units,
        "data-title": title,
    })

    ET.SubElement(svg, "title").text = title

    # Embed the parametric scene JSON for round-tripping.
    import json
    meta = ET.SubElement(svg, "metadata", {"id": "scene-metadata"})
    meta.text = json.dumps(scene, separators=(",", ":"))

    # Styles
    style = ET.SubElement(svg, "style")
    style.text = (
        ".frame{fill:none;stroke:#ccc;stroke-width:1}"
        ".label{font-family:Inter,Arial,sans-serif;font-size:12px;fill:#555}"
        ".edge{fill:none;stroke:" + stroke + ";stroke-width:" + str(stroke_width) + ";stroke-linecap:round;stroke-linejoin:round}"
        ".grid{stroke:#eee;stroke-width:0.5}"
    )

    # Root layer: drawings
    drawings = ET.SubElement(svg, "g", {"id": "drawings", "inkscape:label": "Drawings"})

    for v in views:
        x0, y0 = positions[v]
        g = ET.SubElement(drawings, "g", {
            "id": f"view-{v}",
            "data-view": v,
            "transform": f"translate({x0},{y0})",
        })
        # Frame
        ET.SubElement(g, "rect", {
            "class": "frame",
            "x": "0", "y": "0",
            "width": f"{cell_w}", "height": f"{cell_h}",
            "rx": "4", "ry": "4",
        })
        ET.SubElement(g, "text", {
            "class": "label", "x": "8", "y": "16",
        }).text = v.upper()

        mn_x, mn_y, mx_x, mx_y = view_boxes[v]
        span_x = max(mx_x - mn_x, 1e-6)
        span_y = max(mx_y - mn_y, 1e-6)
        inner_pad = 28
        scale = min((cell_w - inner_pad * 2) / span_x, (cell_h - inner_pad * 2) / span_y)
        off_x = (cell_w - span_x * scale) / 2 - mn_x * scale
        off_y = (cell_h - span_y * scale) / 2 - mn_y * scale

        content = ET.SubElement(g, "g", {
            "id": f"content-{v}",
            "transform": f"translate({off_x:.3f},{off_y:.3f}) scale({scale:.6f})",
        })

        for _, obj_id, segs, obj in per_view[v]:
            og = ET.SubElement(content, "g", {
                "id": f"{v}-{obj_id}",
                "class": "edge",
                "data-object-id": obj_id,
                "data-type": obj.get("type", ""),
                "data-color": obj.get("color", stroke),
            })
            color = obj.get("color")
            if color:
                og.set("stroke", color)
            for (x1, y1), (x2, y2) in segs:
                ET.SubElement(og, "line", {
                    "x1": f"{x1:.4f}", "y1": f"{y1:.4f}",
                    "x2": f"{x2:.4f}", "y2": f"{y2:.4f}",
                    "vector-effect": "non-scaling-stroke",
                })

    # Title block
    tb = ET.SubElement(svg, "g", {"id": "title-block"})
    ET.SubElement(tb, "text", {
        "class": "label", "x": str(padding), "y": str(height - 6),
    }).text = f"{title}  |  units: {units}"

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(svg, encoding="unicode")
