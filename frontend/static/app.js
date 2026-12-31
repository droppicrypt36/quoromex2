/* QUOROMEX 2.0 scientific dashboard.
 *
 * Every view reads from the live API. Nothing on screen is placeholder data:
 * when the backend has no records, the view says so.
 */
"use strict";

const API = "/api/v1";
const state = {
  apiKey: localStorage.getItem("quoromex.apiKey") || "",
  models: [],
  currentModel: null,
  lastSimulation: null,
  compounds: [],
};

const PLOT_LAYOUT = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#8699b5", family: "ui-monospace, Menlo, monospace", size: 11 },
  margin: { l: 58, r: 20, t: 28, b: 46 },
  xaxis: { gridcolor: "#22304a", zerolinecolor: "#22304a" },
  yaxis: { gridcolor: "#22304a", zerolinecolor: "#22304a" },
  legend: { orientation: "h", y: -0.2 },
  hovermode: "x unified",
};
const PLOT_CONFIG = { displayModeBar: false, responsive: true };
const SERIES_COLORS = { N: "#5ba8f5", S: "#f0b429", V: "#35d6a4", R: "#c39bf0" };

/* ---------------------------------------------------------------- utils */
const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, attrs = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
};
const fmt = (value, digits = 4) => {
  if (value === null || value === undefined) return "—";
  if (typeof value !== "number" || !Number.isFinite(value)) return String(value);
  if (value !== 0 && (Math.abs(value) < 1e-3 || Math.abs(value) >= 1e6)) return value.toExponential(2);
  return value.toFixed(digits).replace(/\.?0+$/, "") || "0";
};
const pct = (value) => (value === null || value === undefined ? "—" : `${(value * 100).toFixed(1)}%`);

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.apiKey) headers["X-API-Key"] = state.apiKey;
  const response = await fetch(`${API}${path}`, { ...options, headers });
  const text = await response.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = { raw: text }; }
  if (!response.ok) {
    const detail = body && body.detail ? body.detail : response.statusText;
    const error = new Error(typeof detail === "string" ? detail : JSON.stringify(detail, null, 2));
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return body;
}

function showError(container, error) {
  container.prepend(
    el("div", { class: "notice error" },
      el("strong", {}, `Request failed (${error.status || "network"}). `),
      el("span", { class: "mono small" }, error.message)
    )
  );
}

function evidenceBadge(level) {
  return el("span", { class: `badge ${level}` }, level.replace(/_/g, " "));
}

function loading(text = "working…") {
  return el("div", { class: "spinner" }, text);
}

/* --------------------------------------------------------------- routing */
const VIEWS = {};
let currentView = "overview";

function navigate(name) {
  if (!VIEWS[name]) return;
  currentView = name;
  for (const button of document.querySelectorAll("nav button")) {
    button.setAttribute("aria-current", button.dataset.view === name ? "page" : "false");
  }
  const main = $("main");
  main.innerHTML = "";
  location.hash = name;
  VIEWS[name](main);
}

/* -------------------------------------------------------------- overview */
VIEWS.overview = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "Overview"),
      el("p", {}, "Platform status, registered models and what each engine can actually do in this deployment.")
    )
  );
  const body = el("div", {}, loading("reading /health…"));
  root.append(body);

  try {
    const [health, models, runs] = await Promise.all([
      api("/health"),
      api("/biosim/models"),
      api("/biosim/results?limit=8").catch(() => ({ runs: [], count: 0 })),
    ]);
    state.models = models;
    body.innerHTML = "";

    const descriptors = health.engines.molecular.descriptor_backend;
    body.append(
      el("div", { class: "grid cols-4" },
        stat("Status", health.status, `v${health.version} · ${health.environment}`),
        stat("Database", health.database.reachable ? "reachable" : "unreachable", health.database.dialect),
        stat("BIO-SIM models", String(health.engines.biosim.registered_models), "registered in the model registry"),
        stat("Descriptor backend", descriptors.available ? descriptors.name : "unavailable",
             descriptors.available ? `v${descriptors.version}` : descriptors.install_hint || "")
      )
    );

    if (health.authentication.warning) {
      body.append(el("div", { class: "notice" }, health.authentication.warning));
    }
    if (!descriptors.available) {
      body.append(el("div", { class: "notice" },
        "Molecular descriptor endpoints return 503 until a chemistry toolkit is installed: ",
        el("code", { class: "mono" }, descriptors.install_hint || "pip install rdkit"),
        ". No descriptor values are approximated in the meantime."));
    }

    const engines = health.engines.molecular.interaction_engines || [];
    const unimplemented = engines.filter((e) => !e.implemented);
    if (unimplemented.length) {
      body.append(el("div", { class: "notice info" },
        `Interaction engines defined but not implemented: ${unimplemented.map((e) => e.name).join(", ")}. `,
        "The interface and record schema exist; calling them raises rather than returning a score."));
    }

    body.append(
      el("section", { class: "panel" },
        el("h3", {}, "Registered models"),
        table(
          ["Model", "Version", "Title", "Tags"],
          models.map((m) => [
            el("code", { class: "mono" }, m.model_id),
            m.version,
            m.title,
            (m.tags || []).join(", ") || "—",
          ])
        )
      )
    );

    body.append(
      el("section", { class: "panel" },
        el("h3", {}, "Recent simulation runs"),
        runs.count
          ? table(
              ["Run hash", "Model", "Stability", "Evidence", "Quantitative claim", "When"],
              runs.runs.map((r) => [
                el("code", { class: "mono small" }, r.run_hash.slice(0, 14)),
                r.model_id,
                el("span", { class: `badge ${r.stability_ok ? "ok" : "bad"}` }, r.stability_ok ? "ok" : "check"),
                evidenceBadge(r.weakest_evidence_level),
                el("span", { class: `badge ${r.quantitative_claim_supported ? "ok" : "warn"}` },
                   r.quantitative_claim_supported ? "permitted" : "exploratory"),
                new Date(r.created_at).toLocaleString(),
              ])
            )
          : el("p", { class: "muted" }, "No runs recorded yet. Run one in BIO-SIM LAB.")
      )
    );

    body.append(
      el("section", { class: "panel" },
        el("h3", {}, "Numerical environment (recorded with every run)"),
        el("pre", { class: "json" }, JSON.stringify(health.numerical_environment, null, 2))
      )
    );
  } catch (error) {
    body.innerHTML = "";
    showError(body, error);
  }
};

