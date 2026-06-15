# -*- coding: utf-8 -*-
"""Build hermes-agent nodes (AST, free) and merge them into the master graph.

Adds hermes-agent as a 4th codebase alongside claude / odysseus / obsidian.
Run from the repo root (claude-odysseus-optimizer/):

    python scripts/merge_hermes.py

Idempotent: re-running first strips any previously merged hermes__ nodes/links
before re-merging, so it will not double-count.
"""
import json, os, shutil, sys
from pathlib import Path
from collections import Counter
from graphify.extract import collect_files, extract

# hermes-agent cloned as a sibling of this repo; override with HERMES_DIR if elsewhere
HERMES = Path(os.environ.get("HERMES_DIR", "../hermes-agent"))
OUT = Path("graphify-out")
GRAPH = OUT / "graph.json"
PREFIX = "hermes__"
# directories we must never feed to the AST extractor
SKIP_PARTS = {".venv", ".git", "node_modules", "__pycache__", "site-packages",
              "dist", "build", ".pytest_cache", ".mypy_cache", ".ruff_cache",
              "venv", "env", ".tox", "target", "website", "assets"}

def keep(p: Path) -> bool:
    return not any(part in SKIP_PARTS for part in p.parts)

# ---- 1. collect + AST-extract hermes source (no LLM) ----
all_files = collect_files(HERMES)
files = [f for f in all_files if keep(f.relative_to(HERMES) if f.is_absolute() else f)]
print(f"hermes files: {len(all_files)} found, {len(files)} after skip-filter")
ex = extract(files, parallel=False)
hn, he = ex["nodes"], ex["edges"]
print(f"extracted: {len(hn)} nodes, {len(he)} edges, "
      f"tokens in/out={ex.get('input_tokens',0)}/{ex.get('output_tokens',0)} (AST=free)")
langs = Counter(Path(n.get("source_file", "")).suffix for n in hn)
print("top file types:", dict(langs.most_common(8)))

# ---- 2. namespace ids + tag source_file so root() classifier sees 'hermes-agent' ----
def sf(s):
    s = (s or "").replace("\\", "/")
    return s if s.startswith("hermes-agent/") else f"hermes-agent/{s}"
for n in hn:
    n["id"] = PREFIX + n["id"]
    n["source_file"] = sf(n.get("source_file", ""))
for e in he:
    e["source"] = PREFIX + e["source"]
    e["target"] = PREFIX + e["target"]
    e["source_file"] = sf(e.get("source_file", ""))

# ---- 3. load master graph, back up, strip any prior hermes merge ----
g = json.loads(GRAPH.read_text(encoding="utf-8"))
shutil.copyfile(GRAPH, OUT / "graph.json.premerge.bak")
before_n, before_l = len(g["nodes"]), len(g["links"])
g["nodes"] = [n for n in g["nodes"] if not str(n["id"]).startswith(PREFIX)]
g["links"] = [e for e in g["links"]
              if not (str(e["source"]).startswith(PREFIX) or str(e["target"]).startswith(PREFIX))]
if len(g["nodes"]) != before_n:
    print(f"stripped prior hermes merge: -{before_n-len(g['nodes'])} nodes, -{before_l-len(g['links'])} links")

# ---- 4. merge (dedup ids defensively) ----
existing_ids = {n["id"] for n in g["nodes"]}
added_nodes = [n for n in hn if n["id"] not in existing_ids]
g["nodes"].extend(added_nodes)
all_ids = existing_ids | {n["id"] for n in added_nodes}
added_links = [e for e in he if e["source"] in all_ids and e["target"] in all_ids]
g["links"].extend(added_links)

GRAPH.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
print(f"merged: +{len(added_nodes)} nodes -> {len(g['nodes'])}, "
      f"+{len(added_links)} links -> {len(g['links'])}")
print("graph.json written. Backup: graphify-out/graph.json.premerge.bak")
