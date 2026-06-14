"""AI-driven assembly planning.

Given:
  - a list of loaded Parts (name, bounds, properties, stats)
  - a natural-language instruction ("put the dial on top of the body, centered")

Ask Claude to produce a STRICT JSON plan:

  {
    "edits":   [{op_record}, ...],    # per-part property edits, see cad_assembly.edit_properties
    "mates":   [{mate_record}, ...],  # pairwise mates, see cad_assembly.auto_mate
    "notes":   "short human summary"
  }

The planner never touches geometry itself -- it produces a recipe that the
assembly engine executes deterministically. This keeps the AI's mistakes
reviewable (the plan is JSON, you can inspect/edit before running) and keeps
the math correct (the engine does the actual transforms).
"""
from __future__ import annotations
import json
import re
from typing import Optional

from anthropic import Anthropic

from cad_io import Part


PLAN_SCHEMA = """
OUTPUT STRICT JSON with this shape:

{
  "edits": [
    {"part": "<part_name>", "ops": [ <op>, ... ]}
  ],
  "mates": [
    {
      "target": "<part_to_move>",
      "reference": "<part_to_mate_against>",
      "target_face": "top" | "bottom" | "left" | "right" | "front" | "back",
      "reference_face": "top" | "bottom" | "left" | "right" | "front" | "back",
      "gap": 0.0,
      "align_axes": ["x", "z"],
      "offset": [0, 0, 0]
    }
  ],
  "notes": "one-line summary of the plan"
}

SUPPORTED <op> RECORDS (used inside edits[].ops):
  {"op": "translate", "dx": <mm>, "dy": <mm>, "dz": <mm>}
  {"op": "rotate",    "rx": <deg>, "ry": <deg>, "rz": <deg>}       // XYZ order
  {"op": "scale",     "sx": <f>, "sy": <f>, "sz": <f>}
  {"op": "center_on_origin"}
  {"op": "place_at",  "x": <mm>, "y": <mm>, "z": <mm>,
                      "anchor": "center" | "min" | "max" | face-name}
  {"op": "set_color",    "value": "#RRGGBB"}
  {"op": "set_material", "value": "<name>"}
  {"op": "set_density",  "value": <g_per_cm3>}
  {"op": "set_layer",    "value": "<layer>"}   // DXF drawings only
  {"op": "rename",       "value": "<new_name>"}
  {"op": "set_property", "key": "<k>", "value": <any>}

CONVENTIONS:
- Coordinate system: X = right, Y = UP, Z = toward viewer. Units are mm.
- Use mates wherever possible. Prefer mates to raw translations because they
  survive part-size changes (mates are computed from bounding-box faces).
- Each mate is applied in the order listed. The "reference" part of mate N
  should already be positioned (either it was the reference of a previous mate,
  or it is the anchor of the assembly).
- It is fine for `edits` and `mates` to be empty arrays.
- DO NOT invent part names. Use only names from the provided PARTS list.
- DO NOT output anything outside the single JSON object.
"""

SYSTEM_PROMPT = (
    "You are an assembly planner for an industrial-design CAD tool. "
    "You receive a list of parts (with bounding boxes and properties) and a "
    "natural-language instruction. Return a JSON plan that the deterministic "
    "assembly engine will execute. "
    + PLAN_SCHEMA
)


def _parts_brief(parts: dict[str, Part]) -> list[dict]:
    return [p.to_info() for p in parts.values()]


def _extract_json(text: str) -> dict:
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if not m:
        m = re.search(r"```\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    raw = m.group(1) if m else text
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object in plan response")
    depth = 0
    for i, ch in enumerate(raw[start:], start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(raw[start:i + 1])
    raise ValueError("unbalanced JSON in plan response")


def plan_assembly(instruction: str, parts: dict[str, Part], *,
                  api_key: str,
                  model: str = "claude-opus-4-6",
                  max_tokens: int = 2048) -> dict:
    """Ask Claude for an assembly plan.

    Returns a dict with keys `edits`, `mates`, `notes`. Validates the keys
    before returning (missing arrays become []).
    """
    if not api_key:
        raise ValueError("missing API key")
    client = Anthropic(api_key=api_key)
    brief = _parts_brief(parts)
    user = (
        "PARTS (JSON):\n"
        + json.dumps(brief, indent=2)
        + "\n\nINSTRUCTION:\n"
        + instruction.strip()
        + "\n\nReturn the JSON plan only."
    )
    msg = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    plan = _extract_json(text)
    plan.setdefault("edits", [])
    plan.setdefault("mates", [])
    plan.setdefault("notes", "")
    _validate_plan(plan, parts)
    return plan


def _validate_plan(plan: dict, parts: dict[str, Part]) -> None:
    names = set(parts.keys())
    for e in plan.get("edits", []):
        if e.get("part") not in names:
            raise ValueError(f"plan references unknown part '{e.get('part')}'")
        if not isinstance(e.get("ops", []), list):
            raise ValueError("plan.edits[].ops must be a list")
    for m in plan.get("mates", []):
        if m.get("target") not in names:
            raise ValueError(f"plan mate target '{m.get('target')}' unknown")
        if m.get("reference") not in names:
            raise ValueError(f"plan mate reference '{m.get('reference')}' unknown")


def execute_plan(plan: dict, parts: dict[str, Part]) -> dict:
    """Run a plan against a parts dict. Mutates parts in place; returns a log."""
    from cad_assembly import edit_properties, auto_mate

    edit_log = []
    for e in plan.get("edits", []):
        p = parts[e["part"]]
        edit_properties(p, e.get("ops", []))
        edit_log.append({"part": e["part"], "applied": e.get("ops", [])})
    mate_log = auto_mate(parts, plan.get("mates", []))
    return {"edits": edit_log, "mates": mate_log, "notes": plan.get("notes", "")}
