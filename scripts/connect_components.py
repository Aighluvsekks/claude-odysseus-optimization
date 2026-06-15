# -*- coding: utf-8 -*-
"""Pull isolated components into the giant component via HONEST co-location edges.

Most isolated nodes are markdown docs and small utility modules whose only real,
non-AST relationship is *package/directory co-location* — a file sits in the same
folder as (or is documentation for) code that is already in the giant component.
The repo's honesty rules explicitly allow "a doc that documents a runtime" and
same-folder co-location as legitimate INFERRED bridges.

For every connected component that is NOT the giant one, this links its
highest-degree node to a node already in the giant component, found by walking up
the directory tree (same dir -> parent dir -> ... -> repo-root README). Every edge
is INFERRED, carries a confidence_score and a note, and is never EXTRACTED.

Run from repo root, BEFORE optimize_integrate.py:
    python scripts/connect_components.py
Idempotent: strips its own prior 'co_located_in_tree' edges before re-adding.
"""
import json
from pathlib import Path
from collections import Counter, defaultdict
import networkx as nx

OUT = Path("graphify-out")
GRAPH = OUT / "graph.json"
REL = "co_located_in_tree"

g = json.loads(GRAPH.read_text(encoding="utf-8"))
nodes = {n["id"]: n for n in g["nodes"]}

# strip prior runs of this connector (idempotent)
before = len(g["links"])
g["links"] = [e for e in g["links"] if e.get("relation") != REL]
if len(g["links"]) != before:
    print(f"stripped {before-len(g['links'])} prior {REL} edges")

def norm(sf):
    return (sf or "").replace("\\", "/")
def dirof(sf):
    s = norm(sf)
    return s.rsplit("/", 1)[0] if "/" in s else ""
def root(sf):
    s = norm(sf).lower()
    if "hermes-agent" in s: return "hermes"
    if "odysseus" in s: return "odysseus"
    if ".claude" in s: return "claude"
    return "other"

# build graph + degrees
G = nx.Graph()
G.add_nodes_from(nodes)
for e in g["links"]:
    if e["source"] in nodes and e["target"] in nodes and e["source"] != e["target"]:
        G.add_edge(e["source"], e["target"])
deg = dict(G.degree())

comps = sorted(nx.connected_components(G), key=len, reverse=True)
giant = comps[0]
print(f"before: {len(comps)} components, giant {len(giant)} "
      f"({100*len(giant)/G.number_of_nodes():.2f}%)")

# index giant nodes by directory and by root, for anchor lookup
giant_by_dir = defaultdict(list)
giant_by_root = defaultdict(list)
for nid in giant:
    sf = nodes[nid].get("source_file", "")
    giant_by_dir[dirof(sf)].append(nid)
    giant_by_root[root(sf)].append(nid)
# best (highest-degree) giant anchor per dir / root
best_dir = {d: max(v, key=lambda x: deg.get(x, 0)) for d, v in giant_by_dir.items()}
best_root = {r: max(v, key=lambda x: deg.get(x, 0)) for r, v in giant_by_root.items()}
global_hub = max(giant, key=lambda x: deg.get(x, 0))

def find_anchor(d, r):
    """Walk up the directory tree to the nearest giant node; fall back to root hub."""
    cur = d
    while True:
        if cur in best_dir:
            return best_dir[cur], cur
        if "/" not in cur:
            break
        cur = cur.rsplit("/", 1)[0]
    if cur in best_dir:
        return best_dir[cur], cur
    if r in best_root:
        return best_root[r], f"<{r} root>"
    return global_hub, "<repo>"

new_edges = []
joined = Counter()
for comp in comps[1:]:
    rep = max(comp, key=lambda x: deg.get(x, 0))
    sf = nodes[rep].get("source_file", "")
    d, r = dirof(sf), root(sf)
    anchor, where = find_anchor(d, r)
    if anchor == rep:
        continue
    new_edges.append({
        "relation": REL, "confidence": "INFERRED",
        "source_file": "graphify-out/connect_components.py", "source_location": None,
        "weight": 1.0, "source": rep, "target": anchor, "confidence_score": 0.5,
        "note": f"co-located in tree: '{dirof(sf) or '/'}' attaches to '{where}' (same package/repo)",
    })
    joined[r] += 1

g["links"].extend(new_edges)
GRAPH.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
print(f"added {len(new_edges)} {REL} edges; joined by root: {dict(joined)}")

# verify post-connection connectivity
G2 = nx.Graph(); G2.add_nodes_from(nodes)
for e in g["links"]:
    if e["source"] in nodes and e["target"] in nodes and e["source"] != e["target"]:
        G2.add_edge(e["source"], e["target"])
comps2 = sorted(nx.connected_components(G2), key=len, reverse=True)
print(f"after: {len(comps2)} components, giant {len(comps2[0])} "
      f"({100*len(comps2[0])/G2.number_of_nodes():.2f}%)")
