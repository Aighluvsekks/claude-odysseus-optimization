"""Image -> SVG vectorizer.

Two complementary pipelines:

1. `vectorize_line_art` -- traces dark strokes on a light background. Good for
   sketches, technical drawings, logos. Produces clean single-color line-art SVG.

2. `vectorize_color` -- k-means clusters the image into N colors, extracts
   contours per color band, and emits a filled multi-color SVG. Good for
   photos, rendered concepts, silhouettes.

Both produce SVGs whose coordinate system matches the source pixel grid (with
optional Y-flip so the SVG reads "image-natural"). Each shape lands in its own
`<g>` with `data-*` attributes so the output is editable in Inkscape.
"""
from __future__ import annotations
import base64
import io
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

import numpy as np

try:
    import cv2
except ImportError as e:  # pragma: no cover - import-time hint only
    raise ImportError(
        "opencv-python-headless is required. Run `pip install -r requirements.txt`."
    ) from e

from PIL import Image


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


# ---------------------- helpers ----------------------

def _load_image(data: bytes) -> np.ndarray:
    """Decode raw bytes into a BGR numpy array."""
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        # fall back to Pillow for formats cv2 doesn't know
        img = np.array(Image.open(io.BytesIO(data)).convert("RGB"))[:, :, ::-1]
    return img


def _resize_if_huge(img: np.ndarray, max_side: int = 1600) -> np.ndarray:
    h, w = img.shape[:2]
    m = max(h, w)
    if m <= max_side:
        return img
    scale = max_side / m
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def _contour_to_path(contour: np.ndarray, epsilon_ratio: float = 0.0025,
                     close: bool = True) -> str:
    """Convert an OpenCV contour (Nx1x2) to an SVG path string.

    Uses Ramer-Douglas-Peucker to simplify, then emits polyline path data.
    """
    if len(contour) < 2:
        return ""
    peri = cv2.arcLength(contour, close)
    eps = max(epsilon_ratio * peri, 0.5)
    approx = cv2.approxPolyDP(contour, eps, close)
    pts = approx.reshape(-1, 2)
    if len(pts) < 2:
        return ""
    parts = [f"M{pts[0, 0]:.2f},{pts[0, 1]:.2f}"]
    for x, y in pts[1:]:
        parts.append(f"L{x:.2f},{y:.2f}")
    if close:
        parts.append("Z")
    return " ".join(parts)


def _svg_root(width: int, height: int, title: str = "") -> ET.Element:
    svg = ET.Element("svg", {
        "xmlns": SVG_NS,
        "width": str(width),
        "height": str(height),
        "viewBox": f"0 0 {width} {height}",
    })
    if title:
        ET.SubElement(svg, "title").text = title
    return svg


