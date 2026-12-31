/**
 * BIO-SIM LAB: the view a researcher actually works in.
 *
 * The first test here is a regression test for a bug this suite was written to
 * find. `field()` — the helper that builds the solver and initial-condition
 * inputs — was declared with `const` *after* the code that calls it, inside the
 * same function scope. Opening the view therefore threw
 * `ReferenceError: Cannot access 'field' before initialization` from the
 * temporal dead zone, and BIO-SIM LAB did not render at all. Nothing in the
 * backend suite could have caught it.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { boot, go } from "./harness.mjs";

/** Click a control and let the resulting request settle. */
async function click(app, selector) {
  const node = app.document.querySelector(selector);
  assert.ok(node, `control ${selector} is missing`);
  node.dispatchEvent(new app.window.MouseEvent("click", { bubbles: true }));
  await app.settle(12);
  return node;
}

describe("BIO-SIM LAB renders its controls", () => {
  it("builds every solver field (regression: field() in the temporal dead zone)", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      assert.equal(
        app.main().querySelector(".notice.error"),
        null,
        "BIO-SIM LAB rendered an error notice instead of its controls",
      );
      // These four inputs are built by field(). If its declaration moves back
      // below its first use, the view throws and all four disappear.
      for (const id of ["#duration", "#npoints", "#method", "#rtol"]) {
        assert.ok(app.document.querySelector(id), `solver field ${id} is missing`);
      }
      // Each state variable gets an initial-condition input, also via field().
      for (const name of ["N", "S", "V"]) {
        assert.ok(
          app.document.querySelector(`#ic-${name}`),
          `initial-condition input for ${name} is missing`,
        );
      }
    } finally {
      app.close();
    }
  });

  it("offers the registered models from the API, not a hardcoded list", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      const options = [...app.document.querySelectorAll("#model-select option")];
      assert.ok(options.length >= 2, "the model select is empty or near-empty");
      const values = options.map((o) => o.value);
      assert.ok(
        values.includes("quorum.canonical"),
        `the canonical model is not selectable: ${JSON.stringify(values)}`,
      );
    } finally {
      app.close();
    }
  });

  it("exposes every action control", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      for (const id of ["#run", "#sensitivity", "#scenarios", "#csv"]) {
        assert.ok(app.document.querySelector(id), `action ${id} is missing`);
      }
    } finally {
      app.close();
    }
  });

  it("shows each parameter with its unit", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      // The canonical model declares rates in 1/h; a parameter panel that drops
      // units would make the whole unit-validation layer pointless on screen.
      assert.match(app.text(), /1\/h/, "no parameter unit is displayed");
    } finally {
      app.close();
    }
  });
});

describe("running a simulation", () => {
  it("posts to /biosim/simulations and plots the returned series", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await click(app, "#run");

      const posts = app.calls.filter(
        (c) => c.method === "POST" && c.pathname === "/api/v1/biosim/simulations",
      );
      assert.equal(posts.length, 1, "the run button did not post exactly one simulation");

      assert.equal(app.plots.length, 1, "no plot was drawn for the simulation");
      const names = app.plots[0].traces.map((t) => t.name);
      for (const state of ["N", "S", "V"]) {
        assert.ok(
          names.some((n) => n && n.startsWith(state)),
          `the plot has no trace for state ${state}: ${JSON.stringify(names)}`,
        );
      }
    } finally {
      app.close();
    }
  });

  it("sends the form's values, not the defaults, in the request body", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      app.document.querySelector("#duration").value = "12";
      app.document.querySelector("#npoints").value = "60";
      app.document.querySelector("#ic-N").value = "0.25";
      await click(app, "#run");

      const post = app.calls.find((c) => c.method === "POST");
      const body = JSON.parse(post.options.body);
      assert.equal(body.settings.duration, 12);
      assert.equal(body.settings.n_points, 60);
      assert.equal(body.initial_conditions.N, 0.25);
      assert.equal(body.model_id, "quorum.canonical");
    } finally {
      app.close();
    }
  });

  it("plots a series whose length matches the returned time grid", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await click(app, "#run");
      const trace = app.plots[0].traces[0];
      assert.ok(trace.x.length > 1, "the plotted series is empty");
      assert.equal(
        trace.x.length,
        trace.y.length,
        "x and y of the plotted series have different lengths",
      );
    } finally {
      app.close();
    }
  });

  it("reports a failed simulation instead of leaving the view blank", async () => {
    const app = await boot({
      hash: "biosim",
      failures: { biosim_simulation: { status: 422, detail: "duration must be positive" } },
    });
    try {
      await click(app, "#run");
      const notice = app.main().querySelector(".notice.error");
      assert.ok(notice, "a failed simulation produced no error notice");
      assert.match(notice.textContent, /422/);
      assert.match(notice.textContent, /duration must be positive/);
    } finally {
      app.close();
    }
  });
});

describe("sensitivity analysis", () => {
  it("posts to /biosim/sensitivity and renders a ranked result", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await click(app, "#sensitivity");
      const posts = app.calls.filter(
        (c) => c.method === "POST" && c.pathname === "/api/v1/biosim/sensitivity",
      );
      assert.equal(posts.length, 1, "the sensitivity button did not post");
      assert.equal(app.main().querySelector(".notice.error"), null);
      // The report must say that it is local, not global.
      assert.match(app.text(), /local/i);
    } finally {
      app.close();
    }
  });
});

describe("view switching does not leak state", () => {
  it("re-renders a clean BIO-SIM LAB after navigating away and back", async () => {
    const app = await boot({ hash: "biosim" });
    try {
      await click(app, "#run");
      assert.equal(app.plots.length, 1);

      await go(app, "overview");
      await go(app, "biosim");

      assert.equal(app.main().querySelector(".notice.error"), null);
      assert.equal(
        app.main().querySelectorAll("#duration").length,
        1,
        "returning to BIO-SIM LAB duplicated or dropped its controls",
      );
    } finally {
      app.close();
    }
  });
});
