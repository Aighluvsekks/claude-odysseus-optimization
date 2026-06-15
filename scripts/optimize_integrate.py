# -*- coding: utf-8 -*-
"""Integrate cross-folder links + optimize the merged PC-map graph."""
import json, re, sys
from pathlib import Path
from collections import defaultdict, Counter
from graphify.build import build_from_json
from graphify.cluster import cluster, score_all
from graphify.analyze import god_nodes, surprising_connections, suggest_questions
from graphify.report import generate
from graphify.export import to_json, to_obsidian, to_html

OUT = Path("graphify-out")
g = json.loads((OUT / "graph.json").read_text(encoding="utf-8"))
nodes = g["nodes"]
links = g["links"]
hyperedges = g.get("graph", {}).get("hyperedges", []) or g.get("hyperedges", [])
ids = {n["id"] for n in nodes}

def root(sf):
    s = (sf or "").replace("\\", "/").lower()
    if "hermes-agent" in s or "/hermes/" in s: return "hermes"
    if "odysseus" in s: return "odysseus"
    if ".claude/" in s or s.startswith(".claude") or "/claude/" in s: return "claude"
    if "industrial design" in s or "ai project" in s: return "aiproject"
    return "other"
nroot = {n["id"]: root(n.get("source_file", "")) for n in nodes}

# ---- 1. drop orphan (degree-0) nodes ----
deg = Counter()
for e in links:
    deg[e["source"]] += 1; deg[e["target"]] += 1
orphans = {n["id"] for n in nodes if deg[n["id"]] == 0}
nodes = [n for n in nodes if n["id"] not in orphans]
ids = {n["id"] for n in nodes}
print(f"dropped {len(orphans)} orphan nodes -> {len(nodes)} nodes")

existing = set()
for e in links:
    existing.add(frozenset((e["source"], e["target"])))

new_edges = []
def add(s, t, rel, score, note=""):
    if s not in ids or t not in ids: return False
    if s == t: return False
    fk = frozenset((s, t))
    if fk in existing: return False
    existing.add(fk)
    conf = "EXTRACTED" if score >= 1.0 else "INFERRED"
    new_edges.append({"relation": rel, "confidence": conf, "source_file": "graphify-out/optimize_integrate.py",
                      "source_location": None, "weight": 1.0, "source": s, "target": t,
                      "confidence_score": score, "note": note})
    return True

# ---- 2. curated project-level cross-folder bridges ----
curated = [
    ("odysseus_skill", "claude_skill_odysseus", "semantically_similar_to", 0.95, "Same Odysseus agent skill, kept in both .claude and the repo"),
    ("odysseus_skill", "memory_project_odysseus_gpu_serve_odysseus", "references", 0.85, "Skill drives the Cookbook runtime the memory documents"),
    ("memory_project_odysseus_gpu_serve", "threat_model", "references", 0.70, "GPU-serve setup runs the system this threat model covers"),
    ("memory_project_odysseus_gpu_serve_odysseus", "roadmap", "references", 0.70, ""),
    ("memory_project_odysseus_gpu_serve_odysseus", "security", "references", 0.65, ""),
    ("graphify_skill", "readme_industrial_design", "references", 0.65, "graphify mapped this repo"),
    ("graphify_skill", "threat_model", "references", 0.60, "graphify mapped the Odysseus repo"),
    ("graphify_skill_knowledge_graph", "ark_readme", "semantically_similar_to", 0.80, "Persistent knowledge store vs ARK persistent memory"),
    ("memory_reference_rtk_install_rtk", "ark_readme", "semantically_similar_to", 0.75, "Token compression vs ARK cost-aware routing"),
    ("memory_feedback_graphify_always", "graphify_skill", "references", 0.85, ""),
    ("claude_md_graphify_policy", "graphify_skill", "references", 0.85, ""),
    ("industrial_design_skill", "graphify_skill", "references", 0.55, "Both Claude Code skills"),
    ("industrial_design_skill", "readme_industrial_design", "references", 0.80, "Skill ships with this project"),
    ("claude_md_graphify_skill", "graphify_skill", "semantically_similar_to", 0.85, ""),
    # ---- hermes-agent (4th codebase) cross-folder bridges ----
    ("hermes__readme", "ark_readme", "semantically_similar_to", 0.82, "Both self-hosted agent runtimes: Hermes Agent vs ARK runtime kernel"),
    ("hermes__agent_conversation_loop", "memory_project_odysseus_gpu_serve_odysseus", "semantically_similar_to", 0.72, "Hermes agent loop vs Odysseus Cookbook agent runtime"),
    ("hermes__readme", "odysseus_skill", "semantically_similar_to", 0.68, "Hermes is a remote agent you talk to; Odysseus skill drives a remote agent runtime"),
    ("hermes__agent_skill_bundles", "claude_skill_odysseus", "semantically_similar_to", 0.75, "Hermes skill system vs Claude Code agent skills - both file-based skill frameworks"),
    ("hermes__agent_skill_bundles", "graphify_skill", "semantically_similar_to", 0.65, "Hermes self-created skills vs Claude Code /graphify skill"),
    ("hermes__agent_memory_manager", "graphify_skill_knowledge_graph", "semantically_similar_to", 0.72, "Hermes persistent agent memory vs graphify persistent knowledge graph"),
]
c_added = sum(add(*c) for c in curated)
print(f"curated bridges added: {c_added}/{len(curated)}")