const stat = (label, value, sub) =>
  el("div", { class: "stat" },
    el("div", { class: "label" }, label),
    el("div", { class: "value" }, value),
    sub ? el("div", { class: "sub" }, sub) : null
  );

const table = (headers, rows) => {
  const thead = el("thead", {}, el("tr", {}, headers.map((h) => el("th", {}, h))));
  const tbody = el("tbody", {},
    rows.map((cells) => el("tr", {}, cells.map((c) => el("td", {}, c))))
  );
  return el("table", {}, thead, tbody);
};

/* ----------------------------------------------------------- BIO-SIM LAB */
VIEWS.biosim = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "BIO-SIM LAB"),
      el("p", {}, "Integrate an abstract model of population, signal and response dynamics. Every parameter declares a unit and an evidence level, and the result states whether it can support a quantitative biological claim.")
    )
  );

  const controls = el("section", { class: "panel" }, el("h3", {}, "Model"), loading("loading registry…"));
  const output = el("div", {});
  root.append(controls);

  let models = state.models;
  if (!models.length) {
    try { models = state.models = await api("/biosim/models"); }
    catch (error) { controls.innerHTML = ""; showError(controls, error); return; }
  }

  const modelSelect = el("select", { id: "model-select" },
    models.map((m) => el("option", { value: m.model_id }, `${m.title} — ${m.model_id}`))
  );
  const paramBox = el("div", { class: "grid cols-4" });
  const icBox = el("div", { class: "grid cols-3" });
  const describeBox = el("div", {});
  // Declared before first use: the solver and initial-condition panels below
  // call field() while building, so a later `const` would be in the temporal
  // dead zone and throw as soon as this view opened.
  const field = (label, input) => el("div", { class: "field" }, el("label", {}, label), input);

  controls.innerHTML = "";
  controls.append(
    el("h3", {}, "Model"),
    el("div", { class: "field" }, modelSelect),
    describeBox
  );

  const settings = el("section", { class: "panel" },
    el("h3", {}, "Initial conditions and solver"),
    icBox,
    el("div", { class: "grid cols-4", style: "margin-top:14px" },
      field("Duration (h)", el("input", { id: "duration", type: "number", value: "48", min: "0.001", step: "1" })),
      field("Output points", el("input", { id: "npoints", type: "number", value: "481", min: "2", step: "1" })),
      field("Method", el("select", { id: "method" },
        ["LSODA", "RK45", "Radau", "BDF", "DOP853"].map((m) => el("option", { value: m }, m)))),
      field("Relative tolerance", el("input", { id: "rtol", type: "text", value: "1e-8" }))
    )
  );
  const paramPanel = el("section", { class: "panel" }, el("h3", {}, "Parameters"), paramBox);
  const actions = el("div", { class: "row", style: "margin-bottom:18px" },
    el("button", { class: "action", id: "run" }, "Run simulation"),
    el("button", { class: "ghost", id: "sensitivity" }, "Local sensitivity"),
    el("button", { class: "ghost", id: "scenarios" }, "Compare quenching scenarios"),
    el("button", { class: "ghost", id: "csv" }, "Export CSV")
  );
  root.append(settings, paramPanel, actions, output);

  async function loadModel(modelId) {
    paramBox.innerHTML = "";
    icBox.innerHTML = "";
    describeBox.innerHTML = "";
    describeBox.append(loading());
    const description = await api(`/biosim/models/${encodeURIComponent(modelId)}`);
    state.currentModel = description;
    describeBox.innerHTML = "";
    describeBox.append(
      el("p", { class: "small muted" }, description.description),
      el("div", { class: "small muted mono" },
        `states: ${description.state_variables.join(", ")} · algebraic: ${description.algebraic_quantities.join(", ") || "none"} · components: ${description.components.map((c) => c.component_id).join(" + ")}`)
    );
    for (const name of description.state_variables) {
      icBox.append(field(`${name}(0)`, el("input", {
        id: `ic-${name}`, type: "number", step: "any",
        value: name === description.state_variables[0] ? "0.01" : "0",
      })));
    }
    for (const spec of description.parameters) {
      const input = el("input", { id: `p-${spec.name}`, type: "number", step: "any", value: String(spec.default ?? "") });
      paramBox.append(
        el("div", { class: "field" },
          el("label", { for: `p-${spec.name}` }, `${spec.name} [${spec.unit}]`),
          input,
          el("div", { class: "hint", title: spec.description },
            `${spec.minimum ?? "-inf"} … ${spec.maximum ?? "inf"}`)
        )
      );
    }
  }

  function collect() {
    const description = state.currentModel;
    const initial_conditions = {};
    for (const name of description.state_variables) {
      initial_conditions[name] = Number($(`#ic-${name}`).value);
    }
    const parameters = {};
    for (const spec of description.parameters) {
      const raw = $(`#p-${spec.name}`).value;
      if (raw !== "") parameters[spec.name] = Number(raw);
    }
    return {
      model_id: description.model_id,
      initial_conditions,
      parameters,
      settings: {
        duration: Number($("#duration").value),
        n_points: Number($("#npoints").value),
        method: $("#method").value,
        rtol: Number($("#rtol").value),
        atol: 1e-10,
      },
    };
  }

  async function withBusy(button, fn) {
    const label = button.textContent;
    button.disabled = true;
    button.textContent = "running…";
    output.innerHTML = "";
    try { await fn(); }
    catch (error) { showError(output, error); }
    finally { button.disabled = false; button.textContent = label; }
  }

  $("#run", actions).addEventListener("click", (event) => withBusy(event.target, async () => {
    const payload = { ...collect(), include_series: true, persist: true };
    const result = await api("/biosim/simulations", { method: "POST", body: JSON.stringify(payload) });
    state.lastSimulation = result;
    renderSimulation(output, result);
  }));

  $("#sensitivity", actions).addEventListener("click", (event) => withBusy(event.target, async () => {
    const base = collect();
    const metric = state.currentModel.state_variables.includes("V") ? "final_V" : `final_${state.currentModel.state_variables[0]}`;
    const report = await api("/biosim/sensitivity", {
      method: "POST",
      body: JSON.stringify({ ...base, metric, relative_step: 0.05 }),
    });
    renderSensitivity(output, report);
  }));

  $("#scenarios", actions).addEventListener("click", (event) => withBusy(event.target, async () => {
    const base = collect();
    const hasQ = state.currentModel.parameters.some((p) => p.name === "q");
    const scenarios = hasQ
      ? [
          { name: "quenching 25%", parameters: { q: 0.25 }, description: "exploratory in-silico efficacy" },
          { name: "quenching 50%", parameters: { q: 0.5 }, description: "exploratory in-silico efficacy" },
          { name: "quenching 90%", parameters: { q: 0.9 }, description: "exploratory in-silico efficacy" },
        ]
      : [
          { name: "signal turnover x2", parameters: { delta: (base.parameters.delta ?? 0.3) * 2 } },
          { name: "threshold x2", parameters: { Ks: (base.parameters.Ks ?? 0.5) * 2 } },
        ];
    const comparison = await api("/biosim/scenarios/compare", {
      method: "POST",
      body: JSON.stringify({ ...base, scenarios, include_series: true }),
    });
    renderComparison(output, comparison, hasQ);
  }));

  $("#csv", actions).addEventListener("click", (event) => withBusy(event.target, async () => {
    const payload = { ...collect(), include_series: true, persist: false };
    const headers = { "Content-Type": "application/json" };
    if (state.apiKey) headers["X-API-Key"] = state.apiKey;
    const response = await fetch(`${API}/biosim/simulations/export.csv`, {
      method: "POST", headers, body: JSON.stringify(payload),
    });
    if (!response.ok) throw Object.assign(new Error(await response.text()), { status: response.status });
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = el("a", { href: url, download: `quoromex_${payload.model_id}.csv` });
    document.body.append(link); link.click(); link.remove();
    URL.revokeObjectURL(url);
    output.append(el("div", { class: "notice good" },
      "CSV downloaded. Its header carries the model id, run hash, parameters with units and evidence levels, and the software versions used."));
  }));

  modelSelect.addEventListener("change", () => loadModel(modelSelect.value).catch((e) => showError(describeBox, e)));
  await loadModel(models[0].model_id);
};

