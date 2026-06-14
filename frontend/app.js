import { mountThree, updateThreeScene } from "/static/three-preview.js";

const $ = (id) => document.getElementById(id);
const qs = (sel, root = document) => root.querySelector(sel);
const qsa = (sel, root = document) => [...root.querySelectorAll(sel)];
const api = (path, opts = {}) =>
  fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });

let currentScene = null;
let currentSvg = null;        // last SVG rendered (for export)
let currentWorkflow = "generate";

// workspace of uploaded CAD parts
// { [id]: { id, name, kind, bounds, properties, stats, source_format } }
const cadParts = {};
let selectedPartId = null;

// ---------- top-level workflow switcher ----------
qsa(".wf").forEach((b) => {
  b.addEventListener("click", () => {
    qsa(".wf").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    currentWorkflow = b.dataset.wf;
    qsa(".wf-panel").forEach((p) => p.classList.toggle("hidden", p.dataset.wf !== currentWorkflow));
  });
});

// ---------- preview tabs ----------
qsa(".tab").forEach((t) => {
  t.addEventListener("click", () => {
    qsa(".tab").forEach((x) => x.classList.remove("active"));
    t.classList.add("active");
    qsa(".tab-content").forEach((c) => c.classList.add("hidden"));
    $("tab-" + t.dataset.tab).classList.remove("hidden");
    if (t.dataset.tab === "3d" && currentScene) updateThreeScene(currentScene);
  });
});

// ---------- settings modal ----------
$("btn-settings").addEventListener("click", async () => {
  const r = await api("/api/settings");
  const s = await r.json();
  $("model").value = s.model || "claude-opus-4-6";
  $("api-key").value = s.has_api_key ? "••••••••••••••••" : "";
  $("settings-modal").classList.remove("hidden");
});
$("btn-close-settings").addEventListener("click", () => $("settings-modal").classList.add("hidden"));
$("btn-save-settings").addEventListener("click", async () => {
  const raw = $("api-key").value.trim();
  const body = { model: $("model").value };
  if (raw && !raw.startsWith("•")) body.api_key = raw;
  const r = await api("/api/settings", { method: "POST", body: JSON.stringify(body) });
  $("settings-status").textContent = r.ok ? "Saved." : "Save failed.";
  setTimeout(() => ($("settings-status").textContent = ""), 1500);
});

// ---------- generic export (depends on current workflow + current tab) ----------
$("btn-export").addEventListener("click", () => {
  if (currentWorkflow === "generate" || currentWorkflow === "scan") {
    const svgEl = $("svg-host").querySelector("svg");
    if (svgEl) {
      const text = new XMLSerializer().serializeToString(svgEl);
      download("design.svg", text, "image/svg+xml");
    }
  }
  if (currentWorkflow === "assembly" && selectedPartId) {
    const fmt = $("cad-export-format").value;
    window.open(`/api/cad/download/${selectedPartId}?format=${fmt}`, "_blank");
  }
});

// ================== WORKFLOW 1: generate ==================

$("btn-generate").addEventListener("click", async () => {
  const prompt = $("prompt").value.trim();
  if (!prompt) return;
  $("status").textContent = "Generating with Claude…";
  $("btn-generate").disabled = true;
  try {
    const r = await api("/api/generate", { method: "POST", body: JSON.stringify({ prompt }) });
    if (!r.ok) {
      const err = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(err.detail || "Request failed");
    }
    loadScene(await r.json());
    $("status").textContent = "Ready.";
  } catch (e) {
    $("status").textContent = "Error: " + e.message;
  } finally {
    $("btn-generate").disabled = false;
  }
});

$("btn-rerender").addEventListener("click", () => {
  try { loadScene(JSON.parse($("scene-json").value)); }
  catch (e) { $("status").textContent = "Invalid JSON: " + e.message; }
});

$("btn-new").addEventListener("click", () => {
  $("prompt").value = "";
  $("scene-json").value = "";
  $("objects").innerHTML = "";
  $("svg-host").innerHTML = "";
  currentScene = null;
});

$("btn-export-scene").addEventListener("click", () => {
  if (!currentScene) return;
  download("scene.json", JSON.stringify(currentScene, null, 2), "application/json");
});

