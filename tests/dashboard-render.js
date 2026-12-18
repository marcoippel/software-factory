#!/usr/bin/env node
/*
  Render check for the dashboard page, without a browser.

  Usage: node tests/dashboard-render.js <path-to-dashboard.html>
  It is started by tests/e2e.py (test_dashboard_render), which checks the JSON it prints.

  Why this exists: the page builds its side panel in JavaScript. A bug there
  (issue #20: arrays passed to replaceChildren showed "[object HTMLDivElement]")
  cannot be seen by the HTTP checks in e2e.py. So we run the page's own script
  here, against a tiny fake DOM, and report what the panel would show.

  No npm packages: Node's built-in "vm" module runs the script in a separate
  global scope (think of it as a fresh browser tab), and we fill that scope
  with our fake document, fetch() and setInterval().

  Reading guide:
    1. Fake DOM: FakeNode, FakeText, FakeElement and the fake document.
    2. Fake network: fetch() answers from fixed test data and records every URL.
    3. Fixtures: one job WITH a round and a log, one job WITHOUT either.
    4. main(): load the page script, render both jobs, click the log button,
       and print one JSON object.

  On any error we print it to stderr and exit 1, so e2e.py fails loudly.
*/
"use strict";

const fs = require("fs");
const vm = require("vm");

// ---------------------------------------------------------------- 1. Fake DOM

/**
 * Base class of every fake node. The page checks `c instanceof Node`,
 * so we hand this class to the page as its global `Node`.
 */
class FakeNode {
  constructor() {
    this.parent = null;   // the element this node hangs under, or null
  }
}

/** A text node. Its text is only ever shown as text, like in a browser. */
class FakeText extends FakeNode {
  constructor(text) {
    super();
    this.data = String(text);
  }
  /** The visible text of a text node is just its data. */
  get textContent() { return this.data; }
}

/**
 * A minimal element: tag, attributes, children, event listeners.
 * Only what dashboard.html uses is here. Keep it small, so it is easy
 * to see that it behaves like a browser for the parts that matter.
 */
class FakeElement extends FakeNode {
  /** tag: element name in lower case, e.g. "div". */
  constructor(tag) {
    super();
    this.tagName = tag.toUpperCase();
    this.attributes = {};
    this.children = [];        // all child nodes (text and elements), in order
    this.listeners = {};       // event type -> list of functions
    this.hidden = false;
    this.className = "";
  }

  /** Store an attribute. "class" also sets className, like the browser does. */
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k === "class") this.className = String(v);
  }

  /** Remember a listener so the test can "click" later. */
  addEventListener(type, fn) {
    (this.listeners[type] = this.listeners[type] || []).push(fn);
  }

  /** Call every listener for this event type, with a small fake event object. */
  dispatch(type) {
    for (const fn of this.listeners[type] || []) fn({type, stopPropagation() {}});
  }

  /**
   * Add a child at the end. A node can only have one parent, so we first take
   * it away from its old parent. The browser does the same; the page relies on
   * it when it moves an open log's <pre> into a freshly drawn panel.
   */
  appendChild(node) {
    if (node.parent) node.parent.children = node.parent.children.filter(c => c !== node);
    node.parent = this;
    this.children.push(node);
    return node;
  }

  /**
   * Remove all children and add the arguments instead.
   * IMPORTANT, and copied from the browser on purpose: an argument that is not
   * a node becomes a TEXT node made with String(arg). So an array of elements
   * turns into the text "[object HTMLDivElement]". That is exactly bug #20,
   * so this fake reproduces it if the bug ever comes back.
   */
  replaceChildren(...args) {
    for (const c of this.children) c.parent = null;
    this.children = [];
    for (const a of args) this.appendChild(a instanceof FakeNode ? a : new FakeText(String(a)));
  }

  /** All text below this element, glued together, like the browser's textContent. */
  get textContent() { return this.children.map(c => c.textContent).join(""); }

  /** Setting textContent replaces all children with one text node (browser behaviour). */
  set textContent(v) { this.replaceChildren(String(v)); }

  /**
   * What String(element) gives in a browser, e.g. "[object HTMLParagraphElement]".
   * A few tags have their own class name; the rest get the capitalised tag.
   */
  toString() {
    const names = {P: "Paragraph", PRE: "Pre", A: "Anchor", OL: "OList", LI: "LI"};
    const t = this.tagName;
    return "[object HTML" + (names[t] || t[0] + t.slice(1).toLowerCase()) + "Element]";
  }

  /** Every element below this one (depth first), handy for searching in the test. */
  descendants() {
    const out = [];
    for (const c of this.children) {
      if (c instanceof FakeElement) out.push(c, ...c.descendants());
    }
    return out;
  }
}

// The fixed elements dashboard.html has in its <body>. The script looks them up by id.
const byId = {};
for (const [id, tag] of [["board", "main"], ["status", "span"], ["detail", "aside"],
                         ["detail-body", "div"], ["close", "button"]]) {
  byId[id] = new FakeElement(tag);
}

/** The fake `document`: only the four methods the page calls. */
const document = {
  createElement: tag => new FakeElement(tag),
  createTextNode: text => new FakeText(text),
  getElementById: id => byId[id] || null,
  addEventListener() {},   // the Escape key handler; not needed here
};

