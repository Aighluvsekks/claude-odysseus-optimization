"""FastAPI entry point: serves the frontend and exposes generate/render + the
image-vectorize and multi-file CAD assembly APIs."""
from __future__ import annotations
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# Allow running via `python main.py` from backend/ or from repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from claude_client import generate_scene
from projection import render_svg
from geometry import scene_bounds

# New capabilities
from vectorize import vectorize_auto, vectorize_line_art, vectorize_color, ai_label_svg
from cad_io import Part, load_part_bytes, save_part_bytes, save_part, format_of, MESH_FORMATS, DRAWING_FORMATS
from cad_assembly import edit_properties, auto_mate, combine, check_interference
from ai_planner import plan_assembly, execute_plan

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
FRONTEND = ROOT / "frontend"
SETTINGS_PATH = ROOT / "settings.json"
WORKSPACE = ROOT / "workspace"
WORKSPACE.mkdir(exist_ok=True)


# ---------- settings (local-only, never sent anywhere) ----------

def load_settings() -> dict:
    if SETTINGS_PATH.exists():
        try:
            return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_settings(data: dict) -> None:
    SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_api_key(override: Optional[str] = None) -> str:
    return (
        override
        or load_settings().get("api_key")
        or os.environ.get("ANTHROPIC_API_KEY", "")
    )


def get_model(override: Optional[str] = None) -> str:
    return override or load_settings().get("model") or "claude-opus-4-6"


# ---------- part session store ----------
# Parts loaded during a session live in memory keyed by a session_id the UI
# receives after upload. This keeps the API stateless across processes while
# still supporting multi-step flows (upload -> edit -> combine -> download).

_PARTS: dict[str, Part] = {}


def _new_id() -> str:
    return uuid.uuid4().hex[:10]


# ---------- schemas ----------

class GenerateBody(BaseModel):
    prompt: str
    model: Optional[str] = None
    api_key: Optional[str] = None


class RenderBody(BaseModel):
    scene: dict
    width: int = 1200
    height: int = 900


class SettingsBody(BaseModel):
    api_key: Optional[str] = None
    model: Optional[str] = None


class EditBody(BaseModel):
    part_id: str
    ops: list[dict]


class MateBody(BaseModel):
    mates: list[dict]
    part_ids: dict[str, str]  # mate records reference parts by name; map name -> id


class PlanBody(BaseModel):
    instruction: str
    part_ids: list[str]
    model: Optional[str] = None
    api_key: Optional[str] = None
    execute: bool = True


class CombineBody(BaseModel):
    part_ids: list[str]
    name: str = "assembly"
    format: str = "stl"  # output format


# ---------- app ----------

app = FastAPI(title="Industrial Design AI")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/settings")
def get_settings():
    s = load_settings()
    return {
        "has_api_key": bool(s.get("api_key")),
        "model": s.get("model", "claude-opus-4-6"),
    }


@app.post("/api/settings")
def set_settings(body: SettingsBody):
    s = load_settings()
    if body.api_key is not None:
        s["api_key"] = body.api_key.strip()
    if body.model is not None:
        s["model"] = body.model
    save_settings(s)
    return {"ok": True}


# ========== text -> scene -> SVG (existing) ==========

@app.post("/api/generate")
def api_generate(body: GenerateBody):
    api_key = get_api_key(body.api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="No Anthropic API key configured. Add one in Settings.")
    try:
        scene = generate_scene(body.prompt, api_key=api_key, model=get_model(body.model))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Claude error: {e}")
    mn, mx = scene_bounds(scene)
    scene.setdefault("_meta", {})["bounds"] = {"min": list(mn), "max": list(mx)}
    return scene


@app.post("/api/render")
def api_render(body: RenderBody):
    svg = render_svg(body.scene, width=body.width, height=body.height)
    return Response(content=svg, media_type="image/svg+xml")


# ========== image -> SVG ==========

@app.post("/api/vectorize")
async def api_vectorize(
    file: UploadFile = File(...),
    mode: str = Form("auto"),
    colors: int = Form(6),
    simplify: float = Form(0.003),
    min_area: float = Form(40.0),
    ai_label: bool = Form(False),
    model: Optional[str] = Form(None),
    api_key: Optional[str] = Form(None),
):
    """Convert an uploaded image into an editable SVG.

    mode: "auto" | "line" | "color"
    """
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    try:
        if mode == "line":
            svg = vectorize_line_art(data, simplify=simplify, min_area=min_area)
        elif mode == "color":
            svg = vectorize_color(data, colors=colors, simplify=simplify, min_area=min_area)
        else:
            svg = vectorize_auto(data, mode="auto", colors=colors,
                                  simplify=simplify, min_area=min_area)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"vectorize failed: {e}")

    if ai_label:
        key = get_api_key(api_key)
        if key:
            svg = ai_label_svg(svg, data, api_key=key, model=get_model(model))

    return Response(content=svg, media_type="image/svg+xml")