# ---- 3. filtered shared-symbol bridges (meaningful labels in >1 root) ----
GENERIC = set("main run get set close name type version url description files scripts none self this that data value index key item args kwargs result config options params response request error test setup teardown path repository tool file section".split())
def meaningful(l):
    if not l or l.startswith(".") or l.startswith("__"): return False
    core = re.sub(r"[^a-zA-Z0-9]", "", l)
    if len(core) < 5: return False
    if l.lower() in GENERIC: return False
    if re.search(r"\.(json|py|js|md|yml|yaml|txt|html)$", l, re.I): return False
    return True

lbl2ids = defaultdict(list)
for n in nodes:
    lbl2ids[n.get("label", "")].append(n["id"])
deg2 = Counter()
for e in links:
    deg2[e["source"]] += 1; deg2[e["target"]] += 1
sym_added = 0
for lbl, idlist in lbl2ids.items():
    if not meaningful(lbl): continue
    byroot = defaultdict(list)
    for i in idlist:
        if nroot[i] != "other": byroot[nroot[i]].append(i)
    if len(byroot) < 2: continue
    reps = {r: max(v, key=lambda x: deg2[x]) for r, v in byroot.items()}
    rs = list(reps)
    for a in range(len(rs)):
        for b in range(a + 1, len(rs)):
            if add(reps[rs[a]], reps[rs[b]], "semantically_similar_to", 0.65, f"shared symbol '{lbl}' across folders"):
                sym_added += 1
print(f"shared-symbol bridges added: {sym_added}")

links += new_edges
print(f"total edges now: {len(links)} (+{len(new_edges)})")

# ---- 4. rebuild, recluster, analyze ----
extraction = {"nodes": nodes, "edges": links, "hyperedges": hyperedges, "input_tokens": 0, "output_tokens": 0}
G = build_from_json(extraction)
communities = cluster(G)
cohesion = score_all(G, communities)
gods = god_nodes(G)
surprises = surprising_connections(G, communities)
print(f"reclustered: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, {len(communities)} communities")

# ---- 5. auto-label communities by dominant folder/dir ----
src = {n["id"]: (n.get("source_file") or "") for n in nodes}
def dirkey(sf):
    parts = [p for p in sf.replace("\\", "/").split("/") if p and ":" not in p]
    parts = [p for p in parts if p.lower() not in ("c", "users", "user")]
    return "/".join(parts[-2:-1]) or (parts[-1] if parts else "")
labels = {}
for cid, members in communities.items():
    dirs = Counter(dirkey(src.get(m, "")) for m in members)
    rootc = Counter(nroot.get(m, "?") for m in members)
    top = dirs.most_common(1)[0][0] if dirs else ""
    rt = rootc.most_common(1)[0][0]
    nm = (top or rt).replace("_", " ").replace("-", " ").strip().title()
    labels[cid] = nm if nm else f"Community {cid}"
# disambiguate dup names
seen = Counter()
for cid in sorted(communities, key=lambda c: -len(communities[c])):
    base = labels[cid]; seen[base] += 1
    if seen[base] > 1: labels[cid] = f"{base} {seen[base]}"

questions = suggest_questions(G, communities, labels)
detection = {"total_files": 0, "total_words": 0, "files": {}}
report = generate(G, communities, cohesion, labels, gods, surprises, detection, {"input": 0, "output": 0}, ".", suggested_questions=questions)
(OUT / "GRAPH_REPORT.md").write_text(report, encoding="utf-8")
wrote = to_json(G, communities, str(OUT / "graph.json"), force=True)
print("graph.json written:", wrote)
(OUT / ".graphify_labels.json").write_text(json.dumps({str(k): v for k, v in labels.items()}, ensure_ascii=False), encoding="utf-8")

# ---- 6. regenerate Obsidian vault + HTML views ----
mc = {cid: len(m) for cid, m in communities.items()}
n_notes = to_obsidian(G, communities, r"./graphify-obsidian", community_labels=labels, cohesion=cohesion)
print(f"Obsidian: {n_notes} notes")
to_html(G, communities, str(OUT / "graph.html"), community_labels=labels, member_counts=mc, node_limit=20000)
print("graph.html written")

# cross-folder edge count after
nroot2 = {n["id"]: nroot.get(n["id"], "other") for n in nodes}
cross = sum(1 for e in links if nroot2.get(e["source"]) not in (None, "other") and nroot2.get(e["target"]) not in (None, "other") and nroot2.get(e["source"]) != nroot2.get(e["target"]))
print(f"cross-folder edges now: {cross}")
print("REPORT + graph.json written")
