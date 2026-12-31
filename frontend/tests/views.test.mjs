/**
 * Every view renders, navigation works, and failures are shown rather than
 * swallowed.
 *
 * The fixtures these assertions run against were recorded from the real API by
 * `capture_fixtures.py`, so a view that stops reading what the backend returns
 * fails here.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { boot, go } from "./harness.mjs";

const VIEWS = [
  ["overview", "Overview"],
  ["molecular", "Molecular Explorer"],
  ["proteins", "Protein Explorer"],
  ["biosim", "BIO-SIM LAB"],
  ["discovery", "Discovery Engine"],
  ["reports", "Scientific Reports"],
  ["settings", "Settings"],
];

describe("navigation", () => {
  it("renders every view without throwing and without an error notice", async () => {
    const app = await boot();
    try {
      for (const [view, heading] of VIEWS) {
        await go(app, view);
        const main = app.main();
        assert.equal(
          main.querySelector("h2").textContent,
          heading,
          `view "${view}" did not render its heading`,
        );
        assert.equal(
          main.querySelector(".notice.error"),
          null,
          `view "${view}" rendered an error notice: ${
            main.querySelector(".notice.error")?.textContent
          }`,
        );
      }
    } finally {
      app.close();
    }
  });

  it("marks exactly one nav button as current", async () => {
    const app = await boot();
    try {
      await go(app, "biosim");
      const current = [...app.document.querySelectorAll("nav button")].filter(
        (b) => b.getAttribute("aria-current") === "page",
      );
      assert.equal(current.length, 1);
      assert.equal(current[0].dataset.view, "biosim");
    } finally {
      app.close();
    }
  });

  it("opens the view named in the location hash, not always the overview", async () => {
    const app = await boot({ hash: "discovery" });
    try {
      assert.equal(app.main().querySelector("h2").textContent, "Discovery Engine");
    } finally {
      app.close();
    }
  });

  it("falls back to the overview for an unknown hash instead of rendering nothing", async () => {
    const app = await boot({ hash: "does-not-exist" });
    try {
      assert.equal(app.main().querySelector("h2").textContent, "Overview");
    } finally {
      app.close();
    }
  });

  it("replaces the previous view rather than appending to it", async () => {
    const app = await boot();
    try {
      await go(app, "proteins");
      await go(app, "settings");
      assert.equal(app.main().querySelectorAll("h2").length, 1);
      assert.equal(app.main().querySelector("h2").textContent, "Settings");
    } finally {
      app.close();
    }
  });
});

describe("overview", () => {
  it("reports component status from /health rather than hardcoding it", async () => {
    const app = await boot();
    try {
      const text = app.text();
      assert.match(text, /sqlite/, "database dialect from /health is not shown");
      assert.match(text, /rdkit/, "descriptor backend from /health is not shown");
      assert.match(text, /registered in the model registry/);
    } finally {
      app.close();
    }
  });

  it("surfaces the unauthenticated warning when no API key is configured", async () => {
    const app = await boot();
    try {
      assert.match(app.text(), /unauthenticated/i);
    } finally {
      app.close();
    }
  });

  it("requests health, the model registry and recent runs exactly once each", async () => {
    const app = await boot();
    try {
      const paths = app.calls.map((c) => c.pathname);
      for (const expected of [
        "/api/v1/health",
        "/api/v1/biosim/models",
        "/api/v1/biosim/results",
      ]) {
        assert.equal(
          paths.filter((p) => p === expected).length,
          1,
          `${expected} was not requested exactly once: ${JSON.stringify(paths)}`,
        );
      }
    } finally {
      app.close();
    }
  });
});

describe("failure handling", () => {
  it("shows an error notice with the status when /health fails", async () => {
    const app = await boot({ failures: { health: { status: 503, detail: "database unreachable" } } });
    try {
      const notice = app.main().querySelector(".notice.error");
      assert.ok(notice, "a failing /health rendered no error notice");
      assert.match(notice.textContent, /503/);
      assert.match(notice.textContent, /database unreachable/);
    } finally {
      app.close();
    }
  });

  it("does not leave a spinner behind after a failure", async () => {
    const app = await boot({ failures: { health: { status: 500, detail: "boom" } } });
    try {
      assert.equal(
        app.main().querySelector(".spinner"),
        null,
        "the loading spinner outlived the failed request",
      );
    } finally {
      app.close();
    }
  });

  it("renders the molecular view even when no compounds exist", async () => {
    const app = await boot({ overrides: { molecules: { molecules: [], count: 0 } } });
    try {
      await go(app, "molecular");
      assert.equal(app.main().querySelector(".notice.error"), null);
      assert.equal(app.main().querySelector("h2").textContent, "Molecular Explorer");
    } finally {
      app.close();
    }
  });
});

describe("api key handling", () => {
  it("sends X-API-Key once a key is stored, and omits the header otherwise", async () => {
    const withKey = await boot({ apiKey: "secret-key" });
    try {
      const headers = withKey.calls[0].options.headers || {};
      assert.equal(headers["X-API-Key"], "secret-key");
    } finally {
      withKey.close();
    }

    const without = await boot();
    try {
      const headers = without.calls[0].options.headers || {};
      assert.equal("X-API-Key" in headers, false);
    } finally {
      without.close();
    }
  });
});
