# claude-odysseus-optimization

Cross-folder knowledge-graph integration and optimization for a multi-repo
developer environment (a Claude Code config tree, an Odysseus agent runtime, and an
AI CAD project), built on top of [graphify](https://pypi.org/project/graphifyy/).

A merged graphify graph of three independent codebases starts as **near-disconnected
islands** — AST extraction only sees within-language structural edges, so separate
repos (and a frontend vs its backend) never link. These scripts add **honest,
audited cross-folder bridges** and re-cluster, turning the islands into one navigable map.

> Paths and usernames in these files have been scrubbed (`~`, `./graphify-obsidian`,
> `USER`). The scripts document the method; they are not runnable as-is without the
> original `graphify-out/graph.json` (not published — it embeds private file paths).

## Scripts (`scripts/`)

| File | What it does |
|------|--------------|
| `optimize_integrate.py` | Drops degree-0 orphan nodes; adds **curated project-level bridges** (the same agent skill kept in two folders, skills → the repos they map, memory notes → the systems they describe) plus **filtered shared-symbol bridges** (meaningful labels only — generic `main`/`__init__`/`name` excluded to avoid a hairball). Re-clusters, auto-labels communities by dominant folder, regenerates report/graph/HTML/Obsidian. |
| `fold_libs.py` | Folds bundled minified libraries (docx/mammoth/SAX) into the graph via their lazy-loader consumers. |
| `fold_api.py` | Bridges the **frontend↔backend HTTP boundary** (frontend `fetch`/stream calls → backend routers) and a Go runtime → its README. This merge is what connects the two largest components. |

## Method

1. **Build** a merged graphify graph over all three roots (AST for code = free; LLM
   subagents for docs).
2. **Diagnose** connectivity: count connected components, find which folders/halves
   are isolated and *why* (e.g. frontend and backend talk over HTTP, invisible to AST).
3. **Bridge honestly**: every added edge is `INFERRED` with a `confidence_score` and a
   `note` explaining the inference. No invented `EXTRACTED` edges.
4. **Re-cluster** so bridges actually merge communities; auto-name clusters by dominant
   directory.
5. **Regenerate** all outputs.

## Results

| Metric | Before | After |
|--------|--------|-------|
| Nodes | 16,344 | 16,306 (orphans pruned) |
| Edges | 29,523 | 29,715 |
| Largest connected component | 47.5% | **81.9%** |
| Communities | ~1,007 | ~964 |

### Before → after

Community-aggregated maps (one dot per community, sized by member count). **Blue** =
connected to the giant component, **orange** = isolated island. The two separate center
clusters in *before* are the frontend and backend halves; the API-boundary fold merges
them into one denser mass in *after*. The outer ring of orange singletons is genuinely
isolated one- and two-file utilities that no honest bridge touches.

| Before (45.7% in giant component) | After (81.9%) |
|---|---|
| ![before](assets/graph-before.png) | ![after](assets/graph-after.png) |

Rendered by [`scripts/render_maps.py`](scripts/render_maps.py) (labels/paths omitted).

See [`GRAPH_REPORT.md`](GRAPH_REPORT.md) for the post-optimization god nodes, surprising
cross-folder connections, and suggested questions.

## Honesty rules

Bridges are added only where a real (if non-structural) relationship exists — a runtime
HTTP dependency, the same file maintained in two places, a doc that documents a runtime,
or a genuinely shared named concept. Generic symbol collisions are filtered out. Three
codebases that are genuinely independent are left distinct; the goal is an accurate map,
not a forced blob.