def _to_string(svg: ET.Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(svg, encoding="unicode")


# ---------------------- line-art pipeline ----------------------

def vectorize_line_art(data: bytes, *,
                       threshold: Optional[int] = None,
                       min_area: float = 8.0,
                       simplify: float = 0.0025,
                       stroke: str = "#111",
                       stroke_width: float = 1.0,
                       title: str = "Line art") -> str:
    """Trace dark strokes in the image as SVG paths.

    threshold=None uses Otsu's automatic threshold. min_area drops noise
    specks. simplify is the Douglas-Peucker ratio (higher = smoother/less
    faithful).
    """
    img = _resize_if_huge(_load_image(data))
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # bilateral keeps edges while killing photo noise
    gray = cv2.bilateralFilter(gray, 7, 50, 50)

    if threshold is None:
        _, bin_ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    else:
        _, bin_ = cv2.threshold(gray, int(threshold), 255, cv2.THRESH_BINARY_INV)

    # RETR_CCOMP gives outer + inner contours -> allows even-odd holes
    contours, hierarchy = cv2.findContours(bin_, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_TC89_L1)

    svg = _svg_root(w, h, title=title)
    style = ET.SubElement(svg, "style")
    # Build CSS with plain concatenation -- mixing f-strings and regular
    # strings here is a foot-gun (only f-strings unescape `}}`).
    style.text = (
        ".stroke{fill:none;stroke:" + stroke
        + ";stroke-width:" + str(stroke_width)
        + ";stroke-linecap:round;stroke-linejoin:round;vector-effect:non-scaling-stroke}"
        + ".fill{fill:" + stroke + ";fill-rule:evenodd;stroke:none}"
    )
    g_root = ET.SubElement(svg, "g", {"id": "line-art"})

    kept = 0
    for i, c in enumerate(contours):
        area = cv2.contourArea(c)
        if area < min_area:
            continue
        d = _contour_to_path(c, epsilon_ratio=simplify, close=True)
        if not d:
            continue
        ET.SubElement(g_root, "path", {
            "id": f"shape_{i}",
            "class": "fill",
            "d": d,
            "data-area": f"{area:.1f}",
        })
        kept += 1

    ET.SubElement(svg, "metadata", {"id": "vectorize-meta"}).text = json.dumps({
        "mode": "line_art",
        "shapes": kept,
        "source_size": [w, h],
    })
    return _to_string(svg)


# ---------------------- color pipeline ----------------------

def _kmeans_quantize(img: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Return (labels HxW int, centers Kx3 BGR uint8)."""
    Z = img.reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1.0)
    _, labels, centers = cv2.kmeans(Z, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    labels = labels.reshape(img.shape[:2])
    return labels, centers.astype(np.uint8)


def _hex(bgr: np.ndarray) -> str:
    b, g, r = int(bgr[0]), int(bgr[1]), int(bgr[2])
    return f"#{r:02x}{g:02x}{b:02x}"


def vectorize_color(data: bytes, *,
                    colors: int = 6,
                    min_area: float = 40.0,
                    simplify: float = 0.003,
                    smooth: int = 3,
                    title: str = "Color trace") -> str:
    """Quantize to `colors` bands and emit filled SVG regions per band.

    `smooth` is a morphological-open kernel radius (px) applied per color mask
    to kill speckle before contour extraction.
    """
    img = _resize_if_huge(_load_image(data))
    h, w = img.shape[:2]
    labels, centers = _kmeans_quantize(img, max(2, int(colors)))

    svg = _svg_root(w, h, title=title)
    ET.SubElement(svg, "style").text = (
        ".region{stroke:none;fill-rule:evenodd}"
    )
    g_root = ET.SubElement(svg, "g", {"id": "regions"})

    # order bands by area (largest first -> used as background layer)
    areas = [(int(np.sum(labels == i)), i) for i in range(len(centers))]
    areas.sort(reverse=True)

    total_regions = 0
    for _area, idx in areas:
        mask = (labels == idx).astype(np.uint8) * 255
        if smooth > 0:
            k = max(1, int(smooth))
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 2 + 1, k * 2 + 1))
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_TC89_L1)
        color = _hex(centers[idx])
        gband = ET.SubElement(g_root, "g", {
            "class": "region",
            "id": f"band_{idx}",
            "fill": color,
            "data-color": color,
        })
        for j, c in enumerate(contours):
            if cv2.contourArea(c) < min_area:
                continue
            d = _contour_to_path(c, epsilon_ratio=simplify, close=True)
            if not d:
                continue
            ET.SubElement(gband, "path", {
                "id": f"band_{idx}_shape_{j}",
                "d": d,
            })
            total_regions += 1

    ET.SubElement(svg, "metadata", {"id": "vectorize-meta"}).text = json.dumps({
        "mode": "color",
        "colors": [_hex(c) for c in centers],
        "regions": total_regions,
        "source_size": [w, h],
    })
    return _to_string(svg)


# ---------------------- optional AI labeling ----------------------

def ai_label_svg(svg_text: str, image_bytes: bytes, *,
                 api_key: str, model: str = "claude-opus-4-6") -> str:
    """Ask Claude vision to propose semantic labels for the vectorized regions.

    Attaches a <metadata id="ai-labels"> JSON block with
    `{"description": str, "labels": [{"part": str, "hint": str}]}`. Non-fatal:
    returns original SVG unchanged on any error.
    """
    try:
        from anthropic import Anthropic
        client = Anthropic(api_key=api_key)
        # Detect actual image format so the API doesn't reject a JPEG that
        # we mislabel as PNG.
        try:
            with Image.open(io.BytesIO(image_bytes)) as im:
                fmt = (im.format or "PNG").lower()
        except Exception:
            fmt = "png"
        if fmt == "jpg":
            fmt = "jpeg"
        if fmt not in {"png", "jpeg", "gif", "webp"}:
            fmt = "png"
        b64 = base64.standard_b64encode(image_bytes).decode("ascii")
        msg = client.messages.create(
            model=model,
            max_tokens=800,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64", "media_type": f"image/{fmt}", "data": b64,
                    }},
                    {"type": "text", "text": (
                        "Describe this as an industrial-design reference in one sentence, "
                        "then list up to 8 distinct parts (e.g. housing, grille, dial, lens). "
                        'Return STRICT JSON: {"description": "...", '
                        '"labels": [{"part": "name", "hint": "shape/location"}]}'
                    )},
                ],
            }],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        # locate first {...}
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end < 0:
            return svg_text
        labels = json.loads(text[start:end + 1])
    except Exception:
        return svg_text

    # inject metadata
    try:
        root = ET.fromstring(svg_text)
        meta = ET.SubElement(root, "metadata", {"id": "ai-labels"})
        meta.text = json.dumps(labels)
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    except Exception:
        return svg_text


# ---------------------- convenience ----------------------

_LINE_KWARGS = {"threshold", "min_area", "simplify", "stroke", "stroke_width", "title"}
_COLOR_KWARGS = {"colors", "min_area", "simplify", "smooth", "title"}


def vectorize_auto(data: bytes, *, mode: str = "auto", **kwargs) -> str:
    """Dispatch based on mode: 'line', 'color', or 'auto' (heuristic).

    Filters kwargs by what each pipeline accepts so callers can pass the
    union of options (e.g. `colors` along with `simplify`) without breaking
    the line-art path.
    """
    line_kw = {k: v for k, v in kwargs.items() if k in _LINE_KWARGS}
    color_kw = {k: v for k, v in kwargs.items() if k in _COLOR_KWARGS}
    if mode == "line":
        return vectorize_line_art(data, **line_kw)
    if mode == "color":
        return vectorize_color(data, **color_kw)
    # auto: look at saturation to pick line vs. color
    img = _resize_if_huge(_load_image(data))
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    sat = float(np.mean(hsv[:, :, 1]))
    if sat < 25:
        return vectorize_line_art(data, **line_kw)
    return vectorize_color(data, **color_kw)