function renderSimulation(root, result) {
  root.innerHTML = "";
  const claimOk = result.quantitative_biological_claim_supported;
  root.append(
    el("div", { class: `notice ${claimOk ? "good" : ""}` },
      el("strong", {}, claimOk ? "Calibrated parameters. " : "Exploratory run. "),
      result.interpretation_notice)
  );

  if (!result.stability.ok) {
    root.append(el("div", { class: "notice error" },
      el("strong", {}, "Numerical warnings: "),
      el("ul", { class: "clean" }, result.stability.warnings.map((w) => el("li", {}, w)))));
  }

  root.append(
    el("div", { class: "grid cols-4" },
      stat("Run hash", result.run_hash.slice(0, 12), "sha256 of model + inputs"),
      stat("Solver", result.settings.method, result.solver_message),
      stat("Stability", result.stability.ok ? "ok" : "check warnings", `max |value| ${fmt(result.stability.max_abs_value, 3)}`),
      stat("Weakest evidence", result.evidence_level.replace(/_/g, " "), claimOk ? "quantitative claims permitted" : "model behaviour only")
    )
  );

  const plot = el("div", { class: "chart", id: "sim-plot" });
  root.append(el("section", { class: "panel" }, el("h3", {}, "Time series"), plot));

  const traces = [];
  for (const [name, values] of Object.entries(result.states || {})) {
    traces.push({ x: result.time, y: values, name, mode: "lines", line: { width: 2, color: SERIES_COLORS[name] } });
  }
  for (const [name, values] of Object.entries(result.algebraic || {})) {
    traces.push({ x: result.time, y: values, name: `${name} (algebraic)`, mode: "lines",
                  line: { width: 2, dash: "dot", color: SERIES_COLORS[name] }, yaxis: "y2" });
  }
  Plotly.newPlot(plot, traces, {
    ...PLOT_LAYOUT,
    xaxis: { ...PLOT_LAYOUT.xaxis, title: "time (h)" },
    yaxis: { ...PLOT_LAYOUT.yaxis, title: "state (a.u.)" },
    yaxis2: { ...PLOT_LAYOUT.yaxis, title: "R (dimensionless)", overlaying: "y", side: "right", range: [0, 1.05] },
  }, PLOT_CONFIG);

  root.append(
    el("section", { class: "panel" },
      el("h3", {}, "Summary"),
      table(["Variable", "Final", "Max", "Min", "Time of max (h)"],
        Object.entries(result.summary).map(([name, s]) => [
          el("code", { class: "mono" }, name), fmt(s.final), fmt(s.max), fmt(s.min), fmt(s.time_of_max, 2),
        ]))
    ),
    el("section", { class: "panel" },
      el("h3", {}, "Parameters as recorded"),
      table(["Parameter", "Value", "Unit", "Evidence", "Source"],
        Object.entries(result.parameters).map(([name, p]) => [
          el("code", { class: "mono" }, name), fmt(p.value), p.unit,
          evidenceBadge(p.provenance.evidence_level), el("span", { class: "small muted" }, p.provenance.source),
        ]))
    )
  );
  if (result.persisted_run_id) {
    root.append(el("p", { class: "muted small mono" }, `recorded as run ${result.persisted_run_id}`));
  }
}