async function loadScene(scene) {
  currentScene = scene;
  $("scene-json").value = JSON.stringify(scene, null, 2);
  renderObjects(scene);
  const r = await api("/api/render", {
    method: "POST",
    body: JSON.stringify({ scene, width: 1200, height: 900 }),
  });
  const svgText = await r.text();
  $("svg-host").innerHTML = svgText;
  $("raw-host").textContent = svgText;
  currentSvg = svgText;
  if (!$("tab-3d").classList.contains("hidden")) updateThreeScene(scene);
}

function renderObjects(scene) {
  const host = $("objects");
  host.innerHTML = "";
  (scene.objects || []).forEach((o) => {
    const row = document.createElement("div");
    row.className = "object-row";
    row.innerHTML = `
      <span class="type">${o.type}</span>
      <span class="id">${o.id || ""}</span>
      <span class="swatch" style="background:${o.color || "#111"}"></span>
    `;
    host.appendChild(row);
  });
}

// ================== WORKFLOW 2: scan image ==================

$("btn-scan").addEventListener("click", async () => {
  const f = $("scan-file").files[0];
  if (!f) { $("scan-status").textContent = "Choose a file."; return; }
  const fd = new FormData();
  fd.append("file", f);
  fd.append("mode", $("scan-mode").value);
  fd.append("colors", $("scan-colors").value);
  fd.append("simplify", $("scan-simplify").value);
  fd.append("min_area", $("scan-min-area").value);
  fd.append("ai_label", $("scan-ai-label").checked ? "true" : "false");
  $("scan-status").textContent = "Tracing…";
  $("btn-scan").disabled = true;
  try {
    const r = await fetch("/api/vectorize", { method: "POST", body: fd });
    if (!r.ok) {
      const err = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(err.detail || "Request failed");
    }
    const svg = await r.text();
    $("svg-host").innerHTML = svg;
    $("raw-host").textContent = svg;
    currentSvg = svg;
    currentScene = null;
    // switch to SVG tab
    qsa(".tab").forEach((x) => x.classList.remove("active"));
    qs('.tab[data-tab="svg"]').classList.add("active");
    qsa(".tab-content").forEach((c) => c.classList.add("hidden"));
    $("tab-svg").classList.remove("hidden");
    $("scan-status").textContent = "Traced.";
  } catch (e) {
    $("scan-status").textContent = "Error: " + e.message;
  } finally {
    $("btn-scan").disabled = false;
  }
});

// ================== WORKFLOW 3: CAD assembly ==================

$("btn-cad-upload").addEventListener("click", async () => {
  const files = [...$("cad-file").files];
  if (!files.length) { $("cad-status").textContent = "Choose files."; return; }
  $("cad-status").textContent = `Uploading ${files.length}…`;
  try {
    for (const f of files) {
      const fd = new FormData();
      fd.append("file", f);
      const r = await fetch("/api/cad/upload", { method: "POST", body: fd });
      if (!r.ok) {
        const err = await r.json().catch(() => ({ detail: r.statusText }));
        throw new Error(err.detail || "upload failed");
      }
      const info = await r.json();
      cadParts[info.id] = info;
    }
    $("cad-status").textContent = "Loaded.";
    renderCadParts();
  } catch (e) {
    $("cad-status").textContent = "Error: " + e.message;
  }
});

function renderCadParts() {
  const host = $("cad-parts");
  host.innerHTML = "";
  const ids = Object.keys(cadParts);
  if (!ids.length) {
    host.innerHTML = '<p class="hint">No parts yet.</p>';
    renderCadEdit(null);
    return;
  }
  ids.forEach((id) => {
    const p = cadParts[id];
    const row = document.createElement("div");
    row.className = "part-row" + (id === selectedPartId ? " selected" : "");
    const sz = p.bounds?.size?.map((v) => v.toFixed(1)).join(" × ") || "";
    row.innerHTML = `
      <label class="check">
        <input type="checkbox" data-pid="${id}" class="part-select" ${p._checked ? "checked" : ""}/>
      </label>
      <div class="part-name">${p.name} <span class="muted">.${p.source_format}</span></div>
      <div class="part-dims muted">${sz} mm</div>
      <button class="small" data-action="focus" data-pid="${id}">Edit</button>
      <button class="small danger" data-action="del" data-pid="${id}">×</button>
    `;
    host.appendChild(row);
  });
  host.querySelectorAll("button[data-action]").forEach((b) => {
    b.addEventListener("click", async () => {
      const pid = b.dataset.pid;
      if (b.dataset.action === "del") {
        await fetch(`/api/cad/parts/${pid}`, { method: "DELETE" });
        delete cadParts[pid];
        if (selectedPartId === pid) selectedPartId = null;
      } else if (b.dataset.action === "focus") {
        selectedPartId = pid;
      }
      renderCadParts();
    });
  });
  host.querySelectorAll(".part-select").forEach((cb) => {
    cb.addEventListener("change", () => {
      cadParts[cb.dataset.pid]._checked = cb.checked;
    });
  });
  renderCadEdit(selectedPartId);
}

