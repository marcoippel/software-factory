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

  Issue #26 added a markdown renderer (build report, log Preview) and a log
  button that opens AND closes. Untrusted text must still never become HTML,
  so the fixtures hold script tags, <img onerror> and javascript:/data: links,
  and the snapshot reports every tag, link and "on..." attribute in the panel.

  Issue #28 added a Scores section: one row per scorer file, with its LABEL
  value next to the button. A score opens and closes like a log (same code)
  and starts in Preview. Its fixture holds the same kind of attacks.

  Reading guide:
    1. Fake DOM: FakeNode, FakeText, FakeElement and the fake document.
    2. Fake network: fetch() answers from fixed test data and records every URL.
       Each log name has its own text: one plain log, one markdown log.
       A score URL gets the markdown score text.
    3. Fixtures: one job WITH a (markdown) round, two scores and two logs,
       one job WITHOUT any of them.
    4. main(): load the page script, render both jobs, then click like a user:
       open a log, open a second one, switch Preview/Raw, redraw in between,
       and close a log again. Then open a score, switch it to Raw and close it.
       Print one JSON object with a snapshot of each step.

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
   * it away from its old parent. The browser does the same, so we copy it.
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
// A plain log: no markdown at all, so it must open in Raw.
const LOG_TEXT = "LOG LINE one\nLOG LINE two";
// A markdown log: it must open in Preview. It also carries HTML and bad links,
// which must stay text in BOTH views.
const MD_LOG = [
  "# Log title",
  "",
  "- step **one**",
  "- step `two`",
  "",
  "<script>alert(1)</script> and <img src=x onerror=alert(1)>",
  "[good](https://example.invalid/log) [evil](javascript:alert(1))",
].join("\n");
// The text per log name. An unknown name gets LOG_TEXT.
const LOGS = {"builder-round1.log": LOG_TEXT, "report.md.log": MD_LOG};
// A scorer's explanation, as the factory writes it: "LABEL: <value>" on line 1, then
// markdown. It carries HTML too, which must stay text in Preview and Raw.
const SCORE_MD = [
  "LABEL: approve",
  "",
  "## Why",
  "The job is **good**.",
  "",
  "<script>alert(1)</script> and <img src=x onerror=alert(1)>",
].join("\n");

/** The board data the page loads on start-up. One card, so card() is checked too. */
const BOARD = {
  states: ["building"],
  jobs: [{id: "001-a", issue: 1, title: "Card job", state: "building", risk: "low", round: 2, pr: null}],
};

/**
 * Fake fetch(): answers right away with fixed data. It always says "ok".
 * Logs get their text from LOGS (by the last part of the URL), any score gets
 * SCORE_MD, the job list gets BOARD, anything else gets {}.
 */
function fakeFetch(url) {
  fetched.push(url);
  const logName = url.includes("/logs/") ? decodeURIComponent(url.split("/logs/")[1]) : null;
  const body = logName !== null ? (LOGS[logName] || LOG_TEXT)
    : url.includes("/scores/") ? SCORE_MD : url === "/api/jobs" ? BOARD : {};
  return Promise.resolve({
    ok: true,
    status: 200,
    json: () => Promise.resolve(body),
    text: () => Promise.resolve(String(body)),
  });
}

// ---------------------------------------------------------------- 3. Fixtures

// A build report in markdown, like the builder writes. Besides the normal parts
// (headings, bold, lists, code) it holds attacks that must stay plain text:
// HTML tags, and links to javascript: and data: URLs. "Built it." is kept so the
// older check for the report text still holds.
const BUILD_MD = [
  "# Build report",
  "",
  "## What I did",
  "Built it. With **bold words** and `code span` here.",
  "",
  "1. first step",
  "2. second step",
  "",
  "- bullet one",
  "- bullet two",
  "",
  "```",
  "<script>alert(1)</script>",
  "```",
  "",
  "Raw HTML: <img src=x onerror=alert(1)>",
  "",
  "[ok](https://example.invalid/ok) [bad](javascript:alert(1)) [bad2](data:text/html,x)",
].join("\n");

