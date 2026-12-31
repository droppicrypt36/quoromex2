/**
 * The dashboard's pure helpers.
 *
 * These are small, but they decide how every number on the screen reads. A
 * formatter that silently turns a missing value into 0, or rounds a
 * concentration to nothing, misrepresents the science in a way no backend test
 * would catch.
 */

import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";

import { boot } from "./harness.mjs";

let app;
let fmt;
let pct;
let el;
let evidenceBadge;

before(async () => {
  app = await boot();
  ({ fmt, pct, el, evidenceBadge } = app.t);
});

after(() => app.close());

describe("fmt", () => {
  it("renders missing values as an em dash, never as zero", () => {
    assert.equal(fmt(null), "—");
    assert.equal(fmt(undefined), "—");
    assert.notEqual(fmt(null), "0");
  });

  it("keeps zero distinguishable from missing", () => {
    assert.equal(fmt(0), "0");
  });

  it("switches to exponential for very small and very large magnitudes", () => {
    // A concentration of 1.2e-4 must not round to "0".
    assert.match(fmt(0.00012), /e-/);
    assert.match(fmt(12_000_000), /e\+/);
  });

  it("strips trailing zeros without eating significant digits", () => {
    assert.equal(fmt(1.5), "1.5");
    assert.equal(fmt(10), "10");
    assert.equal(fmt(100), "100");
    assert.equal(fmt(3.3333200560320972), "3.3333");
  });

  it("passes non-finite values through as text rather than inventing a number", () => {
    assert.equal(fmt(Number.NaN), "NaN");
    assert.equal(fmt(Number.POSITIVE_INFINITY), "Infinity");
  });

  it("honours a requested precision", () => {
    assert.equal(fmt(3.14159, 2), "3.14");
  });
});

describe("pct", () => {
  it("renders a fraction as a percentage to one decimal", () => {
    assert.equal(pct(0.5), "50.0%");
    assert.equal(pct(0.0123), "1.2%");
  });

  it("renders missing values as an em dash", () => {
    assert.equal(pct(null), "—");
    assert.equal(pct(undefined), "—");
  });

  it("keeps zero as zero percent, not missing", () => {
    assert.equal(pct(0), "0.0%");
  });
});

describe("evidenceBadge", () => {
  it("carries the evidence level as its own class, so CSS cannot blur the distinction", () => {
    const predicted = evidenceBadge("predicted");
    const experimental = evidenceBadge("experimental");
    assert.match(predicted.className, /\bpredicted\b/);
    assert.match(experimental.className, /\bexperimental\b/);
    assert.notEqual(predicted.className, experimental.className);
  });

  it("renders underscores as spaces for reading", () => {
    assert.equal(evidenceBadge("literature_reported").textContent, "literature reported");
  });
});

describe("el", () => {
  it("escapes text content rather than interpreting it as markup", () => {
    const node = el("p", {}, "<script>alert(1)</script>");
    assert.equal(node.querySelector("script"), null);
    assert.equal(node.textContent, "<script>alert(1)</script>");
  });

  it("skips null, undefined and false children instead of printing them", () => {
    const node = el("div", {}, null, undefined, false, "kept");
    assert.equal(node.textContent, "kept");
  });

  it("omits attributes whose value is null or undefined", () => {
    const node = el("div", { aria: null, title: undefined, id: "x" });
    assert.equal(node.hasAttribute("aria"), false);
    assert.equal(node.hasAttribute("title"), false);
    assert.equal(node.id, "x");
  });

  it("attaches on* attributes as listeners, not as attributes", () => {
    let clicked = 0;
    const node = el("button", { onclick: () => (clicked += 1) });
    assert.equal(node.hasAttribute("onclick"), false);
    node.dispatchEvent(new app.window.MouseEvent("click"));
    assert.equal(clicked, 1);
  });

  it("flattens arrays of children", () => {
    const node = el("ul", {}, [el("li", {}, "a"), el("li", {}, "b")]);
    assert.equal(node.querySelectorAll("li").length, 2);
  });
});