function renderCadEdit(pid) {
  const host = $("cad-edit");
  host.innerHTML = "";
  if (!pid || !cadParts[pid]) {
    host.innerHTML = '<p class="hint">Click Edit on a part to configure it.</p>';
    return;
  }
  const p = cadParts[pid];
  const props = p.properties || {};
  host.innerHTML = `
    <div class="edit-grid">
      <label>Name<input type="text" id="edit-name" value="${p.name}" /></label>
      <label>Color<input type="color" id="edit-color" value="${props.color || "#777777"}" /></label>
      <label>Material<input type="text" id="edit-material" value="${props.material || ""}" /></label>
      <label>Density (g/cm³)<input type="number" step="0.01" id="edit-density" value="${props.density_g_cm3 ?? 1}" /></label>
      <label>Translate X<input type="number" step="0.1" id="edit-dx" value="0" /></label>
      <label>Translate Y<input type="number" step="0.1" id="edit-dy" value="0" /></label>
      <label>Translate Z<input type="number" step="0.1" id="edit-dz" value="0" /></label>
      <label>Rotate X°<input type="number" step="1" id="edit-rx" value="0" /></label>
      <label>Rotate Y°<input type="number" step="1" id="edit-ry" value="0" /></label>
      <label>Rotate Z°<input type="number" step="1" id="edit-rz" value="0" /></label>
    </div>
    <div class="row">
      <button id="btn-apply-edit" class="primary">Apply</button>
      <button id="btn-center">Center on origin</button>
      <span id="edit-status" class="status"></span>
    </div>
    <p class="hint">Mass: ${props.mass_g ? props.mass_g.toFixed(2) + " g" : "—"} · Faces: ${p.stats?.faces ?? "—"} · Watertight: ${p.stats?.watertight ?? "—"}</p>
  `;
  $("btn-apply-edit").addEventListener("click", () => applyEdit(pid));
  $("btn-center").addEventListener("click", () => applyEdit(pid, [{ op: "center_on_origin" }]));
}

