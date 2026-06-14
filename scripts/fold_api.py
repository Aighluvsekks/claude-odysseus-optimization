# -*- coding: utf-8 -*-
"""Bridge Odysseus frontend<->backend over the HTTP API boundary, and ARK Go runtime<->its README. Merges the two big components. Then recluster + regenerate everything + print god nodes / surprises."""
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
labmap = defaultdict(list)
for n in nodes: labmap[n.get("label", "").lower()].append(n["id"])

new = []
def add(s, t, rel, score, note):
    if s not in ids or t not in ids or s == t: return False
    fk = frozenset((s, t))
    if fk in existing: return False
    existing.add(fk); new.append({"relation": rel, "confidence": "INFERRED",
        "source_file": "graphify-out/fold_api.py", "source_location": None, "weight": 1.0,
        "source": s, "target": t, "confidence_score": score, "note": note}); return True

A_ASSIST = "c_users_user_odysseus_routes_assistant_routes_py_apirouter"
A_AUTH   = "c_users_user_odysseus_routes_auth_routes_py_apirouter"
A_TOKEN  = "c_users_user_odysseus_routes_api_token_routes_py_apirouter"
A_CHATCTX= "routes_chat_helpers_build_chat_context"
ARK_RT   = "c_users_user_claude_skills_ark_pkg_runtime_agent_go"
ARK_DOC  = "ark_readme"
bridges = [
    ("js_assistant_fetchendpoints", A_ASSIST, "references", 0.80, "frontend fetches the assistant API routes over HTTP"),
    ("js_assistant_fetchjson", A_AUTH, "references", 0.70, "frontend API client hits authed backend routes"),
    ("js_chatstream_handleuicontrol", A_CHATCTX, "references", 0.75, "chat stream consumes the backend chat route"),
    ("c_users_user_odysseus_static_js_chatstream_js", A_CHATCTX, "references", 0.75, "chatStream.js streams from the chat endpoint"),
    ("c_users_user_odysseus_static_js_assistant_js", A_ASSIST, "references", 0.75, "assistant.js calls the assistant API"),
    (ARK_RT, ARK_DOC, "references", 0.85, "agent.go is the runtime the ARK README documents"),
    ("runtime_executor", ARK_DOC, "references", 0.80, "ARK Executor described by the README"),
]
added = sum(add(*b) for b in bridges)
# generalize: every frontend _fetch*/api* fn -> auth router (HTTP client dependency)
for lab, nids in labmap.items():
    if re.match(r"_?(fetch|api|post|get|load)\w*\(\)$", lab):
        for nid in nids:
            sf = next((n.get("source_file", "") for n in nodes if n["id"] == nid), "")
            if "static/js" in sf.replace("\\", "/"):
                added += add(nid, A_AUTH, "references", 0.6, "frontend HTTP call into backend API")
print(f"API-boundary bridges added: {added}")
links += new

extraction = {"nodes": nodes, "edges": links, "hyperedges": hyper, "input_tokens": 0, "output_tokens": 0}
G = build_from_json(extraction)
communities = cluster(G); cohesion = score_all(G, communities)
gods = god_nodes(G); surprises = surprising_connections(G, communities)
Gx = nx.Graph(); Gx.add_nodes_from(ids); Gx.add_edges_from((e["source"], e["target"]) for e in links)
comps = sorted(nx.connected_components(Gx), key=len, reverse=True)
print(f"reclustered: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges, {len(communities)} communities")
print(f"components: {len(comps)} | top5: {[len(c) for c in comps[:5]]} | largest {100*len(comps[0])/G.number_of_nodes():.1f}%")

def root(sf):
    s = (sf or "").replace("\\", "/").lower()
    return "odysseus" if "odysseus" in s else "claude" if ".claude" in s else "aiproject" if ("industrial design" in s or "ai project" in s) else "other"
nroot = {n["id"]: root(n.get("source_file", "")) for n in nodes}
src = {n["id"]: (n.get("source_file") or "") for n in nodes}
def dirkey(sf):
    p = [x for x in sf.replace("\\", "/").split("/") if x and ":" not in x and x.lower() not in ("c", "users", "user")]
    return p[-2] if len(p) >= 2 else (p[-1] if p else "")
labels = {}
for cid, members in communities.items():
    dirs = Counter(dirkey(src.get(m, "")) for m in members)
    top = dirs.most_common(1)[0][0] if dirs else ""
    labels[cid] = (top or nroot.get(members[0], "")).replace("_", " ").replace("-", " ").strip().title() or f"Community {cid}"
seen = Counter()
for cid in sorted(communities, key=lambda c: -len(communities[c])):
    seen[labels[cid]] += 1
    if seen[labels[cid]] > 1: labels[cid] = f"{labels[cid]} {seen[labels[cid]]}"

questions = suggest_questions(G, communities, labels)
report = generate(G, communities, cohesion, labels, gods, surprises, {"total_files": 0, "total_words": 0, "files": {}}, {"input": 0, "output": 0}, ".", suggested_questions=questions)
(OUT / "GRAPH_REPORT.md").write_text(report, encoding="utf-8")
print("graph.json:", to_json(G, communities, str(OUT / "graph.json"), force=True))
(OUT / ".graphify_labels.json").write_text(json.dumps({str(k): v for k, v in labels.items()}, ensure_ascii=False), encoding="utf-8")
mc = {cid: len(m) for cid, m in communities.items()}
print("obsidian notes:", to_obsidian(G, communities, r"./graphify-obsidian", community_labels=labels, cohesion=cohesion))
to_html(G, communities, str(OUT / "graph.html"), community_labels=labels, member_counts=mc, node_limit=20000)
print("graph.html written")
print("\n=== GOD NODES ===")
for n in gods[:10]: print(" ", n)
print("=== SURPRISES ===")
for s in surprises[:6]: print(" ", s)