// A job WITH one round (gate, review, markdown build report), two scores (one
// with a label, one without) and two logs: a plain one and a markdown one.
const WITH = {
  id: "001-with", issue: 1, title: "With rounds", state: "ready", risk: "low", round: 1,
  pr: "https://example.invalid/pr/1", has_spec: true,
  history: [{from: "new", to: "ready", at: "2026-01-01T00:00:00Z", note: "done"}],
  rounds: [{round: 1, gate: "PASS", reviews: {code: "PASS"}, build: BUILD_MD}],
  scores: [{name: "job-quality.md", scorer: "job-quality", label: "approve"},
           {name: "spec-quality.md", scorer: "spec-quality", label: null}],
  logs: ["builder-round1.log", "report.md.log"],
};

// A job WITHOUT rounds, scores and logs, like job #19 in the issue (rejected, no spec).
const WITHOUT = {
  id: "002-without", issue: 2, title: "Without rounds", state: "rejected", risk: "high", round: 0,
  pr: null, has_spec: false,
  history: [{from: "new", to: "rejected", at: "2026-01-01T00:00:00Z", note: null}],
  rounds: [],
  scores: [],
  logs: [],
};

// ---------------------------------------------------------------- 4. main

/**
 * Describe the panel as it is now, as plain data (so it fits in JSON):
 *   text        all visible text;            meta      the line under the title;
 *   logButtons  the show/hide log buttons;   rounds    number of round boxes;
 *   pres        text of every <pre>;         tags      every tag name, once;
 *   anchors     every link (href, rel, target, text);
 *   onAttrs     attribute names starting with "on" (must stay empty: no inline handlers);
 *   roundText   visible text of the first round's rendered build report;
 *   roundTags   tag names inside that build report;
 *   views       per open log or score (top to bottom), its pressed Preview/Raw button;
 *   mdCount     number of rendered-markdown boxes (build reports + log/score previews);
 *   scoreButtons the show/hide score buttons; scoreLabels  the label next to each;
 *   scoreTags   tag names inside the open score's preview (empty when none is open).
 */
function snapshot() {
  const body = byId["detail-body"];
  const all = body.descendants();
  // The first element with class "meta" in the panel is the line under the title.
  const meta = all.find(e => e.className === "meta");
  const round = all.find(e => e.className === "round");
  const roundMd = round ? round.descendants().find(e => e.className === "md") : null;
  const scoreRows = all.filter(e => e.tagName === "DIV" && e.className === "score");
  const scoreMd = scoreRows.flatMap(r => r.descendants()).find(e => e.className === "md");
  return {
    tags: [...new Set(all.map(e => e.tagName))].sort(),
    anchors: all.filter(e => e.tagName === "A").map(e => ({
      href: e.attributes.href, rel: e.attributes.rel, target: e.attributes.target, text: e.textContent})),
    onAttrs: all.flatMap(e => Object.keys(e.attributes).filter(k => k.toLowerCase().startsWith("on"))),
    roundText: roundMd ? roundMd.textContent : null,
    roundTags: roundMd ? [...new Set(roundMd.descendants().map(e => e.tagName))].sort() : [],
    views: all.filter(e => e.className === "views").map(v =>
      v.children.filter(b => b.attributes["aria-pressed"] === "true").map(b => b.textContent).join(",")),
    mdCount: all.filter(e => e.className === "md").length,
    text: body.textContent,
    meta: meta.children.map(c => ({
      tag: c instanceof FakeElement ? c.tagName.toLowerCase() : "#text",
      text: c.textContent,
    })),
    logButtons: all.filter(e => e.tagName === "BUTTON" && e.className === "log").map(e => e.textContent),
    scoreButtons: all.filter(e => e.tagName === "BUTTON" && e.className === "score").map(e => e.textContent),
    scoreLabels: all.filter(e => e.className === "label").map(e => e.textContent),
    scoreTags: scoreMd ? [...new Set(scoreMd.descendants().map(e => e.tagName))].sort() : [],
    rounds: all.filter(e => e.className === "round").length,
    pres: all.filter(e => e.tagName === "PRE").map(e => e.textContent),
  };
}