function renderSensitivity(root, report) {
  root.innerHTML = "";
  root.append(
    el("div", { class: "notice info" }, report.notice),
    el("div", { class: "grid cols-3" },
      stat("Metric", report.metric, `baseline ${fmt(report.baseline_metric)}`),
      stat("Perturbation", pct(report.relative_step), report.method),
      stat("Skipped", String(report.skipped_parameters.length), report.skipped_parameters.join(", ") || "none")
    )
  );
  const plot = el("div", { class: "chart small", id: "sens-plot" });
  root.append(el("section", { class: "panel" }, el("h3", {}, "Elasticity by parameter"), plot));
  const entries = report.entries;
  Plotly.newPlot(plot, [{
    type: "bar",
    orientation: "h",
    x: entries.map((e) => e.normalised_sensitivity).reverse(),
    y: entries.map((e) => e.parameter).reverse(),
    marker: { color: entries.map((e) => (e.normalised_sensitivity >= 0 ? "#35d6a4" : "#f06565")).reverse() },
  }], {
    ...PLOT_LAYOUT,
    xaxis: { ...PLOT_LAYOUT.xaxis, title: "relative change in metric per relative change in parameter" },
    margin: { l: 80, r: 20, t: 10, b: 50 },
  }, PLOT_CONFIG);

  root.append(
    el("section", { class: "panel" },
      el("h3", {}, "Finite differences"),
      table(["Parameter", "Unit", "Baseline", "Metric low", "Metric high", "Elasticity"],
        entries.map((e) => [
          el("code", { class: "mono" }, e.parameter), e.unit, fmt(e.baseline_value),
          fmt(e.metric_low), fmt(e.metric_high),
          el("strong", {}, fmt(e.normalised_sensitivity, 3)),
        ]))
    )
  );
}

function renderComparison(root, comparison, hasQ) {
  root.innerHTML = "";
  root.append(el("div", { class: "notice info" }, comparison.notice));
  if (hasQ) {
    root.append(el("div", { class: "notice" },
      "The quenching efficacy q is a dimensionless exploratory knob, not a measured potency. "
      + "Turning a predicted affinity into q requires a documented calibration through the Discovery Bridge."));
  }

  const names = Object.keys(comparison.metric_table);
  const metrics = comparison.metrics;
  root.append(
    el("section", { class: "panel" },
      el("h3", {}, "Metric comparison"),
      table(["Scenario", ...metrics, "vs baseline"],
        names.map((name) => [
          name === comparison.baseline ? el("strong", {}, `${name} (baseline)`) : name,
          ...metrics.map((m) => fmt(comparison.metric_table[name][m])),
          el("span", { class: "mono small" },
            metrics.map((m) => {
              const rel = comparison.relative_to_baseline[name][m];
              return rel === null ? "—" : `${m}: ${(rel * 100).toFixed(1)}%`;
            }).join("  ")),
        ]))
    )
  );

  if (comparison.series) {
    const plot = el("div", { class: "chart", id: "cmp-plot" });
    root.append(el("section", { class: "panel" }, el("h3", {}, "Response trajectories"), plot));
    const variable = comparison.series[names[0]].V ? "V" : Object.keys(comparison.series[names[0]]).find((k) => k !== "time");
    const traces = names.map((name) => ({
      x: comparison.series[name].time,
      y: comparison.series[name][variable],
      name,
      mode: "lines",
      line: { width: 2 },
    }));
    Plotly.newPlot(plot, traces, {
      ...PLOT_LAYOUT,
      xaxis: { ...PLOT_LAYOUT.xaxis, title: "time (h)" },
      yaxis: { ...PLOT_LAYOUT.yaxis, title: `${variable} (a.u.)` },
    }, PLOT_CONFIG);
  }

  root.append(el("section", { class: "panel" }, el("h3", {}, "Runs"),
    el("pre", { class: "json" }, JSON.stringify(comparison.runs, null, 2))));
}

