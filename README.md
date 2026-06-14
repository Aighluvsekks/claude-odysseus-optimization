# Industrial Design AI

Desktop app for industrial designers, with three workflows in one tool:

1. **Generate** — natural-language brief → editable 4-up CAD-style SVG drawing
   (top / front / side / iso) plus a 3D preview.
2. **Scan Image → SVG** — upload a sketch, photo, or reference and the
   tracer turns it into a clean editable SVG (line-art or color-region mode).
3. **CAD Assembly** — upload multiple `.stl` / `.obj` / `.ply` / `.dxf`
   files, edit per-part properties (color, material, density, transform),
   then either *manually mate* parts ("dial.bottom → body.top, gap 1mm,
   centred on X+Z") or describe the assembly in plain English and let
   Claude produce a plan that the deterministic mate engine executes.

Ships in two flavors so you only pay for what you use:

- **Standalone Electron app** — you provide an Anthropic API key, the app
  calls Claude directly.
- **Claude Code plugin** — drops a skill into your existing Claude Code
  session so generation costs nothing beyond the session you're already in.

## Quick start (Windows)

```bat
install.bat    :: one-time: creates venv, installs deps
start.bat      :: launches the Electron app
```

Or run headless in the browser:

```bat
start-web.bat  :: runs backend only, opens http://127.0.0.1:8765
```

First launch: click **Settings** and paste your Anthropic API key.

## Quick start (macOS / Linux)

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd ../electron && npm install
npm start
```

## What's in the box

### Generate (text → SVG)

Describe a product, get a 4-up drawing whose objects are individually
addressable in Inkscape / Illustrator. The full parametric scene JSON is
embedded in `<metadata>` so designs round-trip.

Supported primitives: `box`, `cylinder`, `sphere`, `cone`, `torus`.

### Scan Image → SVG

Upload a raster image and choose a tracing mode:

| Mode  | Best for           | Pipeline                                        |
| ----- | ------------------ | ----------------------------------------------- |
| Line  | sketches, logos    | bilateral filter → Otsu threshold → contours    |
| Color | photos, renders    | k-means quantize → per-band morphology + contours |
| Auto  | unknown            | inspects saturation, picks Line or Color        |

Each shape lands in its own `<g>` with `data-area`, `data-color`, etc.,
ready for editing. Tick **Ask Claude to label the parts** and Claude Vision
adds an `ai-labels` metadata block ("housing", "grille", "dial", ...).

### CAD Assembly (multi-file, AI-mated)

Upload as many parts as you want — STL, OBJ, PLY, DXF, GLB, 3MF, DAE,
plus STEP/IGES if you have OCP/cadquery installed. For each part you can:

- Translate / rotate / scale (baked into the geometry on save).
- Set color, material, density (mass auto-recomputed for watertight meshes).
- Set DXF layer / true-color / current layer.
- Rename, set arbitrary metadata.

Then **mate** parts together. Two ways:

1. **Manual mate dialog** — pick two parts, choose which face of each
   should touch, set a gap and which axes should be center-aligned. The
   engine computes the transform and bakes it in.
2. **Plan with Claude** — type "stack the dial centered on top of the
   body, with 1mm gap; rotate the handle 90° to point right", check the
   parts you want included, and Claude returns a JSON plan
   (`edits` + `mates`) which the local engine executes deterministically.
   The plan is shown in the Raw tab so you can review it before / after.

Hit **Combine selected** to merge the parts into one file in your chosen
output format (STL, OBJ, PLY, GLB, DXF wireframe).

The mate engine reports any axis-aligned **bounding-box interference**
between mated parts so you immediately see when two parts collided.

## Project layout

```
backend/
  main.py            FastAPI app: generate, render, vectorize, CAD APIs
  geometry.py        primitive edge generation + transforms
  projection.py      3D → 2D orthographic + SVG builder
  claude_client.py   Anthropic API wrapper for text → scene
  vectorize.py       image → SVG (line-art + color-region pipelines)
  cad_io.py          format-agnostic load/save (DXF, STL, OBJ, PLY, ...)
  cad_assembly.py    edit_properties, auto_mate, combine, interference
  ai_planner.py      Claude-driven assembly plan generator + executor

frontend/            Vanilla JS UI: Generate / Scan / Assembly workflows
  index.html
  app.js
  three-preview.js
  styles.css

electron/            Desktop wrapper; spawns backend, loads the UI
claude-plugin/       Claude Code skill variant (no API key needed)
```

## API surface

All endpoints are local (`http://127.0.0.1:8765`).

### Text → scene
- `POST /api/generate` — `{prompt}` → scene JSON
- `POST /api/render`   — `{scene, width, height}` → SVG

### Image → SVG
- `POST /api/vectorize` — multipart: `file`, `mode` (auto|line|color),
  `colors`, `simplify`, `min_area`, `ai_label` → SVG

### CAD assembly
- `POST /api/cad/upload`              — multipart upload, returns `{id, ...info}`
- `GET  /api/cad/parts`               — list workspace parts
- `GET  /api/cad/parts/{id}`          — one part's info
- `DELETE /api/cad/parts/{id}`        — remove from workspace
- `POST /api/cad/edit`                — `{part_id, ops:[{op,...}]}`
- `POST /api/cad/mate`                — manual mate(s)
- `POST /api/cad/plan`                — NL instruction → plan + execute
- `POST /api/cad/combine`             — merge selected parts; returns download URL
- `GET  /api/cad/download/{id}?format=stl|obj|ply|glb|dxf`

### Edit ops vocabulary

```json
{ "op": "translate", "dx": 0, "dy": 10, "dz": 0 }
{ "op": "rotate",    "rx": 0, "ry": 90, "rz": 0 }
{ "op": "scale",     "sx": 1, "sy": 1, "sz": 1 }
{ "op": "center_on_origin" }
{ "op": "place_at",  "x": 0, "y": 0, "z": 0, "anchor": "center|min|max|<face>" }
{ "op": "set_color",    "value": "#cc3333" }
{ "op": "set_material", "value": "ABS" }
{ "op": "set_density",  "value": 1.04 }
{ "op": "set_layer",    "value": "ELECTRONICS" }
{ "op": "rename",       "value": "front_housing" }
{ "op": "set_property", "key": "supplier", "value": "ACME" }
```

### Mate record

```json
{
  "target":         "dial",
  "reference":      "body",
  "target_face":    "bottom",
  "reference_face": "top",
  "gap":            1.0,
  "align_axes":     ["x", "z"],
  "offset":         [0, 0, 0]
}
```

Faces: `top`, `bottom`, `left`, `right`, `front`, `back` (bbox-relative).
Mates are applied in array order — chain them so each new part mates onto
something already positioned.

## Coordinate conventions

- **Y is up.** X is right, Z is toward the viewer.
- Units are millimetres throughout. Mixed-unit imports are not converted —
  rescale before mating.
- Rotations are Euler XYZ in degrees, applied about the world origin.
  Center the part first (`center_on_origin`) if you want rotation about
  its own centroid.

## Editing the SVG output

- Open `design.svg` in Inkscape (free) or Illustrator.
- Each object group is named `view-<top|front|side|iso>-<object_id>` for
  the Generate workflow, or `band_<i>` / `shape_<i>` for the Scan workflow.
- Move / rotate / restyle freely. The `<metadata>` blocks preserve the
  parametric or vectorization parameters so the tool can re-open them.

## Roadmap

- Boolean operations (union / subtract / intersect) for primitives.
- Hidden-line removal for cleaner Generate drawings.
- Dimension annotations driven by scene JSON.
- Native STEP write via OCP (currently STEP read only, requires
  `pip install cadquery-ocp`).
- Constraint-solver mates (parallel / coincident axes, not just bbox faces).
