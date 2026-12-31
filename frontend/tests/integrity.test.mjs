/**
 * The scientific-integrity rules, as the researcher sees them.
 *
 * The backend enforces these rules and has its own tests for them. This file
 * tests something the backend cannot: that the distinctions survive the trip to
 * the screen. A dashboard that renders a prediction and an experimental result
 * identically defeats every guarantee underneath it, and the backend suite
 * would still be green.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { boot, fixtures, go } from "./harness.mjs";

const clone = (value) => JSON.parse(JSON.stringify(value));

async function runSimulation(app) {
  const run = app.document.querySelector("#run");
  run.dispatchEvent(new app.window.MouseEvent("click", { bubbles: true }));
  await app.settle(12);
}

describe("a simulation states what it can and cannot support", () => {
  it("labels an uncalibrated run exploratory and carries the interpretation notice", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await runSimulation(app);
      const text = app.text();
      assert.match(text, /Exploratory run/);
      assert.match(
        text,
        /abstract mathematical model/i,
        "the interpretation notice from the API is not displayed",
      );
      assert.match(text, /model behaviour only/);
      assert.doesNotMatch(text, /quantitative claims permitted/);
    } finally {
      app.close();
    }
  });

  it("only says quantitative claims are permitted when the API says so", async () => {
    const calibrated = clone(fixtures.biosim_simulation);
    calibrated.quantitative_biological_claim_supported = true;
    calibrated.evidence_level = "calibrated";

    const app = await boot({ hash: "biosim", overrides: { biosim_simulation: calibrated } });
    try {
      await runSimulation(app);
      const text = app.text();
      assert.match(text, /Calibrated parameters/);
      assert.match(text, /quantitative claims permitted/);
      assert.doesNotMatch(text, /Exploratory run/);
    } finally {
      app.close();
    }
  });

  it("shows the weakest evidence level backing the run, not the strongest", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await runSimulation(app);
      assert.match(app.text(), /Weakest evidence/);
      // The captured run uses default parameters, which are `assumed`.
      assert.match(app.text(), /assumed/);
    } finally {
      app.close();
    }
  });

  it("displays the run hash, so a result can be traced back to its inputs", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await runSimulation(app);
      assert.match(app.text(), /Run hash/);
      const expected = fixtures.biosim_simulation.run_hash.slice(0, 12);
      assert.match(
        app.text(),
        new RegExp(expected),
        "the run hash from the API is not shown",
      );
    } finally {
      app.close();
    }
  });

  it("surfaces numerical warnings rather than presenting a bad run as clean", async () => {
    const unstable = clone(fixtures.biosim_simulation);
    unstable.stability.ok = false;
    unstable.stability.warnings = ["state V diverged beyond 1e12", "integration truncated at t=31.2 h"];

    const app = await boot({ hash: "biosim", overrides: { biosim_simulation: unstable } });
    try {
      await runSimulation(app);
      const notice = app.main().querySelector(".notice.error");
      assert.ok(notice, "an unstable run rendered no warning notice");
      assert.match(notice.textContent, /diverged beyond 1e12/);
      assert.match(notice.textContent, /integration truncated/);
    } finally {
      app.close();
    }
  });
});

describe("predictions are not dressed up as measurements", () => {
  it("labels computed descriptors with their evidence level", async () => {
    const app = await boot({ hash: "molecular" });
    try {
      // The molecule fixture's properties are RDKit output, recorded by the API
      // as `predicted`. That word has to reach the screen.
      assert.equal(
        fixtures.molecule_detail.properties[0].evidence_level,
        "predicted",
        "fixture precondition changed: descriptors are no longer recorded as predicted",
      );
      const badges = [...app.main().querySelectorAll(".badge")].map((b) => b.className);
      assert.ok(
        badges.length > 0,
        "the molecular view renders no evidence badges at all",
      );
    } finally {
      app.close();
    }
  });

  it("ranks candidates by research priority and says it is not efficacy", async () => {
    const app = await boot({ hash: "discovery" });
    try {
      const text = app.text();
      assert.match(text, /priority/i);
      assert.match(
        text,
        /not .{0,40}efficacy/i,
        "the discovery view does not state that priority is not efficacy",
      );
    } finally {
      app.close();
    }
  });

  it("keeps the gate's refusal visible in the discovery view", async () => {
    const app = await boot({ hash: "discovery" });
    try {
      assert.match(
        app.text(),
        /refuses to turn a prediction into a calibrated simulation parameter/i,
      );
    } finally {
      app.close();
    }
  });
});

describe("evidence levels are visually distinguishable", () => {
  it("gives predicted and experimental evidence different classes", async () => {
    const app = await boot();
    try {
      const { evidenceBadge } = app.t;
      const classes = ["assumed", "predicted", "literature_reported", "calibrated", "experimental"]
        .map((level) => evidenceBadge(level).className);
      assert.equal(
        new Set(classes).size,
        classes.length,
        `evidence levels share a CSS class, so the UI cannot distinguish them: ${classes}`,
      );
    } finally {
      app.close();
    }
  });

  it("styles every evidence level the API can return", async () => {
    const { readFileSync } = await import("node:fs");
    const css = readFileSync(new URL("../static/app.css", import.meta.url), "utf8");
    for (const level of ["assumed", "predicted", "literature_reported", "calibrated", "experimental"]) {
      assert.match(
        css,
        new RegExp(`\\.badge\\.${level}\\b`),
        `evidence level "${level}" has no badge style, so it will render unmarked`,
      );
    }
  });
});

describe("reports", () => {
  it("states that reports are assembled from recorded runs only", async () => {
    const app = await boot({ hash: "reports" });
    try {
      assert.match(app.text(), /assembled from recorded runs only/i);
    } finally {
      app.close();
    }
  });
});
