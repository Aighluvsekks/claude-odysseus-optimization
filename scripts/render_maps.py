# -*- coding: utf-8 -*-
"""Render community-aggregated before/after maps of the merged graph.
No node labels or file paths are drawn -> safe to publish. Titles carry stats only."""
import json, math, sys
from pathlib import Path
from collections import defaultdict, Counter
import networkx as nx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
OUTDIR = ROOT / "assets"
OUTDIR.mkdir(exist_ok=True)

def load(path):
    g = json.loads(Path(path).read_text(encoding="utf-8"))
    nodes = g["nodes"]; links = g["links"]
    comm = {}
    for n in nodes:
        comm[n["id"]] = n.get("community", -1)
    # full graph for component analysis
    G = nx.Graph()
    G.add_nodes_from(n["id"] for n in nodes)
    G.add_edges_from((e["source"], e["target"]) for e in links)
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    giant = comps[0] if comps else set()
    return nodes, links, comm, G, comps, giant

def render(path, title_prefix, outfile):
    nodes, links, comm, G, comps, giant = load(path)
    n_nodes, n_edges = G.number_of_nodes(), G.number_of_edges()
    giant_pct = 100.0 * len(giant) / n_nodes if n_nodes else 0
    # community meta-graph
    members = defaultdict(list)
    for nid, c in comm.items():
        members[c].append(nid)
    meta = nx.Graph()
    for c, ms in members.items():
        in_giant = sum(1 for m in ms if m in giant)
        meta.add_node(c, size=len(ms), giant=(in_giant > len(ms) / 2))
    inter = Counter()
    for e in links:
        ca, cb = comm.get(e["source"]), comm.get(e["target"])
        if ca is not None and cb is not None and ca != cb:
            inter[frozenset((ca, cb))] += 1
    for pair, w in inter.items():
        a, b = tuple(pair)
        if meta.has_node(a) and meta.has_node(b):
            meta.add_edge(a, b, weight=w)

    pos = nx.spring_layout(meta, k=0.9 / math.sqrt(max(len(meta), 1)), iterations=60, seed=7, weight="weight")
    sizes = [12 + 9 * math.sqrt(meta.nodes[c]["size"]) for c in meta.nodes]
    colors = ["#2563eb" if meta.nodes[c]["giant"] else "#f59e0b" for c in meta.nodes]

    fig, ax = plt.subplots(figsize=(11, 11), dpi=130)
    fig.patch.set_facecolor("#0b0f17"); ax.set_facecolor("#0b0f17")
    ew = [0.15 + 0.5 * math.log1p(meta[a][b]["weight"]) for a, b in meta.edges]
    nx.draw_networkx_edges(meta, pos, ax=ax, edge_color="#33415540", width=ew)
    nx.draw_networkx_nodes(meta, pos, ax=ax, node_size=sizes, node_color=colors,
                           edgecolors="#0b0f17", linewidths=0.4, alpha=0.92)
    ax.set_title(f"{title_prefix}\n{n_nodes:,} nodes · {n_edges:,} edges · "
                 f"{len(comps)} components · largest {giant_pct:.1f}%",
                 color="#e5e7eb", fontsize=15, pad=16)
    ax.text(0.5, -0.03, "blue = connected to the giant component   ·   orange = isolated island"
            "   ·   node size ∝ community members", transform=ax.transAxes,
            ha="center", color="#9ca3af", fontsize=10)
    ax.axis("off")
    plt.tight_layout()
    fig.savefig(outfile, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {outfile.name}: {n_nodes} nodes, largest {giant_pct:.1f}%, {len(meta)} communities")

render(ROOT / "graphify-out" / "graph.json.bak", "BEFORE — merged graph, no cross-folder bridges", OUTDIR / "graph-before.png")
render(ROOT / "graphify-out" / "graph.json", "AFTER — cross-folder bridges + API-boundary fold", OUTDIR / "graph-after.png")
