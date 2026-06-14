"""Standalone renderer used by the Claude Code skill.

Usage:
    python render.py <scene.json> [out.svg]

Reads a scene JSON and produces an editable CAD SVG. No network calls, no
API key required. Imports the backend's geometry + projection modules.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
# repo root = .../Industrial Design
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "backend"))

from projection import render_svg  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: render.py <scene.json> [out.svg]", file=sys.stderr)
        return 2
    scene_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else scene_path.with_suffix(".svg")
    scene = json.loads(scene_path.read_text(encoding="utf-8"))
    svg = render_svg(scene)
    out_path.write_text(svg, encoding="utf-8")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