# ========== CAD parts: upload / inspect / edit / mate / plan / combine / download ==========

@app.post("/api/cad/upload")
async def cad_upload(file: UploadFile = File(...), name: Optional[str] = Form(None)):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    fmt = format_of(file.filename or "")
    if fmt not in {*MESH_FORMATS, *DRAWING_FORMATS, "step", "stp", "iges", "igs"}:
        raise HTTPException(status_code=400, detail=f"unsupported format: .{fmt}")
    try:
        part = load_part_bytes(data, file.filename, name=name)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"failed to load: {e}")
    pid = _new_id()
    _PARTS[pid] = part
    return {"id": pid, **part.to_info()}


@app.get("/api/cad/parts")
def cad_parts():
    return [{"id": pid, **p.to_info()} for pid, p in _PARTS.items()]


@app.get("/api/cad/parts/{pid}")
def cad_get_part(pid: str):
    if pid not in _PARTS:
        raise HTTPException(status_code=404, detail="part not found")
    return {"id": pid, **_PARTS[pid].to_info()}


@app.delete("/api/cad/parts/{pid}")
def cad_delete_part(pid: str):
    _PARTS.pop(pid, None)
    return {"ok": True}


@app.post("/api/cad/edit")
def cad_edit(body: EditBody):
    if body.part_id not in _PARTS:
        raise HTTPException(status_code=404, detail="part not found")
    try:
        edit_properties(_PARTS[body.part_id], body.ops)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"edit failed: {e}")
    return {"id": body.part_id, **_PARTS[body.part_id].to_info()}


@app.post("/api/cad/mate")
def cad_mate(body: MateBody):
    # build a {name -> Part} map from the requested ids
    parts_by_name: dict[str, Part] = {}
    for name, pid in body.part_ids.items():
        if pid not in _PARTS:
            raise HTTPException(status_code=404, detail=f"part '{name}' (id={pid}) not found")
        parts_by_name[name] = _PARTS[pid]
    try:
        log = auto_mate(parts_by_name, body.mates)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"mate failed: {e}")
    return {
        "applied": log,
        "interference": check_interference(parts_by_name),
        "parts": {name: p.to_info() for name, p in parts_by_name.items()},
    }


@app.post("/api/cad/plan")
def cad_plan(body: PlanBody):
    api_key = get_api_key(body.api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="No API key configured.")
    # name map so the planner sees stable names
    parts_by_name: dict[str, Part] = {}
    for pid in body.part_ids:
        if pid not in _PARTS:
            raise HTTPException(status_code=404, detail=f"part {pid} not found")
        parts_by_name[_PARTS[pid].name] = _PARTS[pid]
    try:
        plan = plan_assembly(body.instruction, parts_by_name,
                             api_key=api_key, model=get_model(body.model))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"plan failed: {e}")
    result = {"plan": plan}
    if body.execute:
        try:
            log = execute_plan(plan, parts_by_name)
            result["executed"] = log
            result["parts"] = {name: p.to_info() for name, p in parts_by_name.items()}
            result["interference"] = check_interference(parts_by_name)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"execute failed: {e}")
    return result


@app.post("/api/cad/combine")
def cad_combine(body: CombineBody):
    parts = []
    for pid in body.part_ids:
        if pid not in _PARTS:
            raise HTTPException(status_code=404, detail=f"part {pid} not found")
        parts.append(_PARTS[pid])
    try:
        merged = combine(parts, name=body.name)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"combine failed: {e}")
    merged_id = _new_id()
    _PARTS[merged_id] = merged
    # also write to workspace for download
    out_path = WORKSPACE / f"{body.name}_{merged_id}.{body.format}"
    try:
        save_part(merged, str(out_path))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"export failed: {e}")
    return {
        "id": merged_id,
        "download_url": f"/api/cad/download/{merged_id}?format={body.format}",
        **merged.to_info(),
    }


@app.get("/api/cad/download/{pid}")
def cad_download(pid: str, format: str = "stl"):
    if pid not in _PARTS:
        raise HTTPException(status_code=404, detail="part not found")
    part = _PARTS[pid]
    try:
        data = save_part_bytes(part, format)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"serialize failed: {e}")
    mime_map = {
        "stl": "model/stl",
        "obj": "text/plain",
        "dxf": "application/dxf",
        "ply": "application/octet-stream",
        "glb": "model/gltf-binary",
    }
    media = mime_map.get(format, "application/octet-stream")
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{part.name}.{format}"'},
    )


# ---------- static frontend ----------

if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")

    @app.get("/")
    def index():
        return FileResponse(str(FRONTEND / "index.html"))


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8765"))
    uvicorn.run("main:app", host="127.0.0.1", port=port, reload=False)