// ---------------------------------------------------------------- 2. Fake network

// Every URL the page fetched, in order. The test checks the log button's request.
const fetched = [];
// The text our fake server returns for any log.
const LOG_TEXT = "LOG LINE one\nLOG LINE two";

/** The board data the page loads on start-up. One card, so card() is checked too. */
const BOARD = {
  states: ["building"],
  jobs: [{id: "001-a", issue: 1, title: "Card job", state: "building", risk: "low", round: 2, pr: null}],
};

/**
 * Fake fetch(): answers right away with fixed data. It always says "ok".
 * Logs get LOG_TEXT, the job list gets BOARD, anything else gets {}.
 */
function fakeFetch(url) {
  fetched.push(url);
  const body = url.includes("/logs/") ? LOG_TEXT : url === "/api/jobs" ? BOARD : {};
  return Promise.resolve({
    ok: true,
    status: 200,
    json: () => Promise.resolve(body),
    text: () => Promise.resolve(String(body)),
  });
}

// ---------------------------------------------------------------- 3. Fixtures

// A job WITH one round (gate, review, build report) and one log.
const WITH = {
  id: "001-with", issue: 1, title: "With rounds", state: "ready", risk: "low", round: 1,
  pr: "https://example.invalid/pr/1", has_spec: true,
  history: [{from: "new", to: "ready", at: "2026-01-01T00:00:00Z", note: "done"}],
  rounds: [{round: 1, gate: "PASS", reviews: {code: "PASS"}, build: "Built it."}],
  logs: ["builder-round1.log"],
};

// A job WITHOUT rounds and logs, like job #19 in the issue (rejected, no spec).
const WITHOUT = {
  id: "002-without", issue: 2, title: "Without rounds", state: "rejected", risk: "high", round: 0,
  pr: null, has_spec: false,
  history: [{from: "new", to: "rejected", at: "2026-01-01T00:00:00Z", note: null}],
  rounds: [],
  logs: [],
};

// ---------------------------------------------------------------- 4. main

/**
 * Describe the panel as it is now: its full text, the meta line's children,
 * the log buttons and the number of round boxes. Plain data, so it fits in JSON.
 */
function snapshot() {
  const body = byId["detail-body"];
  const all = body.descendants();
  // The first element with class "meta" in the panel is the line under the title.
  const meta = all.find(e => e.className === "meta");
  return {
    text: body.textContent,
    meta: meta.children.map(c => ({
      tag: c instanceof FakeElement ? c.tagName.toLowerCase() : "#text",
      text: c.textContent,
    })),
    logButtons: all.filter(e => e.tagName === "BUTTON" && e.className === "log").map(e => e.textContent),
    rounds: all.filter(e => e.className === "round").length,
    pres: all.filter(e => e.tagName === "PRE").map(e => e.textContent),
  };
}

/** Wait until all pending promises (our fake fetch calls) have settled. */
const settle = () => new Promise(r => setTimeout(r, 0));

/** Load the page script, render both fixtures, click the log button, print JSON. */
async function main() {
  const htmlPath = process.argv[2];
  if (!htmlPath) throw new Error("usage: node dashboard-render.js <dashboard.html>");
  const html = fs.readFileSync(htmlPath, "utf8");
  // The page has exactly one inline <script>. We run its body as-is.
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  if (!m) throw new Error("no <script> found in " + htmlPath);

  // The page's global scope. setInterval is a no-op: we do not want a poll loop.
  const ctx = vm.createContext({
    document, Node: FakeNode, fetch: fakeFetch, setInterval() {}, console,
  });
  // Running the script also runs its start-up refresh(), which draws the board.
  vm.runInContext(m[1], ctx, {filename: "dashboard.html"});
  await settle();

  // The card's meta line (badge, round, PR), to check the round text is its own item.
  const cardMeta = byId.board.descendants().filter(e => e.className === "meta")[1];
  const card = cardMeta.children.map(c => ({
    tag: c instanceof FakeElement ? c.tagName.toLowerCase() : "#text", text: c.textContent}));

  // Job WITH rounds and logs. Function declarations of the page are globals of ctx.
  ctx.renderDetail(WITH);
  const withBefore = snapshot();

  // Click the first log button, like a user. The page fetches the log and puts it
  // in a <pre>. A redraw (as on the next poll) must keep that <pre> under its button.
  const btn = byId["detail-body"].descendants().find(e => e.tagName === "BUTTON");
  const before = fetched.length;
  if (btn) btn.dispatch("click");
  await settle();
  const clickFetched = fetched.slice(before);
  ctx.renderDetail(WITH);
  const withAfterClick = snapshot();

  // Job WITHOUT rounds and logs.
  ctx.renderDetail(WITHOUT);
  const without = snapshot();

  process.stdout.write(JSON.stringify({
    logText: LOG_TEXT, card, with: withBefore, clickFetched, withAfterClick, without,
  }, null, 1) + "\n");
}

main().catch(e => {
  process.stderr.write(String(e && e.stack || e) + "\n");
  process.exit(1);
});