/** Wait until all pending promises (our fake fetch calls) have settled. */
const settle = () => new Promise(r => setTimeout(r, 0));

/** Find the log button for one log name in the panel as it is drawn now. */
function logButton(name) {
  return byId["detail-body"].descendants().find(
    e => e.tagName === "BUTTON" && e.className === "log" && e.textContent.endsWith(" " + name));
}

/** Find the show/hide button of one score, by scorer name. */
function scoreButton(scorer) {
  return byId["detail-body"].descendants().find(
    e => e.tagName === "BUTTON" && e.className === "score" && e.textContent.endsWith(" score " + scorer));
}

/** Find the Preview or Raw button of the n-th open item (0 = the first open log or score). */
function viewButton(n, label) {
  const views = byId["detail-body"].descendants().filter(e => e.className === "views")[n];
  return views && views.children.find(b => b.textContent === label);
}

/**
 * Click an element like a user, let the fake fetches finish, then redraw WITH
 * (like the next 10-second poll would) and return a snapshot.
 * A missing element is a test bug, so we throw with its description.
 */
async function clickAndRedraw(ctx, node, what) {
  if (!node) throw new Error("not found in the panel: " + what);
  node.dispatch("click");
  await settle();
  ctx.renderDetail(WITH);
  return snapshot();
}

/** Load the page script, render both fixtures, click through the logs, print JSON. */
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

  // Click the first log button, like a user. The page fetches the log and shows it.
  // A redraw (as on the next poll) must keep it open under its button.
  // The panel is not "open" here (openId is null), so the page's own loadDetail()
  // does not redraw; clickAndRedraw() calls renderDetail() for it.
  const before = fetched.length;
  const withAfterClick = await clickAndRedraw(ctx, logButton("builder-round1.log"), "log 1 button");
  const clickFetched = fetched.slice(before);

  // The steps below form one story; each snapshot is checked in e2e.py.
  // 1. Open the markdown log too: it must start in Preview.
  const mdOpen = await clickAndRedraw(ctx, logButton("report.md.log"), "log 2 button");
  // 2. Switch the markdown log (the 2nd open log) to Raw.
  const mdRaw = await clickAndRedraw(ctx, viewButton(1, "Raw"), "log 2 Raw button");
  // 3. Just a redraw (the poll): the Raw choice must stay.
  ctx.renderDetail(WITH);
  const mdRawRedraw = snapshot();
  // 4. Back to Preview.
  const mdPreview = await clickAndRedraw(ctx, viewButton(1, "Preview"), "log 2 Preview button");
  // 5. Close the plain log with the same button: it must be gone, also after a redraw.
  const closed = await clickAndRedraw(ctx, logButton("builder-round1.log"), "log 1 hide button");
  ctx.renderDetail(WITH);
  const closedRedraw = snapshot();

  // Scores (issue #28). The markdown log is still open (in Preview) below the Scores.
  // 6. Open the job-quality score: it must start in Preview and fetch the score URL.
  const beforeScore = fetched.length;
  const scoreOpen = await clickAndRedraw(ctx, scoreButton("job-quality"), "score button");
  const scoreFetched = fetched.slice(beforeScore);
  // 7. Switch the score (the 1st open item: Scores sit above Logs) to Raw.
  const scoreRaw = await clickAndRedraw(ctx, viewButton(0, "Raw"), "score Raw button");
  // 8. Close it with the same button.
  const scoreClosed = await clickAndRedraw(ctx, scoreButton("job-quality"), "score hide button");

  // Job WITHOUT rounds, scores and logs.
  ctx.renderDetail(WITHOUT);
  const without = snapshot();

  process.stdout.write(JSON.stringify({
    logText: LOG_TEXT, mdLog: MD_LOG, card, with: withBefore, clickFetched, withAfterClick,
    mdOpen, mdRaw, mdRawRedraw, mdPreview, closed, closedRedraw,
    scoreMd: SCORE_MD, scoreFetched, scoreOpen, scoreRaw, scoreClosed, without,
  }, null, 1) + "\n");
}

main().catch(e => {
  process.stderr.write(String(e && e.stack || e) + "\n");
  process.exit(1);
});
