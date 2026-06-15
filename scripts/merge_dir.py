# -*- coding: utf-8 -*-
"""Generalized: AST-extract any folder (free, no LLM) and merge it into the master
graph as a namespaced codebase. Generalization of merge_hermes.py.

Usage (from repo root):
    python scripts/merge_dir.py <path> <prefix> <root_tag> [extra_skip,comma,sep]

  <path>      folder to ingest (absolute, or relative to repo root)
  <prefix>    id namespace, e.g. "nn__"  (ids become nn__<orig>)
  <root_tag>  source_file prefix the root() classifier keys on, e.g. "neural-network"

Idempotent: strips any prior nodes/links with <prefix> before re-merging.
"""
import json, shutil, sys
from pathlib import Path
from collections import Counter
from graphify.extract import collect_files, extract

if len(sys.argv) < 4:
    sys.exit("usage: merge_dir.py <path> <prefix> <root_tag> [extra_skip,...]")
TARGET = Path(sys.argv[1])
PREFIX = sys.argv[2]
ROOT_TAG = sys.argv[3].strip("/")
EXTRA_SKIP = set(filter(None, (sys.argv[4].split(",") if len(sys.argv) > 4 else [])))

OUT = Path("graphify-out")
GRAPH = OUT / "graph.json"
SKIP_PARTS = {".venv", ".git", "node_modules", "__pycache__", "site-packages",
              "dist", "build", ".pytest_cache", ".mypy_cache", ".ruff_cache",
              "venv", "env", ".tox", "target", "website", "assets"} | EXTRA_SKIP

def keep(p: Path) -> bool:
    return not any(part in SKIP_PARTS for part in p.parts)

all_files = collect_files(TARGET)
files = [f for f in all_files if keep(f.relative_to(TARGET) if f.is_absolute() else f)]
print(f"{ROOT_TAG} files: {len(all_files)} found, {len(files)} after skip-filter")
ex = extract(files, parallel=False)
hn, he = ex["nodes"], ex["edges"]
print(f"extracted: {len(hn)} nodes, {len(he)} edges (AST=free)")
print("top file types:", dict(Counter(Path(n.get('source_file','')).suffix for n in hn).most_common(8)))

def sf(s):
    s = (s or "").replace("\\", "/")
    return s if s.startswith(f"{ROOT_TAG}/") else f"{ROOT_TAG}/{s}"
for n in hn:
    n["id"] = PREFIX + str(n["id"])
    n["source_file"] = sf(n.get("source_file", ""))
for e in he:
    e["source"] = PREFIX + str(e["source"])
    e["target"] = PREFIX + str(e["target"])
    e["source_file"] = sf(e.get("source_file", ""))

g = json.loads(GRAPH.read_text(encoding="utf-8"))
shutil.copyfile(GRAPH, OUT / "graph.json.premerge.bak")
before_n, before_l = len(g["nodes"]), len(g["links"])
g["nodes"] = [n for n in g["nodes"] if not str(n["id"]).startswith(PREFIX)]
g["links"] = [e for e in g["links"]
              if not (str(e["source"]).startswith(PREFIX) or str(e["target"]).startswith(PREFIX))]
if len(g["nodes"]) != before_n:
    print(f"stripped prior {PREFIX} merge: -{before_n-len(g['nodes'])} nodes, -{before_l-len(g['links'])} links")

existing = {n["id"] for n in g["nodes"]}
add_n = [n for n in hn if n["id"] not in existing]
g["nodes"].extend(add_n)
all_ids = existing | {n["id"] for n in add_n}
add_l = [e for e in he if e["source"] in all_ids and e["target"] in all_ids]
g["links"].extend(add_l)

GRAPH.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
print(f"merged: +{len(add_n)} nodes -> {len(g['nodes'])}, +{len(add_l)} links -> {len(g['links'])}")
# show new node ids (useful for picking curated-bridge anchors)
print("new node ids:", [n["id"] for n in add_n][:30])
