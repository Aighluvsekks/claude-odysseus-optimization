# claude-odysseus-optimization

Cross-folder knowledge-graph integration and optimization for a multi-repo
developer environment (a Claude Code config tree, an Odysseus agent runtime, and the
NousResearch **Hermes Agent** runtime), built on top of
[graphify](https://pypi.org/project/graphifyy/).

A merged graphify graph of three independent codebases starts as **near-disconnected
islands** — AST extraction only sees within-language structural edges, so separate
repos (and a doc vs the code it describes) never link. These scripts add **honest,
audited cross-folder bridges** and re-cluster, turning the islands into one navigable
map — a single 100%-connected component.

> Paths and usernames in these files have been scrubbed (`~`, `./graphify-obsidian`,
> `USER`). The scripts document the method; they are not runnable as-is without the
> original `graphify-out/graph.json` (not published — it embeds private file paths).

## Scripts (`scripts/`)

| File | What it does |
|------|--------------|
| `optimize_integrate.py` | Drops degree-0 orphan nodes; adds **curated project-level bridges** (the same agent skill kept in two folders, skills → the repos they map, memory notes → the systems they describe) plus **filtered shared-symbol bridges** (meaningful labels only — generic `main`/`__init__`/`name` excluded to avoid a hairball). Re-clusters, auto-labels communities by dominant folder, regenerates report/graph/HTML/Obsidian. |
| `merge_dir.py` | Generic: AST-extract **any** folder (free, no LLM) and merge it into the master graph as a namespaced codebase — `merge_dir.py <path> <prefix> <root_tag>`. Idempotent. Used to add the Hermes Agent repo (~107k nodes, `hermes__`). |
| `merge_hermes.py` | Thin wrapper of the same method specialized to the Hermes Agent repo (kept for reference). |
| `connect_components.py` | Pulls every remaining isolated component into the giant one via **honest co-location edges** — markdown docs and small utility modules attach to a node already in the giant component sharing their directory (walking up the tree to the repo README). All `INFERRED`, never `EXTRACTED`. Takes connectivity to 100%. |
| `render_maps.py` | Renders the before/after community maps; derives *before* by stripping the bridge-script edges from the current graph. |

## Method

1. **Build** a merged graphify graph over all three roots (AST for code = free; LLM
   subagents for docs). New codebases (e.g. hermes-agent) are AST-extracted and merged
   incrementally with `merge_dir.py` — no re-build, no LLM cost.
2. **Diagnose** connectivity: count connected components, find which folders/halves
   are isolated and *why* (e.g. frontend and backend talk over HTTP, invisible to AST;
   markdown docs carry almost no structural edges, so each forms its own island).
3. **Bridge honestly**: every added edge is `INFERRED` with a `confidence_score` and a
   `note` explaining the inference. No invented `EXTRACTED` edges.
4. **Re-cluster** so bridges actually merge communities; auto-name clusters by dominant
   directory.
5. **Regenerate** all outputs.

## Results

Three codebases — a Claude Code config tree, an Odysseus agent runtime, and the
NousResearch **Hermes Agent** runtime (~107k AST nodes, the bulk of the graph):

| Metric | Raw AST merge | After honest bridges |
|--------|---------------|----------------------|
| Codebases | 3 | 3 |
| Nodes | 122,731 | 122,731 |
| Edges | ~231,800 | **233,594** |
| Connected components | 1,335 | **1** |
| Largest connected component | 71.9% | **100.0%** |
| Communities | — | ~3,680 |

Hermes is bridged into the other two via honest curated edges (Hermes runtime ↔
ARK/Odysseus runtimes, Hermes skill system ↔ Claude Code skills, Hermes memory ↔ graphify
knowledge graph) plus filtered shared-symbol bridges. A final co-location pass
(`connect_components.py`) attaches the last isolated docs and utility modules to the giant
component, taking it from **71.9% → 100.0%** — every edge added is `INFERRED` with a
confidence score and a note; no structural edges were invented.

### Before → after

Community-aggregated maps (one dot per community, sized by member count) of the full
**3-codebase** graph. **Blue** = connected to the giant component, **orange** = isolated
island. *Before* is the raw AST merge with every honest bridge removed — 1,335 components,
a giant ring of orange islands (the Hermes docs and utility modules). *After* applies the
curated, shared-symbol, and co-location bridges: a **single 100%-connected component**, no
orange left.

| Before (71.9% in giant component, 1,335 islands) | After (100.0%, 1 component) |
|---|---|
| ![before](assets/graph-before.png) | ![after](assets/graph-after.png) |

Rendered by [`scripts/render_maps.py`](scripts/render_maps.py) (labels/paths omitted) —
it derives *before* by stripping the bridge-script edges from the current graph, so both
maps share the same nodes and community colours.

See [`GRAPH_REPORT.md`](GRAPH_REPORT.md) for the post-optimization god nodes, surprising
cross-folder connections, and suggested questions.

## Honesty rules

Bridges are added only where a real (if non-structural) relationship exists — a runtime
HTTP dependency, the same file maintained in two places, a doc that documents a runtime,
package/directory **co-location**, or a genuinely shared named concept. Generic symbol
collisions are filtered out. The three codebases remain distinct communities; reaching a
100% connected component does not collapse them into one blob — it means every file is
reachable through a chain of *honest* edges (each `INFERRED`, scored, and noted). The
goal is an accurate, fully navigable map, not a forced one.