async function applyEdit(pid, extraOps) {
  const ops = extraOps || [];
  if (!extraOps) {
    const name = $("edit-name").value.trim();
    const color = $("edit-color").value;
    const material = $("edit-material").value.trim();
    const density = parseFloat($("edit-density").value);
    const dx = +$("edit-dx").value, dy = +$("edit-dy").value, dz = +$("edit-dz").value;
    const rx = +$("edit-rx").value, ry = +$("edit-ry").value, rz = +$("edit-rz").value;
    if (name && name !== cadParts[pid].name) ops.push({ op: "rename", value: name });
    if (color) ops.push({ op: "set_color", value: color });
    if (material) ops.push({ op: "set_material", value: material });
    if (!Number.isNaN(density)) ops.push({ op: "set_density", value: density });
    if (dx || dy || dz) ops.push({ op: "translate", dx, dy, dz });
    if (rx || ry || rz) ops.push({ op: "rotate", rx, ry, rz });
  }
  if (!ops.length) { $("edit-status").textContent = "Nothing to apply."; return; }
  $("edit-status").textContent = "Applying…";
  const r = await api("/api/cad/edit", {
    method: "POST",
    body: JSON.stringify({ part_id: pid, ops }),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    $("edit-status").textContent = "Error: " + err.detail;
    return;
  }
  const info = await r.json();
  cadParts[pid] = info;
  $("edit-status").textContent = "Applied.";
  renderCadParts();
}

// ---- AI-planned assembly ----

$("btn-cad-plan").addEventListener("click", async () => {
  const ids = Object.keys(cadParts).filter((id) => cadParts[id]._checked);
  if (!ids.length) { $("cad-status").textContent = "Check at least one part."; return; }
  const instruction = $("cad-instruction").value.trim();
  if (!instruction) { $("cad-status").textContent = "Describe the assembly first."; return; }
  $("cad-status").textContent = "Planning with Claude…";
  try {
    const r = await api("/api/cad/plan", {
      method: "POST",
      body: JSON.stringify({ instruction, part_ids: ids, execute: true }),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(err.detail || "plan failed");
    }
    const data = await r.json();
    $("cad-plan-output").classList.remove("hidden");
    $("cad-plan-output").textContent = JSON.stringify(data, null, 2);
    $("raw-host").textContent = JSON.stringify(data, null, 2);
    // refresh part infos
    if (data.parts) {
      Object.values(data.parts).forEach((info) => {
        const match = Object.values(cadParts).find((p) => p.name === info.name);
        if (match) Object.assign(match, info);
      });
    }
    renderCadParts();
    $("cad-status").textContent = `Done. ${data.executed?.mates?.length ?? 0} mates applied.`;
    if (data.interference?.length) {
      $("cad-status").textContent += ` ⚠ ${data.interference.length} interference.`;
    }
  } catch (e) {
    $("cad-status").textContent = "Error: " + e.message;
  }
});

// ---- manual mate modal ----

$("btn-cad-mate").addEventListener("click", () => {
  const ids = Object.keys(cadParts);
  if (ids.length < 2) { $("cad-status").textContent = "Upload at least 2 parts first."; return; }
  const fill = (sel) => {
    sel.innerHTML = "";
    ids.forEach((id) => {
      const o = document.createElement("option");
      o.value = id;
      o.textContent = cadParts[id].name;
      sel.appendChild(o);
    });
  };
  fill($("mate-target"));
  fill($("mate-reference"));
  $("mate-modal").classList.remove("hidden");
});

$("btn-mate-close").addEventListener("click", () => $("mate-modal").classList.add("hidden"));

$("btn-mate-apply").addEventListener("click", async () => {
  const tgtId = $("mate-target").value;
  const refId = $("mate-reference").value;
  if (tgtId === refId) { $("mate-status").textContent = "Choose two different parts."; return; }
  const tgtName = cadParts[tgtId].name;
  const refName = cadParts[refId].name;
  const align = $("mate-align").value ? $("mate-align").value.split(",") : [];
  const body = {
    part_ids: { [tgtName]: tgtId, [refName]: refId },
    mates: [{
      target: tgtName,
      reference: refName,
      target_face: $("mate-target-face").value,
      reference_face: $("mate-reference-face").value,
      gap: parseFloat($("mate-gap").value) || 0,
      align_axes: align,
    }],
  };
  $("mate-status").textContent = "Applying…";
  const r = await api("/api/cad/mate", { method: "POST", body: JSON.stringify(body) });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    $("mate-status").textContent = "Error: " + err.detail;
    return;
  }
  const data = await r.json();
  Object.values(data.parts || {}).forEach((info) => {
    const match = Object.values(cadParts).find((p) => p.name === info.name);
    if (match) Object.assign(match, info);
  });
  $("mate-status").textContent = `Done. t=${data.applied[0].translation.map((v) => v.toFixed(1)).join(", ")}`;
  renderCadParts();
});

// ---- combine + export ----

$("btn-cad-combine").addEventListener("click", async () => {
  const ids = Object.keys(cadParts).filter((id) => cadParts[id]._checked);
  if (ids.length < 1) { $("cad-combine-status").textContent = "Check at least one part."; return; }
  const name = $("cad-assembly-name").value.trim() || "assembly";
  const format = $("cad-export-format").value;
  $("cad-combine-status").textContent = "Combining…";
  const r = await api("/api/cad/combine", {
    method: "POST",
    body: JSON.stringify({ part_ids: ids, name, format }),
  });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }));
    $("cad-combine-status").textContent = "Error: " + err.detail;
    return;
  }
  const data = await r.json();
  cadParts[data.id] = data;
  selectedPartId = data.id;
  $("cad-combine-status").innerHTML = `Combined. <a href="${data.download_url}" target="_blank">Download ${name}.${format}</a>`;
  renderCadParts();
});

// ---------- init ----------
mountThree($("three-host"));

(async () => {
  try {
    const r = await api("/api/settings");
    const s = await r.json();
    if (!s.has_api_key) $("status").textContent = "No API key set — open Settings to add one.";
  } catch {}
})();

function download(filename, content, type) {
  const blob = new Blob([content], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}