/* ------------------------------------------------------ molecular explorer */
VIEWS.molecular = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "Molecular Explorer"),
      el("p", {}, "Chemical records with provenance, RDKit descriptors and structural similarity search. Descriptors are labelled as predictions, because that is what a computed descriptor is.")
    )
  );

  const backendBox = el("div", {});
  const listBox = el("section", { class: "panel" }, el("h3", {}, "Compounds"), loading());
  const detailBox = el("div", {});

  const searchInput = el("input", { placeholder: "name contains…", id: "cmp-search" });
  const smilesInput = el("input", { placeholder: "e.g. CC1=CC(=O)OC1", id: "desc-smiles" });
  const analytics = el("section", { class: "panel" },
    el("h3", {}, "Ad-hoc descriptor calculation"),
    el("div", { class: "grid cols-2" },
      el("div", { class: "field" }, el("label", {}, "SMILES"), smilesInput,
        el("div", { class: "hint" }, "Nothing is stored; the structure is parsed by the toolkit and rejected if invalid.")),
      el("div", { class: "field" }, el("label", {}, " "),
        el("div", { class: "row" },
          el("button", { class: "action", id: "desc-run" }, "Compute descriptors"),
          el("button", { class: "ghost", id: "sim-run" }, "Find similar stored compounds")))
    ),
    el("div", { id: "desc-out" })
  );

  const addForm = el("section", { class: "panel" },
    el("h3", {}, "Register a compound"),
    el("div", { class: "grid cols-2" },
      el("div", { class: "field" }, el("label", {}, "Name"), el("input", { id: "new-name" })),
      el("div", { class: "field" }, el("label", {}, "SMILES"), el("input", { id: "new-smiles" })),
      el("div", { class: "field" }, el("label", {}, "Source (required)"),
        el("input", { id: "new-source", placeholder: "database, dataset or submitter" }),
        el("div", { class: "hint" }, "A record without a source cannot be created.")),
      el("div", { class: "field" }, el("label", {}, "Evidence level"),
        el("select", { id: "new-evidence" },
          ["literature_reported", "predicted", "assumed", "calibrated", "experimental"]
            .map((v) => el("option", { value: v }, v.replace(/_/g, " "))))),
      el("div", { class: "field" }, el("label", {}, "Origin"),
        el("select", { id: "new-origin" },
          ["unknown", "natural_product", "semi_synthetic", "synthetic"].map((v) => el("option", { value: v }, v)))),
      el("div", { class: "field" }, el("label", {}, "Source organism"), el("input", { id: "new-organism" }))
    ),
    el("div", { class: "row" }, el("button", { class: "action", id: "new-save" }, "Create compound")),
    el("div", { id: "new-out" })
  );

  root.append(backendBox,
    el("section", { class: "panel" }, el("h3", {}, "Search"),
      el("div", { class: "row" }, searchInput, el("button", { class: "ghost", id: "cmp-reload" }, "Search"))),
    listBox, detailBox, analytics, addForm);

  try {
    const backend = await api("/molecular/analytics/backend");
    const d = backend.descriptors;
    backendBox.append(el("div", { class: `notice ${d.available ? "good" : ""}` },
      d.available
        ? `Descriptor backend ${d.name} ${d.version} available: ${d.capabilities.join(", ")}.`
        : `No descriptor backend. Install with ${d.install_hint}. Descriptor endpoints return 503 until then.`));
  } catch (error) { showError(backendBox, error); }

  async function reload() {
    listBox.innerHTML = "";
    listBox.append(el("h3", {}, "Compounds"), loading());
    const search = searchInput.value.trim();
    const data = await api(`/molecules?limit=200${search ? `&search=${encodeURIComponent(search)}` : ""}`);
    state.compounds = data.molecules;
    listBox.innerHTML = "";
    listBox.append(el("h3", {}, `Compounds (${data.count})`));
    if (!data.count) {
      listBox.append(el("p", { class: "muted" }, "No compounds stored yet. Register one below."));
      return;
    }
    listBox.append(table(
      ["Name", "MW (g/mol)", "Class", "Origin", "Evidence", "InChIKey", ""],
      data.molecules.map((m) => [
        m.name, fmt(m.molecular_weight, 2), m.chemical_class, m.origin,
        evidenceBadge(m.evidence_level),
        el("code", { class: "mono small" }, m.inchikey || "—"),
        el("button", { class: "ghost", onclick: () => openDetail(m.id) }, "details"),
      ])
    ));
  }

  async function openDetail(id) {
    detailBox.innerHTML = "";
    detailBox.append(el("section", { class: "panel" }, loading()));
    const data = await api(`/molecules/${id}`);
    detailBox.innerHTML = "";
    const props = data.properties[0];
    detailBox.append(
      el("section", { class: "panel" },
        el("h3", {}, `${data.name}`),
        el("p", { class: "mono small" }, data.smiles),
        el("div", { class: "grid cols-3" },
          stat("Molecular weight", fmt(data.molecular_weight, 2), "g/mol"),
          stat("Class", data.chemical_class, data.origin),
          stat("Provenance", data.provenance.evidence_level.replace(/_/g, " "), data.provenance.source)),
        props
          ? el("div", {},
              el("h3", { style: "margin-top:18px" }, `Descriptors (${props.backend} ${props.backend_version || ""}, ${props.evidence_level})`),
              table(["Descriptor", "Value", "Unit"],
                Object.entries(props.values).filter(([, v]) => v !== null).map(([k, v]) => [
                  k.replace(/_/g, " "), fmt(v, 3), props.units[k] || "—",
                ])))
          : el("p", { class: "muted" }, "No descriptors computed for this compound."),
        data.evidence.length
          ? el("div", {},
              el("h3", { style: "margin-top:18px" }, "Evidence on record"),
              table(["Statement", "Level", "Source", "Supports"],
                data.evidence.map((e) => [
                  e.statement, evidenceBadge(e.evidence_level), e.source,
                  el("span", { class: `badge ${e.supports ? "ok" : "bad"}` }, e.supports ? "supports" : "against"),
                ])))
          : el("p", { class: "muted small" }, "No evidence records attached.")
      )
    );
  }

  $("#cmp-reload", root).addEventListener("click", () => reload().catch((e) => showError(listBox, e)));
  searchInput.addEventListener("keydown", (e) => { if (e.key === "Enter") reload().catch((err) => showError(listBox, err)); });

  $("#desc-run", analytics).addEventListener("click", async () => {
    const out = $("#desc-out", analytics);
    out.innerHTML = "";
    out.append(loading());
    try {
      const data = await api("/molecular/analytics/descriptors", {
        method: "POST", body: JSON.stringify({ smiles: smilesInput.value.trim() }),
      });
      out.innerHTML = "";
      out.append(
        el("div", { class: "grid cols-2" },
          el("div", {}, el("p", { class: "mono small muted" }, `canonical: ${data.canonical_smiles}`),
            el("p", { class: "mono small muted" }, `inchikey: ${data.inchikey}`),
            table(["Descriptor", "Value", "Unit"],
              Object.entries(data.properties).filter(([k, v]) =>
                v !== null && !["compound_id", "backend", "backend_version", "computed_at", "units", "evidence_level", "fingerprint_bits"].includes(k))
                .map(([k, v]) => [k.replace(/_/g, " "), fmt(v, 3), data.properties.units[k] || "—"]))),
          el("div", {},
            el("div", { class: "stat" },
              el("div", { class: "label" }, "Lipinski violations"),
              el("div", { class: "value" }, `${data.lipinski.violations} / ${data.lipinski.evaluable}`),
              el("div", { class: "sub" }, "descriptive filter only")),
            el("p", { class: "small muted", style: "margin-top:10px" }, data.lipinski.interpretation)))
      );
    } catch (error) { out.innerHTML = ""; showError(out, error); }
  });

  $("#sim-run", analytics).addEventListener("click", async () => {
    const out = $("#desc-out", analytics);
    out.innerHTML = "";
    out.append(loading());
    try {
      const data = await api("/molecular/analytics/similarity", {
        method: "POST", body: JSON.stringify({ query_smiles: smilesInput.value.trim(), threshold: 0, limit: 25 }),
      });
      out.innerHTML = "";
      out.append(el("div", { class: "notice info" }, `${data.metric}. ${data.interpretation}`));
      out.append(data.hits.length
        ? table(["Compound", "Similarity", "SMILES"],
            data.hits.map((h) => [h.name, fmt(h.similarity, 3), el("code", { class: "mono small" }, h.smiles)]))
        : el("p", { class: "muted" }, `Searched ${data.searched} stored compounds; none to show.`));
    } catch (error) { out.innerHTML = ""; showError(out, error); }
  });

  $("#new-save", addForm).addEventListener("click", async () => {
    const out = $("#new-out", addForm);
    out.innerHTML = "";
    out.append(loading());
    try {
      const body = {
        name: $("#new-name").value.trim(),
        smiles: $("#new-smiles").value.trim(),
        origin: $("#new-origin").value,
        source_organism: $("#new-organism").value.trim() || null,
        provenance: { evidence_level: $("#new-evidence").value, source: $("#new-source").value.trim() },
        compute_descriptors: true,
      };
      const data = await api("/molecules", { method: "POST", body: JSON.stringify(body) });
      out.innerHTML = "";
      out.append(el("div", { class: "notice good" },
        `Created ${data.compound.name}.`,
        data.descriptor_note ? ` ${data.descriptor_note}` : " Descriptors computed and stored as predictions."));
      await reload();
    } catch (error) { out.innerHTML = ""; showError(out, error); }
  });

  await reload().catch((e) => showError(listBox, e));
};

