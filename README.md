# claude-odysseus-optimization

Cross-folder knowledge-graph integration and optimization for a multi-repo
developer environment (a Claude Code config tree, an Odysseus agent runtime, an
AI CAD project, and the NousResearch **Hermes Agent** runtime), built on top of
[graphify](https://pypi.org/project/graphifyy/).

A merged graphify graph of four independent codebases starts as **near-disconnected
islands** — AST extraction only sees within-language structural edges, so separate
repos (and a frontend vs its backend, or a doc vs the code it describes) never link.
These scripts add **honest, audited cross-folder bridges** and re-cluster, turning the
islands into one navigable map — now a single fully connected component.

> Paths and usernames in these files have been scrubbed (`~`, `./graphify-obsidian`,
> `USER`). The scripts document the method; they are not runnable as-is without the
> original `graphify-out/graph.json` (not published — it embeds private file paths).

## Scripts (`scripts/`)

| File | What it does |
|------|--------------|
| `optimize_integrate.py` | Drops degree-0 orphan nodes; adds **curated project-level bridges** (the same agent skill kept in two folders, skills → the repos they map, memory notes → the systems they describe) plus **filtered shared-symbol bridges** (meaningful labels only — generic `main`/`__init__`/`name` excluded to avoid a hairball). Re-clusters, auto-labels communities by dominant folder, regenerates report/graph/HTML/Obsidian. |
| `fold_libs.py` | Folds bundled minified libraries (docx/mammoth/SAX) into the graph via their lazy-loader consumers. |
| `fold_api.py` | Bridges the **frontend↔backend HTTP boundary** (frontend `fetch`/stream calls → backend routers) and a Go runtime → its README. This merge is what connects the two largest components. |
| `merge_hermes.py` | Adds **hermes-agent as a 4th codebase**: AST-extracts the Hermes Agent repo (Python/TS/Rust, free — no LLM), namespaces ids (`hermes__`), tags `source_file` so the root classifier sees it, and merges ~107k nodes into the master graph. Idempotent. |
| `connect_components.py` | Pulls every remaining isolated component into the giant one via **honest co-location edges** — markdown docs and small utility modules attach to a node already in the giant component sharing their directory (walking up the tree to the repo README). All `INFERRED`, never `EXTRACTED`. Takes connectivity to 100%. |

## Method

1. **Build** a merged graphify graph over all four roots (AST for code = free; LLM
   subagents for docs). New codebases (e.g. hermes-agent) are AST-extracted and merged
   incrementally — no re-build, no LLM cost.
2. **Diagnose** connectivity: count connected components, find which folders/halves
   are isolated and *why* (e.g. frontend and backend talk over HTTP, invisible to AST;
   markdown docs carry almost no structural edges, so each forms its own island).
3. **Bridge honestly**: every added edge is `INFERRED` with a `confidence_score` and a
   `note` explaining the inference. No invented `EXTRACTED` edges.
4. **Re-cluster** so bridges actually merge communities; auto-name clusters by dominant
   directory.
5. **Regenerate** all outputs.

## Results

| Metric | Before | 3 codebases (optimized) | 4 codebases (+hermes) |
|--------|--------|-------------------------|-----------------------|
| Codebases | 3 | 3 | **4** |
| Nodes | 16,344 | 16,306 (orphans pruned) | **122,966** |
| Edges | 29,523 | 29,715 | **234,017** |
| Largest connected component | 47.5% | 81.9% | **100.0%** |
| Communities | ~1,007 | ~964 | ~3,502 |

The 4th codebase is the NousResearch **Hermes Agent** runtime (~107k AST nodes,
84k of them Python). It is bridged into the existing three via honest curated edges
(Hermes runtime ↔ ARK/Odysseus runtimes, Hermes skill system ↔ Claude Code skills,
Hermes memory ↔ graphify knowledge graph) plus 199 shared-symbol bridges. A final
co-location pass (`connect_components.py`) attaches the last isolated docs and utility
modules to the giant component, taking it from **81.9% → 100.0%** — every edge added is
`INFERRED` with a confidence score and a note; no structural edges were invented.

### Before → after

Community-aggregated maps (one dot per community, sized by member count) of the full
**4-codebase** graph. **Blue** = connected to the giant component, **orange** = isolated
island. *Before* is the raw AST merge with every honest bridge removed — 1,342 components,
a giant ring of orange islands (the Hermes docs and utility modules). *After* applies the
curated, shared-symbol, and co-location bridges: a **single 100%-connected component**, no
orange left.

| Before (71.7% in giant component, 1,342 islands) | After (100.0%, 1 component) |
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
collisions are filtered out. The four codebases remain distinct communities; reaching a
100% connected component does not collapse them into one blob — it means every file is
reachable through a chain of *honest* edges (each `INFERRED`, scored, and noted). The
goal is an accurate, fully navigable map, not a forced one.
