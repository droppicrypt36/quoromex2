/**
 * jsdom harness for the QUOROMEX dashboard.
 *
 * Loads the real index.html and the real static/app.js — neither is modified or
 * reimplemented for tests — into a jsdom window, serves the captured fixtures in
 * place of the network, and stubs Plotly, which is a CDN script jsdom will not
 * fetch.
 *
 * Fixtures come from `capture_fixtures.py`, which records them from the running
 * FastAPI application. The tests therefore assert that the dashboard renders
 * what the backend actually returns, so an API shape change breaks them.
 */

import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { JSDOM } from "jsdom";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(HERE, "..");
const FIXTURE_DIR = path.join(HERE, "fixtures");

const INDEX_HTML = readFileSync(path.join(FRONTEND, "index.html"), "utf8");
const APP_JS = readFileSync(path.join(FRONTEND, "static", "app.js"), "utf8");

/** Every captured fixture, by name. */
export const fixtures = Object.fromEntries(
  readdirSync(FIXTURE_DIR)
    .filter((f) => f.endsWith(".json"))
    .map((f) => [
      path.basename(f, ".json"),
      JSON.parse(readFileSync(path.join(FIXTURE_DIR, f), "utf8")),
    ]),
);

if (Object.keys(fixtures).length === 0) {
  throw new Error(
    "No fixtures found. Run: python frontend/tests/capture_fixtures.py",
  );
}

/**
 * Maps a request to a fixture. Order matters: the first match wins, so more
 * specific patterns come first.
 */
const ROUTES = [
  [/^\/api\/v1\/health$/, "health"],
  [/^\/api\/v1\/biosim\/models\/[^/]+$/, "biosim_model_canonical"],
  [/^\/api\/v1\/biosim\/models$/, "biosim_models"],
  [/^\/api\/v1\/biosim\/results/, "biosim_results"],
  [/^\/api\/v1\/biosim\/simulations$/, "biosim_simulation"],
  [/^\/api\/v1\/biosim\/sensitivity$/, "biosim_sensitivity"],
  [/^\/api\/v1\/molecular\/analytics\/backend$/, "molecular_backend"],
  [/^\/api\/v1\/molecular\/analytics\/descriptors$/, "descriptors"],
  [/^\/api\/v1\/molecular\/candidates/, "candidates"],
  [/^\/api\/v1\/molecules\/[^/?]+$/, "molecule_detail"],
  [/^\/api\/v1\/molecules/, "molecules"],
  [/^\/api\/v1\/proteins/, "proteins"],
  [/^\/api\/v1\/discovery\/hypotheses/, "hypotheses"],
];

export function fixtureFor(pathname) {
  for (const [pattern, name] of ROUTES) {
    if (pattern.test(pathname)) return name;
  }
  return null;
}

/**
 * Boot the dashboard.
 *
 * @param {object}   [opts]
 * @param {string}   [opts.hash]      initial location hash, e.g. "biosim"
 * @param {object}   [opts.overrides] fixture name -> replacement body
 * @param {object}   [opts.failures]  fixture name -> {status, detail}
 * @param {string}   [opts.apiKey]    seeds localStorage before app.js runs
 */
export async function boot(opts = {}) {
  const { hash = "", overrides = {}, failures = {}, apiKey = null } = opts;

  const dom = new JSDOM(INDEX_HTML, {
    url: `http://localhost:8000/${hash ? `#${hash}` : ""}`,
    runScripts: "dangerously",
    pretendToBeVisual: true,
  });
  const { window } = dom;

  if (apiKey !== null) window.localStorage.setItem("quoromex.apiKey", apiKey);

  /** Every request the dashboard made, in order. */
  const calls = [];
  /** Every Plotly.newPlot call: { id, traces, layout }. */
  const plots = [];
  let inFlight = 0;

  window.Plotly = {
    newPlot(node, traces, layout, config) {
      plots.push({
        node,
        id: node && node.id,
        traces: traces || [],
        layout: layout || {},
        config: config || {},
      });
      return Promise.resolve(node);
    },
    purge() {},
    relayout() {},
  };

  window.fetch = (url, options = {}) => {
    inFlight += 1;
    const pathname = new URL(url, "http://localhost:8000").pathname;
    const search = new URL(url, "http://localhost:8000").search;
    const name = fixtureFor(pathname);
    const method = (options.method || "GET").toUpperCase();
    calls.push({ url: String(url), pathname, search, method, options, fixture: name });

    const respond = (status, body) => {
      inFlight -= 1;
      return Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        statusText: String(status),
        text: () => Promise.resolve(JSON.stringify(body)),
      });
    };

    if (name && Object.hasOwn(failures, name)) {
      const f = failures[name];
      return respond(f.status || 500, { detail: f.detail || "fixture failure" });
    }
    if (name && Object.hasOwn(overrides, name)) {
      return respond(name === "biosim_simulation" ? 201 : 200, overrides[name]);
    }
    if (!name) {
      inFlight -= 1;
      return Promise.reject(
        new Error(`No fixture routes ${method} ${pathname}. Add it to ROUTES in harness.mjs.`),
      );
    }
    return respond(name === "biosim_simulation" ? 201 : 200, fixtures[name]);
  };

  // Let jsdom finish its own parse and fire its own DOMContentLoaded *before*
  // app.js is injected. jsdom reports readyState "interactive" as soon as the
  // constructor returns but still fires the event a tick later, so injecting
  // immediately would let the app's listener catch both jsdom's event and the
  // one dispatched below — rendering every view twice and doubling the
  // recorded requests.
  await new Promise((resolve) => {
    if (window.document.readyState === "complete") return resolve();
    window.addEventListener("load", resolve, { once: true });
    window.setTimeout(resolve, 200);
  });

  // jsdom will not fetch <script src>, so app.js is injected as inline source.
  // The trailing line publishes the module-scoped consts the tests need; app.js
  // itself is untouched.
  const script = window.document.createElement("script");
  script.textContent = `${APP_JS}
;window.__t = { VIEWS, state, fmt, pct, el, table, stat, api, evidenceBadge, API };`;
  window.document.body.appendChild(script);

  // The real bootstrap listens for DOMContentLoaded. jsdom's own has already
  // fired by now, so this dispatch is the only one the app sees: it exercises
  // the real wiring — nav click handlers and the initial navigate() from the
  // location hash — exactly once.
  window.dispatchEvent(new window.Event("DOMContentLoaded"));

  const settle = async (ticks = 6) => {
    for (let i = 0; i < ticks || inFlight > 0; i += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 0));
      if (i > 200) throw new Error("settle(): requests never completed");
    }
  };

  await settle();

  return {
    dom,
    window,
    document: window.document,
    get t() {
      return window.__t;
    },
    calls,
    plots,
    settle,
    main: () => window.document.querySelector("main"),
    text: () => window.document.querySelector("main").textContent,
    close: () => window.close(),
  };
}

/** Click a sidebar nav button by its view name and wait for the view to render. */
export async function go(app, view) {
  const button = app.document.querySelector(`nav button[data-view="${view}"]`);
  if (!button) throw new Error(`no nav button for view "${view}"`);
  button.dispatchEvent(new app.window.MouseEvent("click", { bubbles: true }));
  await app.settle();
  return button;
}