/* -------------------------------------------------------- protein explorer */
VIEWS.proteins = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "Protein Explorer"),
      el("p", {}, "Protein records: organism, sequence, database accession and structure reference, each with the source it came from.")
    )
  );
  const listBox = el("section", { class: "panel" }, el("h3", {}, "Proteins"), loading());
  const form = el("section", { class: "panel" },
    el("h3", {}, "Register a protein"),
    el("div", { class: "grid cols-2" },
      el("div", { class: "field" }, el("label", {}, "Name"), el("input", { id: "p-name" })),
      el("div", { class: "field" }, el("label", {}, "Organism"), el("input", { id: "p-organism" })),
      el("div", { class: "field" }, el("label", {}, "Accession"), el("input", { id: "p-accession", placeholder: "UniProt" })),
      el("div", { class: "field" }, el("label", {}, "Structure reference"), el("input", { id: "p-structure", placeholder: "PDB id" })),
      el("div", { class: "field" }, el("label", {}, "Source (required)"), el("input", { id: "p-source" })),
      el("div", { class: "field" }, el("label", {}, "Evidence level"),
        el("select", { id: "p-evidence" },
          ["literature_reported", "predicted", "experimental"].map((v) => el("option", { value: v }, v.replace(/_/g, " ")))))
    ),
    el("div", { class: "field" }, el("label", {}, "Sequence (optional)"),
      el("textarea", { id: "p-sequence", placeholder: "MKT…" }),
      el("div", { class: "hint" }, "Validated against the amino-acid alphabet; anything else is rejected.")),
    el("div", { class: "field" }, el("label", {}, "Biological function"), el("input", { id: "p-function" })),
    el("div", { class: "row" }, el("button", { class: "action", id: "p-save" }, "Create protein")),
    el("div", { id: "p-out" })
  );
  root.append(listBox, form);

  async function reload() {
    listBox.innerHTML = "";
    listBox.append(el("h3", {}, "Proteins"), loading());
    const data = await api("/proteins?limit=200");
    listBox.innerHTML = "";
    listBox.append(el("h3", {}, `Proteins (${data.count})`));
    listBox.append(data.count
      ? table(["Name", "Organism", "Accession", "Structure", "Length", "Evidence", "Source"],
          data.proteins.map((p) => [
            p.name, el("em", {}, p.organism), el("code", { class: "mono small" }, p.accession || "—"),
            p.structure_reference || "—", p.sequence_length ?? "—",
            evidenceBadge(p.evidence_level), el("span", { class: "small muted" }, p.data_source),
          ]))
      : el("p", { class: "muted" }, "No proteins stored yet."));
  }

  $("#p-save", form).addEventListener("click", async () => {
    const out = $("#p-out", form);
    out.innerHTML = ""; out.append(loading());
    try {
      const data = await api("/proteins", {
        method: "POST",
        body: JSON.stringify({
          name: $("#p-name").value.trim(),
          organism: $("#p-organism").value.trim(),
          accession: $("#p-accession").value.trim() || null,
          structure_reference: $("#p-structure").value.trim() || null,
          sequence: $("#p-sequence").value.trim() || null,
          biological_function: $("#p-function").value.trim() || null,
          provenance: { evidence_level: $("#p-evidence").value, source: $("#p-source").value.trim() },
        }),
      });
      out.innerHTML = "";
      out.append(el("div", { class: "notice good" }, `Created ${data.name} (${data.organism}).`));
      await reload();
    } catch (error) { out.innerHTML = ""; showError(out, error); }
  });

  await reload().catch((e) => showError(listBox, e));
};

