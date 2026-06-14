"""Thin wrapper around the Anthropic API to turn natural-language design
prompts into a structured scene JSON that the geometry engine can render."""
from __future__ import annotations
import json
import re
from typing import Optional

from anthropic import Anthropic


SYSTEM_PROMPT = """You are an industrial design assistant. Given a natural-language
description of a product, output a STRICT JSON scene that the local geometry
engine can render. Do not output anything outside the JSON block.

SCHEMA:
{
  "title": "short product name",
  "units": "mm",
  "objects": [
    {
      "id": "unique_snake_case",
      "type": "box" | "cylinder" | "sphere" | "cone" | "torus",
      "params": {
         /* box: w,h,d  (X,Y,Z extents) */
         /* cylinder: r,h  (radius, height; axis = Y) */
         /* sphere: r */
         /* cone: r,h  (base radius, apex along +Y) */
         /* torus: R,r  (major, minor radius; axis = Y) */
      },
      "transform": {
         "pos": [x,y,z],        /* mm, center of primitive */
         "rot": [rx,ry,rz],     /* degrees, applied XYZ */
         "scale": [sx,sy,sz]    /* optional, default 1,1,1 */
      },
      "color": "#RRGGBB",        /* optional, default #111 */
      "note": "short description of this feature"  /* optional */
    }
  ]
}

CONVENTIONS:
- Y axis is UP. X is right, Z is depth (toward viewer).
- Dimensions in millimetres. Use realistic sizes for a physical product.
- Compose at most ~20 primitives. Prefer clean, readable shapes.
- Place primitives so they physically make sense (buttons sit on surfaces,
  lenses align with housings, etc).

OUTPUT a single JSON object in a ```json code fence, nothing else.
"""


def extract_json(text: str) -> dict:
    # try fenced first
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if not m:
        m = re.search(r"```\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    raw = m.group(1) if m else text
    # find first balanced {...}
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    depth = 0
    for i, ch in enumerate(raw[start:], start):
        if ch == "{": depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(raw[start:i+1])
    raise ValueError("unbalanced JSON")


def generate_scene(prompt: str, api_key: str,
                   model: str = "claude-opus-4-6",
                   max_tokens: int = 4096) -> dict:
    if not api_key:
        raise ValueError("missing API key")
    client = Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )
    text = "".join(block.text for block in msg.content if getattr(block, "type", "") == "text")
    return extract_json(text)
