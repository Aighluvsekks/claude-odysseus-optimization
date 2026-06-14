# -*- coding: utf-8 -*-
"""Fold the bundled-lib component (docx/mammoth/SAX) into the main graph via their Odysseus consumers, then recluster + regenerate."""
import json, re
from pathlib import Path
from collections import defaultdict, Counter
import networkx as nx
from graphify.build import build_from_json
from graphify.cluster import cluster, score_all
from graphify.analyze import god_nodes, surprising_connections, suggest_questions
from graphify.report import generate
from graphify.export import to_json, to_obsidian, to_html

OUT = Path("graphify-out")
g = json.loads((OUT / "graph.json").read_text(encoding="utf-8"))
nodes = g["nodes"]; links = g["links"]
hyper = g.get("graph", {}).get("hyperedges", []) or g.get("hyperedges", [])
ids = {n["id"] for n in nodes}
existing = {frozenset((e["source"], e["target"])) for e in links}

new = []
def add(s, t, rel, score, note):
    if s not in ids or t not in ids or s == t: return False
    fk = frozenset((s, t))
    if fk in existing: return False
    existing.add(fk)
    new.append({"relation": rel, "confidence": "INFERRED", "source_file": "graphify-out/fold_libs.py",
                "source_location": None, "weight": 1.0, "source": s, "target": t,
                "confidence_score": score, "note": note})
    return True

# consumer -> bundled library root (lazy-loader dependency)
LIBROOT_DOCX = "c_users_user_odysseus_static_lib_docx_umd_min_js"
LIBROOT_MAMMOTH = "c_users_user_odysseus_static_lib_mammoth_browser_min_js"
bridges = [
    ("js_document_ensuredocx", LIBROOT_DOCX, "references", 0.85, "ensureDocx() lazy-loads the bundled docx library"),
    ("js_document_exportasdocx", LIBROOT_DOCX, "references", 0.85, "exportAsDocx() builds documents with the docx library"),
    ("js_documentlibrary_ensuremammoth", LIBROOT_MAMMOTH, "references", 0.85, "ensureMammoth() lazy-loads the bundled mammoth parser"),
]
added = sum(add(*b) for b in bridges)
# also bridge any *ensureDocx/exportAsDocx/ensureMammoth-like consumers found by label
labmap = defaultdict(list)
for n in nodes: labmap[n.get("label", "").lower()].append(n["id"])
for lab, root in [("ensuredocx()", LIBROOT_DOCX), ("exportasdocx()", LIBROOT_DOCX), ("ensuremammoth()", LIBROOT_MAMMOTH)]:
    for nid in labmap.get(lab, []):
        added += add(nid, root, "references", 0.85, f"{lab} -> bundled library")
print(f"lib-fold bridges added: {added}")
links += new

# rebuild + recluster
extraction = {"nodes": nodes, "edges": links, "hyperedges": hyper, "input_tokens": 0, "output_tokens": 0}
G = build_from_json(extraction)
communities = cluster(G)
cohesion = score_all(G, communities)
gods = god_nodes(G); surprises = surprising_connections(G, communities)

# component check
Gx = nx.Graph(); Gx.add_nodes_from(ids); Gx.add_edges_from((e["source"], e["target"]) for e in links)
comps = sorted(nx.connected_components(Gx), key=len, reverse=True)
print(f"reclustered: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, {len(communities)} communities")
print(f"components: {len(comps)} | top5 sizes: {[len(c) for c in comps[:5]]} | largest {100*len(comps[0])/G.number_of_nodes():.1f}%")

# auto-label by dominant dir
def root(sf):
    s = (sf or "").replace("\\", "/").lower()
    return "odysseus" if "odysseus" in s else "claude" if ".claude" in s else "aiproject" if ("industrial design" in s or "ai project" in s) else "other"
nroot = {n["id"]: root(n.get("source_file", "")) for n in nodes}
src = {n["id"]: (n.get("source_file") or "") for n in nodes}
def dirkey(sf):
    parts = [p for p in sf.replace("\\", "/").split("/") if p and ":" not in p and p.lower() not in ("c", "users", "user")]
    return (parts[-2] if len(parts) >= 2 else (parts[-1] if parts else ""))
labels = {}
for cid, members in communities.items():
    dirs = Counter(dirkey(src.get(m, "")) for m in members)
    top = dirs.most_common(1)[0][0] if dirs else ""
    nm = (top or nroot.get(members[0], "")).replace("_", " ").replace("-", " ").strip().title()
    labels[cid] = nm or f"Community {cid}"
seen = Counter()
for cid in sorted(communities, key=lambda c: -len(communities[c])):
    seen[labels[cid]] += 1
    if seen[labels[cid]] > 1: labels[cid] = f"{labels[cid]} {seen[labels[cid]]}"

questions = suggest_questions(G, communities, labels)
detection = {"total_files": 0, "total_words": 0, "files": {}}
report = generate(G, communities, cohesion, labels, gods, surprises, detection, {"input": 0, "output": 0}, ".", suggested_questions=questions)
(OUT / "GRAPH_REPORT.md").write_text(report, encoding="utf-8")
print("graph.json:", to_json(G, communities, str(OUT / "graph.json"), force=True))
(OUT / ".graphify_labels.json").write_text(json.dumps({str(k): v for k, v in labels.items()}, ensure_ascii=False), encoding="utf-8")
mc = {cid: len(m) for cid, m in communities.items()}
print("obsidian notes:", to_obsidian(G, communities, r"./graphify-obsidian", community_labels=labels, cohesion=cohesion))
to_html(G, communities, str(OUT / "graph.html"), community_labels=labels, member_counts=mc, node_limit=20000)
print("graph.html written")
