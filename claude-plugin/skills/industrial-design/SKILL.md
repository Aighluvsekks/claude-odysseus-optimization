---
name: industrial-design
description: |
  Turn a natural-language product description into an editable CAD SVG file
  using the local Industrial Design AI toolkit. Use this skill when the user
  asks to design a physical product, draft a concept, produce orthographic
  views, or export CAD-style drawings as SVG. No Anthropic API key is needed
  because Claude Code generates the scene itself; the local script only
  renders the SVG. Triggers: "design a…", "sketch a CAD of…", "make a top/
  front/side view of…", "industrial design for…".
---

# Industrial Design AI — Claude Code skill

This skill lets the user generate editable CAD-style SVG drawings of physical
products **without spending any API credits**: Claude Code itself produces the
parametric scene JSON, and the local Python helper turns it into an SVG.

## When to use

Invoke this skill when the user asks to:
- Design a physical product (speaker, lamp, bottle, device housing, etc.).
- Produce orthographic (top / front / side / iso) views.
- Export an editable CAD SVG.

## Workflow

1. **Understand the brief.** If the request is vague (e.g. "design a lamp"),
   ask 1–2 clarifying questions about dimensions, style, or key features.
   Otherwise proceed.

2. **Compose a scene JSON** that conforms to the schema below. Keep it to
   ≤20 primitives. Think in real-world millimetres.

3. **Write the JSON to `scene.json`** in the user's current working
   directory (or a path they specify).

4. **Run the renderer** (the user can either run it themselves or you can
   invoke it via the Bash tool if available):

   ```
   python "<repo>/claude-plugin/skills/industrial-design/render.py" scene.json design.svg
   ```

   `<repo>` is the path to the Industrial Design AI project. If the project
   lives beside the user's cwd, it is typically `../Industrial Design` or
   wherever the user checked it out.

5. **Report the result.** Tell the user the SVG is at `design.svg`, mention
   which four views are included, and offer to iterate.

## Scene JSON schema

```json
{
  "title": "Desk Lamp",
  "units": "mm",
  "objects": [
    {
      "id": "base",
      "type": "cylinder",
      "params": {"r": 70, "h": 18},
      "transform": {"pos": [0, 9, 0], "rot": [0,0,0]},
      "color": "#222"
    },
    {
      "id": "stem",
      "type": "cylinder",
      "params": {"r": 6, "h": 280},
      "transform": {"pos": [0, 158, 0]}
    },
    {
      "id": "head",
      "type": "cone",
      "params": {"r": 55, "h": 70},
      "transform": {"pos": [0, 305, 0], "rot": [0,0,180]}
    }
  ]
}
```

### Primitives

| type       | params                                         | axis / notes                       |
|------------|------------------------------------------------|------------------------------------|
| `box`      | `w`, `h`, `d` (X, Y, Z extents)                | centred at `pos`                   |
| `cylinder` | `r`, `h`                                       | axis along Y                       |
| `sphere`   | `r`                                            | centred at `pos`                   |
| `cone`     | `r` (base), `h`                                | apex along +Y                      |
| `torus`    | `R` (major), `r` (minor)                       | axis along Y                       |

### Conventions

- **Y is up**, X is right, Z is depth toward the viewer.
- Units are **millimetres**.
- Position = centre of the primitive (except `cone` apex vs base — apex is
  above `pos + h/2` on +Y).
- Rotations are Euler XYZ degrees.
- Use `color` only when you want non-default strokes (helps distinguish
  parts in the SVG; each part becomes a `<g data-object-id=...>`).

## Output notes

- The generated SVG contains four viewports (top, front, side, iso) in a
  2×2 grid.
- Every primitive is emitted as its own `<g>` with `data-object-id`,
  `data-type` and `data-color`, so Inkscape / Illustrator users can select
  and edit parts cleanly.
- The full scene JSON is embedded in `<metadata id="scene-metadata">` for
  round-tripping back into the tool.

## Example invocations

- "Design a minimalist Bluetooth speaker, 80mm tall, cylindrical, with a
  top dial." → produce scene → render → show user the SVG path.
- "Add a second button next to the dial on that speaker." → modify the
  scene JSON you already wrote, re-render.

## When NOT to use this skill

- If the user wants a full photorealistic render — this produces line
  drawings only.
- If the user wants true boundary-representation CAD (STEP / IGES) — this
  tool outputs 2D SVG, not solids.
- If the user just wants a logo or icon — use a general drawing tool.