/* -------------------------------------------------------- discovery engine */
VIEWS.discovery = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "Discovery Engine"),
      el("p", {}, "Candidate prioritization and the provenance gate. Priority ranks research effort, not efficacy; the gate refuses to turn a prediction into a calibrated simulation parameter.")
    )
  );

  const candidateBox = el("section", { class: "panel" }, el("h3", {}, "Candidates"), loading());
  const gateBox = el("section", { class: "panel" },
    el("h3", {}, "Provenance gate"),
    el("p", { class: "small muted" }, "Try to feed a value into a BIO-SIM parameter and see how it is classified."),
    el("div", { class: "grid cols-3" },
      el("div", { class: "field" }, el("label", {}, "Model"), el("select", { id: "g-model" })),
      el("div", { class: "field" }, el("label", {}, "Parameter"), el("select", { id: "g-param" })),
      el("div", { class: "field" }, el("label", {}, "Value"), el("input", { id: "g-value", type: "number", step: "any", value: "0.9" })),
      el("div", { class: "field" }, el("label", {}, "Claimed evidence"),
        el("select", { id: "g-evidence" },
          ["predicted", "literature_reported", "assumed", "calibrated", "experimental"]
            .map((v) => el("option", { value: v }, v.replace(/_/g, " "))))),
      el("div", { class: "field" }, el("label", {}, "Source description"),
        el("input", { id: "g-source", value: "docking score, AutoDock Vina" })),
      el("div", { class: "field" }, el("label", {}, " "),
        el("button", { class: "action", id: "g-run" }, "Pass through the gate"))
    ),
    el("div", { id: "g-out" })
  );
  const hypothesisBox = el("section", { class: "panel" },
    el("h3", {}, "Hypotheses"),
    loading()
  );
  const hypothesisForm = el("section", { class: "panel" },
    el("h3", {}, "Record a hypothesis"),
    el("div", { class: "field" }, el("label", {}, "Title"), el("input", { id: "h-title" })),
    el("div", { class: "field" }, el("label", {}, "Statement (must be falsifiable)"),
      el("textarea", { id: "h-statement" })),
    el("div", { class: "field" }, el("label", {}, "Proposed experimental test"),
      el("textarea", { id: "h-test", placeholder: "What measurement would refute this?" }),
      el("div", { class: "hint" }, "Describes the kind of measurement, not a laboratory protocol.")),
    el("div", { class: "row" }, el("button", { class: "action", id: "h-save" }, "Record hypothesis")),
    el("div", { id: "h-out" })
  );

  root.append(candidateBox, gateBox, hypothesisBox, hypothesisForm);

  try {
    const data = await api("/molecular/candidates?limit=100");
    candidateBox.innerHTML = "";
    candidateBox.append(el("h3", {}, `Candidates (${data.count})`),
      el("div", { class: "notice info" }, data.interpretation));
    if (!data.count) {
      candidateBox.append(el("p", { class: "muted" }, "No candidates registered. Create one via POST /api/v1/molecular/candidates."));
    } else {
      candidateBox.append(table(
        ["#", "Compound", "Priority", "", "Validation", "Safety", "Uncertainty"],
        data.candidates.map((c, i) => [
          String(i + 1), c.compound_name,
          el("strong", { class: "mono" }, fmt(c.priority_score, 3)),
          el("div", { class: "bar", style: "width:90px" },
            el("span", { style: `width:${Math.round((c.priority_score || 0) * 100)}%` })),
          c.validation_status.replace(/_/g, " "),
          el("span", { class: `badge ${c.safety === "no_known_concern" ? "ok" : "warn"}` }, c.safety.replace(/_/g, " ")),
          c.model_uncertainty === null ? el("span", { class: "muted small" }, "unquantified") : fmt(c.model_uncertainty, 3),
        ])
      ));
    }
  } catch (error) { candidateBox.innerHTML = ""; showError(candidateBox, error); }

  try {
    const models = state.models.length ? state.models : await api("/biosim/models");
    state.models = models;
    const modelSelect = $("#g-model", gateBox);
    modelSelect.append(...models.map((m) => el("option", { value: m.model_id }, m.model_id)));
    const loadParams = async () => {
      const description = await api(`/biosim/models/${encodeURIComponent(modelSelect.value)}`);
      const paramSelect = $("#g-param", gateBox);
      paramSelect.innerHTML = "";
      paramSelect.append(...description.parameters.map((p) =>
        el("option", { value: p.name }, `${p.name} [${p.unit}]`)));
    };
    modelSelect.addEventListener("change", loadParams);
    await loadParams();
  } catch (error) { showError(gateBox, error); }

  $("#g-run", gateBox).addEventListener("click", async () => {
    const out = $("#g-out", gateBox);
    out.innerHTML = ""; out.append(loading());
    try {
      const data = await api("/discovery/parameters/derive", {
        method: "POST",
        body: JSON.stringify({
          model_id: $("#g-model").value,
          parameter_name: $("#g-param").value,
          value: Number($("#g-value").value),
          source_evidence: $("#g-evidence").value,
          source_description: $("#g-source").value.trim(),
        }),
      });
      out.innerHTML = "";
      out.append(
        el("div", { class: `notice ${data.exploratory ? "" : "good"}` },
          el("strong", {}, data.exploratory ? "Accepted as exploratory. " : "Accepted as calibrated. "), data.verdict),
        table(["Parameter", "Value", "Unit", "Recorded evidence"],
          [[el("code", { class: "mono" }, data.parameter.name), fmt(data.parameter.value),
            data.parameter.unit, evidenceBadge(data.parameter.provenance.evidence_level)]])
      );
    } catch (error) {
      out.innerHTML = "";
      if (error.status === 409) {
        out.append(el("div", { class: "notice error" },
          el("strong", {}, "Refused by the gate. "), error.message));
      } else { showError(out, error); }
    }
  });

  async function reloadHypotheses() {
    hypothesisBox.innerHTML = "";
    hypothesisBox.append(el("h3", {}, "Hypotheses"), loading());
    const data = await api("/discovery/hypotheses?limit=50");
    hypothesisBox.innerHTML = "";
    hypothesisBox.append(el("h3", {}, `Hypotheses (${data.count})`));
    hypothesisBox.append(data.count
      ? table(["Title", "Status", "Falsifiable", "Model", "Recorded"],
          data.hypotheses.map((h) => [
            el("div", {}, el("strong", {}, h.title), el("div", { class: "small muted" }, h.statement)),
            h.status.replace(/_/g, " "),
            el("span", { class: `badge ${h.falsifiable ? "ok" : "warn"}` }, h.falsifiable ? "yes" : "no test"),
            h.model_id || "—",
            new Date(h.created_at).toLocaleDateString(),
          ]))
      : el("p", { class: "muted" }, "No hypotheses recorded yet."));
  }

  $("#h-save", hypothesisForm).addEventListener("click", async () => {
    const out = $("#h-out", hypothesisForm);
    out.innerHTML = ""; out.append(loading());
    try {
      const data = await api("/discovery/hypotheses", {
        method: "POST",
        body: JSON.stringify({
          title: $("#h-title").value.trim(),
          statement: $("#h-statement").value.trim(),
          proposed_experimental_test: $("#h-test").value.trim() || null,
        }),
      });
      out.innerHTML = "";
      out.append(el("div", { class: `notice ${data.warning ? "" : "good"}` },
        data.warning || "Hypothesis recorded with a test that could refute it."));
      await reloadHypotheses();
    } catch (error) { out.innerHTML = ""; showError(out, error); }
  });

  await reloadHypotheses().catch((e) => showError(hypothesisBox, e));
};

/* ----------------------------------------------------------------- reports */
VIEWS.reports = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "Scientific Reports"),
      el("p", {}, "Reports are assembled from recorded runs only. Each states its own evidential standing and its limitations, and has no conclusion field: a conclusion is a human judgement.")
    )
  );
  const runBox = el("section", { class: "panel" }, el("h3", {}, "Select recorded runs"), loading());
  const out = el("div", {});
  root.append(runBox, out);

  try {
    const data = await api("/biosim/results?limit=50");
    runBox.innerHTML = "";
    runBox.append(el("h3", {}, `Recorded runs (${data.count})`));
    if (!data.count) {
      runBox.append(el("p", { class: "muted" }, "No runs recorded. Run a simulation in BIO-SIM LAB first."));
      return;
    }
    const checkboxes = data.runs.map((r) => {
      const box = el("input", { type: "checkbox", value: r.id, style: "width:auto" });
      return { box, run: r };
    });
    runBox.append(table(
      ["", "Run hash", "Model", "Evidence", "Stability", "When"],
      checkboxes.map(({ box, run }) => [
        box, el("code", { class: "mono small" }, run.run_hash.slice(0, 14)), run.model_id,
        evidenceBadge(run.weakest_evidence_level),
        el("span", { class: `badge ${run.stability_ok ? "ok" : "bad"}` }, run.stability_ok ? "ok" : "check"),
        new Date(run.created_at).toLocaleString(),
      ])
    ));
    const title = el("input", { id: "r-title", value: "Exploratory quorum dynamics report" });
    runBox.append(
      el("div", { class: "field", style: "margin-top:14px" }, el("label", {}, "Report title"), title),
      el("div", { class: "row" }, el("button", { class: "action", id: "r-build" }, "Build report"))
    );
    $("#r-build", runBox).addEventListener("click", async () => {
      out.innerHTML = ""; out.append(loading());
      try {
        const ids = checkboxes.filter(({ box }) => box.checked).map(({ box }) => box.value);
        const report = await api("/discovery/reports", {
          method: "POST",
          body: JSON.stringify({ title: title.value.trim(), simulation_run_ids: ids }),
        });
        out.innerHTML = "";
        const standing = report.evidential_standing;
        out.append(
          el("section", { class: "panel" },
            el("h3", {}, report.title),
            el("div", { class: `notice ${standing.quantitative_biological_claim_permitted ? "good" : ""}` },
              el("strong", {}, `Weakest evidence: ${standing.weakest_parameter_evidence.replace(/_/g, " ")}. `),
              standing.reason),
            el("h3", { style: "margin-top:16px" }, "Limitations"),
            el("ul", { class: "clean" }, report.limitations.map((l) => el("li", {}, l))),
            el("h3", { style: "margin-top:16px" }, "Full record"),
            el("pre", { class: "json" }, JSON.stringify(report, null, 2))
          )
        );
      } catch (error) { out.innerHTML = ""; showError(out, error); }
    });
  } catch (error) { runBox.innerHTML = ""; showError(runBox, error); }
};

/* ---------------------------------------------------------------- settings */
VIEWS.settings = async (root) => {
  root.append(
    el("header", { class: "page" },
      el("h2", {}, "Settings"),
      el("p", {}, "Client-side settings and a link to the live API documentation.")
    )
  );
  const keyInput = el("input", { id: "api-key", type: "password", value: state.apiKey, placeholder: "unset — API is open" });
  root.append(
    el("section", { class: "panel" },
      el("h3", {}, "API key"),
      el("div", { class: "field" },
        el("label", {}, "X-API-Key header"),
        keyInput,
        el("div", { class: "hint" }, "Stored in this browser only and sent with every request. Required when QUOROMEX_API_KEY is set on the server.")),
      el("div", { class: "row" },
        el("button", {
          class: "action",
          onclick: () => {
            state.apiKey = keyInput.value.trim();
            localStorage.setItem("quoromex.apiKey", state.apiKey);
            root.append(el("div", { class: "notice good" }, "Saved for this browser."));
          },
        }, "Save key"),
        el("button", {
          class: "ghost",
          onclick: () => { keyInput.value = ""; state.apiKey = ""; localStorage.removeItem("quoromex.apiKey"); },
        }, "Clear"))
    ),
    el("section", { class: "panel" },
      el("h3", {}, "API documentation"),
      el("p", {}, el("a", { href: "/docs", target: "_blank" }, "OpenAPI / Swagger UI"), " · ",
        el("a", { href: "/redoc", target: "_blank" }, "ReDoc"), " · ",
        el("a", { href: "/openapi.json", target: "_blank" }, "openapi.json"))
    )
  );
};

/* -------------------------------------------------------------------- boot */
window.addEventListener("DOMContentLoaded", () => {
  for (const button of document.querySelectorAll("nav button")) {
    button.addEventListener("click", () => navigate(button.dataset.view));
  }
  const initial = location.hash.replace("#", "") || "overview";
  navigate(VIEWS[initial] ? initial : "overview");
});
