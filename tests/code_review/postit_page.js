const fs = require("fs");
const page = fs.readFileSync(process.argv[2], "utf8");
const kind = process.argv[3];
const say = (value) => console.log(value ? 1 : 0);
function suggestionsOf(text) {
  const found = text.match(/<script type="application\/json" id="postit-suggestions">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no postit-suggestions element");
  return JSON.parse(JSON.parse(found[1]));
}
function lastScript(text) {
  const found = text.match(/<script>[\s\S]*?<\/script>/g) || [];
  const last = found[found.length - 1] || "";
  return last.slice("<script>".length, last.length - "</script>".length);
}
function block(source, name) {
  let start = source.indexOf("function " + name + "(");
  if (start < 0) throw new Error("no function " + name);
  if (source.slice(start - 6, start) === "async ") start -= 6;
  let depth = 0;
  for (let at = source.indexOf("{", start); at < source.length; at += 1) {
    if (source[at] === "{") depth += 1;
    else if (source[at] === "}") depth -= 1;
    if (depth === 0) return source.slice(start, at + 1);
  }
  throw new Error("no end of " + name);
}
function constant(source, name) {
  const found = source.match(new RegExp("const " + name + " = [^\\n]*;"));
  if (!found) throw new Error("no constant " + name);
  return found[0];
}
function marked(text) {
  const found = text.match(/<script type="application\/json" id="report">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no report element");
  return JSON.parse(found[1]);
}
function payloadOf(text) {
  const found = text.match(/<script type="application\/json" id="postit">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no postit element");
  return JSON.parse(JSON.parse(found[1]));
}
function raisedOf(text) {
  const found = text.match(/<script type="application\/json" id="postit-raised">([\s\S]*?)<\/script>/);
  if (!found) throw new Error("no postit-raised element");
  return JSON.parse(JSON.parse(found[1]));
}
const js = lastScript(page);
const real = payloadOf(page);
const realRaised = raisedOf(page);
const realSuggestions = suggestionsOf(page);
let postit = real;
let POSTIT = real.comments;
let POSTIT_IDS = new Set(POSTIT.map((comment) => comment.id));
let RAISED = realRaised;
let OFFDIFF = [];
const postitBoxes = new Map();
let postitButton = null;
let postitStatus = null;
let postitResult = null;
let postitLocked = false;
// The fake DOM of the node harness: a tree, so a case can read the page the way the browser holds it. A selector is a
// comma list of compounds joined by a space or a child combinator, each compound a tag, a class, an id or an attribute,
// which is the whole of what the page script asks its own document for.
let focusedNode = null;
function hasClass(node, name) {
  return (node.className || "").split(/\s+/).includes(name);
}
function stepsOf(path) {
  const parts = path.replace(/\s*>\s*/g, " > ").trim().split(/\s+/);
  const list = [];
  let combinator = " ";
  for (const part of parts) {
    if (part === ">") { combinator = ">"; continue; }
    list.push({ combinator, compound: part });
    combinator = " ";
  }
  return list;
}
function matchCompound(node, compound) {
  if (!node || node.nodeType !== 1) return false;
  const parts = compound.match(/[a-zA-Z][\w-]*|[.#][\w-]+|\[[^\]]*\]|\*/g) || [];
  if (parts.join("") !== compound) return false;
  for (const part of parts) {
    if (part === "*") continue;
    if (part[0] === ".") { if (!hasClass(node, part.slice(1))) return false; }
    else if (part[0] === "#") { if (node.id !== part.slice(1)) return false; }
    else if (part[0] === "[") {
      const value = node[part.slice(1, -1).split("=")[0]];
      if (value === undefined || value === null || value === false || value === "" || value === 0) return false;
    } else if (node.tagName !== part.toUpperCase()) return false;
  }
  return true;
}
function matchesAt(node, list, index) {
  if (!node || node.nodeType !== 1) return false;
  if (!matchCompound(node, list[index].compound)) return false;
  if (index === 0) return true;
  if (list[index].combinator === ">") return matchesAt(node.parentNode, list, index - 1);
  for (let up = node.parentNode; up; up = up.parentNode) if (matchesAt(up, list, index - 1)) return true;
  return false;
}
function matches(node, selector) {
  return selector.split(",").some((part) => {
    const list = stepsOf(part);
    return list.length > 0 && matchesAt(node, list, list.length - 1);
  });
}
function descendants(node) {
  const found = [];
  for (const kid of node.children || []) {
    if (kid.nodeType !== 1) continue;
    found.push(kid);
    found.push(...descendants(kid));
  }
  return found;
}
function detach(node) {
  const parent = node.parentNode;
  if (parent) parent.children = parent.children.filter((kid) => kid !== node);
  node.parentNode = null;
}
function fire(node, type, extra) {
  const event = { type, target: node, defaultPrevented: false, ...extra };
  event.preventDefault = () => { event.defaultPrevented = true; };
  let stopped = false;
  event.stopPropagation = () => { stopped = true; };
  for (let at = node; at && !stopped; at = at.parentNode) {
    for (const handler of ((at.handlers || {})[type] || [])) handler(event);
  }
  return event;
}
function fakeElement(tag) {
  const node = {
    tagName: tag.toUpperCase(), nodeType: 1, children: [], parentNode: null,
    className: "", value: "", checked: false, id: "", textContent: "", hidden: false, open: false, handlers: {}, style: {},
  };
  node.setAttribute = (name, value) => { node[name] = value; };
  node.removeAttribute = (name) => { if (name === "style") node.style = {}; else delete node[name]; };
  node.getBoundingClientRect = () => ({ left: 0, top: 0, right: 800, bottom: 600, width: 800, height: 600 });
  node.setPointerCapture = (id) => { node.captured = id; };
  node.releasePointerCapture = () => { node.captured = null; };
  node.cloneNode = (deep) => {
    const copy = fakeElement(tag);
    const skip = ["children", "parentNode", "handlers", "style", "classList"];
    for (const key of Object.keys(node)) if (!skip.includes(key) && typeof node[key] !== "function") copy[key] = node[key];
    copy.style = { ...node.style };
    if (deep) copy.append(...node.children.map((kid) => (kid.cloneNode ? kid.cloneNode(true) : { ...kid, parentNode: null })));
    return copy;
  };
  node.append = (...kids) => { for (const kid of kids) { detach(kid); kid.parentNode = node; node.children.push(kid); } };
  node.prepend = (...kids) => { for (const kid of kids) { detach(kid); kid.parentNode = node; node.children.unshift(kid); } };
  node.before = (kid) => {
    const parent = node.parentNode;
    if (!parent) return;
    kid.parentNode = parent;
    parent.children.splice(parent.children.indexOf(node), 0, kid);
  };
  node.replaceChildren = (...kids) => { node.children = []; node.append(...kids); };
  node.remove = () => {
    const parent = node.parentNode;
    if (parent) parent.children = parent.children.filter((kid) => kid !== node);
    node.parentNode = null;
  };
  node.querySelectorAll = (selector) => descendants(node).filter((kid) => matches(kid, selector));
  node.querySelector = (selector) => node.querySelectorAll(selector)[0] || null;
  node.closest = (selector) => {
    for (let at = node; at; at = at.parentNode) if (matches(at, selector)) return at;
    return null;
  };
  node.addEventListener = (name, handler) => {
    (node.handlers[name] = node.handlers[name] || []).push(handler);
    if (typeof node[name] !== "function") node[name] = handler;
  };
  node.focus = () => { node.focused = true; focusedNode = node; };
  node.select = () => { node.selectionStart = 0; node.selectionEnd = node.value.length; };
  node.scrollIntoView = () => { node.scrolled = true; };
  node.classList = {
    add: (...names) => { const seen = new Set(node.className.split(/\s+/).filter(Boolean)); names.forEach((name) => seen.add(name)); node.className = [...seen].join(" "); },
    remove: (...names) => { const seen = new Set(node.className.split(/\s+/).filter(Boolean)); names.forEach((name) => seen.delete(name)); node.className = [...seen].join(" "); },
    contains: (name) => hasClass(node, name),
    toggle: (name) => { if (hasClass(node, name)) node.classList.remove(name); else node.classList.add(name); },
  };
  Object.defineProperties(node, {
    parentElement: { get: () => node.parentNode },
    nextSibling: {
      get: () => {
        const parent = node.parentNode;
        return parent ? parent.children[parent.children.indexOf(node) + 1] || null : null;
      },
    },
    cells: { get: () => node.children.filter((kid) => kid.tagName === "TD" || kid.tagName === "TH") },
    rows: {
      get: () => {
        const parts = node.children.filter((kid) => kid.tagName === "THEAD" || kid.tagName === "TBODY" || kid.tagName === "TFOOT");
        const source = parts.length ? parts : [node];
        return source.flatMap((part) => part.children.filter((kid) => kid.tagName === "TR"));
      },
    },
    tHead: { get: () => node.children.find((kid) => kid.tagName === "THEAD") || null },
    isConnected: {
      get: () => {
        let at = node;
        while (at.parentNode) at = at.parentNode;
        return at === document.body;
      },
    },
  });
  if (node.tagName === "DIALOG") {
    node.showModal = () => { node.open = true; node.showModalCalls = (node.showModalCalls || 0) + 1; };
    node.close = () => {
      const was = node.open;
      node.open = false;
      if (was) fire(node, "close");
    };
  }
  return node;
}
const document = {
  body: null,
  handlers: {},
  createElement(tag) { return fakeElement(tag); },
  createTextNode(text) { return { nodeType: 3, textContent: text, parentNode: null }; },
  getElementById(id) { return descendants(document.body).find((kid) => kid.id === id) || null; },
  querySelector(selector) { return document.body.querySelector(selector); },
  querySelectorAll(selector) { return document.body.querySelectorAll(selector); },
  contains(node) { for (let at = node; at; at = at.parentNode) if (at === document.body) return true; return false; },
  addEventListener(name, handler) { (document.handlers[name] = document.handlers[name] || []).push(handler); },
};
document.body = fakeElement("body");
Object.defineProperty(globalThis, "window", {
  configurable: true,
  writable: true,
  value: { addEventListener: (name, handler) => document.addEventListener(name, handler), matchMedia: () => ({ matches: false }) },
});
Object.defineProperty(globalThis, "location", { configurable: true, writable: true, value: { hash: "" } });
// The page of a served session reads its token from the query of its address; a page opened from disk has none. The kinds
// that read the constants of the script set the address before they evaluate them.
function locate(protocol, search) {
  Object.defineProperty(globalThis, "location", { configurable: true, writable: true, value: { hash: "", protocol, search } });
}
const pageConstants = () => ["SESSION_TOKEN", "SERVED", "POST_URL"].map((name) => constant(js, name)).join("\n");
// The fetch of the page: every call recorded as (url, init), the answer whatever the case hands in.
const fetchCalls = [];
function fakeFetch(reply) {
  fetchCalls.length = 0;
  Object.defineProperty(globalThis, "fetch", {
    configurable: true,
    writable: true,
    value: (url, init) => { fetchCalls.push({ url, init }); return reply(); },
  });
}
const answering = (status, body) => () => Promise.resolve({ status, json: () => Promise.resolve(body) });
const wait = () => new Promise((resolve) => setTimeout(resolve, 0));
// The press of the bar of the page: the button, the send button of its confirm dialog, and the body the fetch carried.
async function postFromBar() {
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  bar.children[0].click();
  const dialog = document.querySelectorAll("dialog").find((node) => hasClass(node, "postit-confirm"));
  dialog.querySelector(".postit-send").click();
  await wait();
  return fetchCalls.map((call) => call.init.body);
}
const posted = () => answering(200, { status: "posted", review: { event: "COMMENT", id: 5101, url: null, comments: [] } });
function setup(payload, raised) {
  postit = payload;
  POSTIT = payload ? payload.comments : [];
  POSTIT_IDS = new Set(POSTIT.map((comment) => comment.id));
  RAISED = raised === undefined ? realRaised : raised;
  OFFDIFF = [];
  postitBoxes.clear();
  postitButton = null;
  postitStatus = null;
  postitResult = null;
  postitLocked = false;
  document.body = { children: [], append(...kids) { this.children.push(...kids); } };
}
if (kind === "columns") {
  eval(constant(js, "POSTIT_HEAD") + "\n" + block(js, "isFindingsTable"));
  const heads = marked(page).split("\n")
    .filter((line) => line.startsWith("| ID |") || line.startsWith("| Prior item |"))
    .map((line) => line.split("|").slice(1, -1).map((cell) => cell.trim()));
  const table = (names) => ({ tHead: { rows: [{ cells: names.map((name) => ({ textContent: name })) }] } });
  const findings = heads.filter((head) => head.includes("Severity"));
  const fyi = heads.find((head) => head.includes("Location") && !head.includes("Severity"));
  const prior = heads.find((head) => head.includes("Prior item"));
  say(findings.length === 4 && findings.every((head) => isFindingsTable(table(head)))
    && Boolean(fyi) && !isFindingsTable(table(fyi))
    && Boolean(prior) && !isFindingsTable(table(prior)));
}
if (kind === "cells") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox", "postitCell"].map((name) => block(js, name)).join("\n"));
  const speaker = (id) => {
    const cell = postitCell(id);
    return { cell, box: cell.children[0] };
  };
  const inline = speaker("B1");
  const twoLocations = speaker("H2");
  const noLocation = speaker("G2");
  const noLine = speaker("Q4");
  say(inline.cell.children.length === 1 && Boolean(inline.box) && inline.box.tagName === "INPUT"
    && inline.box.type === "checkbox" && inline.box.className === "postit-box" && inline.box.value === "B1"
    && inline.box["aria-label"] === "Post it B1" && inline.box.checked === false && inline.box.disabled !== true
    && twoLocations.cell.children.length === 1 && Boolean(twoLocations.box) && twoLocations.box.value === "H2"
    && twoLocations.box.checked === false && twoLocations.box.disabled !== true
    && twoLocations.box["aria-label"] === "Post it H2"
    && noLocation.box.value === "G2" && noLocation.box.disabled !== true && noLocation.box["aria-label"] === "Post it G2"
    && noLine.box.value === "Q4" && noLine.box.disabled !== true && noLine.box["aria-label"] === "Post it Q4");
}
if (kind === "labels") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox"].map((name) => block(js, name)).join("\n"));
  const noDraft = real.comments.map((comment) => (comment.id === "L1" ? { ...comment, draft: null } : comment));
  setup({ ...real, comments: noDraft });
  const open = ["B1", "H2", "G2", "Q4", "L1"].map((id) => postitBox(id));
  const ids = ["B1", "H2", "G2", "Q4", "L1"];
  const postable = open.every((box, at) => box.disabled !== true && box["aria-label"] === "Post it " + ids[at]);
  setup({ ...real, comments: [] });
  const range = postitBox("B1");
  say(postable && range.disabled === true && range["aria-label"] === "Post it B1 (range target)");
}
if (kind === "offdiff-box") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox"].map((name) => block(js, name)).join("\n"));
  setup({ ...real, comments: real.comments.filter((comment) => comment.id !== "Q2") });
  OFFDIFF = ["Q2"];
  const off = postitBox("Q2");
  const range = postitBox("Q9");
  const open = postitBox("B1");
  say(off.disabled === true && off["aria-label"] === "Post it Q2 (not on a changed line)" && !postitBoxes.has("Q2")
    && range.disabled === true && range["aria-label"] === "Post it Q9 (range target)"
    && open.disabled !== true && open["aria-label"] === "Post it B1");
}
if (kind === "payload-locations") {
  eval(["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox"].map((name) => block(js, name)).join("\n"));
  const two = { id: "H2", severity: "HIGH", path: "src/order.ts", start: 10, end: 14, draft: "+1 Could we rethrow after logging the ids?" };
  setup({ ...real, comments: [...real.comments.filter((comment) => comment.id !== "H2"), two] }, {});
  const boxTwo = postitBox("H2");
  const boxNone = postitBox("G2");
  const boxNulls = postitBox("Q4");
  say(boxTwo.disabled !== true && boxTwo["aria-label"] === "Post it H2"
    && boxNone.disabled !== true && boxNone["aria-label"] === "Post it G2"
    && boxNulls.disabled !== true && boxNulls["aria-label"] === "Post it Q4");
}
if (kind === "off-boxes") {
  locate("http:", "?token=t");
  eval(pageConstants() + "\n" + ["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox", "postitCell", "confirmPostit", "postitPanel"].map((name) => block(js, name)).join("\n"));
  setup(real);
  postitPanel();
  const live = postitBox("B1");
  const off = postitCell("F1").children[0];
  setPostitBoxes("F1", true);
  const apart = Boolean(off) && off.checked === false && !postitBoxes.has("F1");
  if (off) off.checked = true;
  refreshPostit();
  const counted = checkedIds().length === 0;
  live.checked = true;
  live.change();
  const on = postitButton.disabled === false && checkedIds().join(",") === "B1";
  live.checked = false;
  live.change();
  say(apart && counted && on && postitButton.disabled === false && checkedIds().length === 0);
}
if (kind === "panel-empty") {
  locate("http:", "?token=t");
  eval(pageConstants() + "\n" + block(js, "postitPanel"));
  setup({ ...real, comments: [] });
  postitPanel();
  say(document.body.children.length === 0);
}
if (kind === "panel-ready") {
  locate("http:", "?token=t");
  eval(pageConstants() + "\n" + ["confirmPostit", "refreshPostit", "postitPanel"].map((name) => block(js, name)).join("\n"));
  setup(real);
  postitPanel();
  const bar = document.body.children[0];
  const button = bar && bar.children[0];
  const status = bar && bar.children[1];
  say(document.body.children.length === 1 && Boolean(bar) && bar.className === "postit-bar" && Boolean(button)
    && button.textContent === "Review..." && button.disabled === false
    && Boolean(status) && status["role"] === "status");
}
// The posting flow, over the tree of a whole page: the address the page was opened from decides whether it can post, and
// every case below ticks boxes of the findings table, presses the button of the bar and answers the fake fetch.
if (kind.startsWith("post-")) {
  const addresses = { "post-file": ["file:", ""], "post-notoken": ["http:", ""], "post-filetoken": ["file:", "?token=t"] };
  const [protocol, search] = addresses[kind] || ["http:", "?token=t"];
  locate(protocol, search);
  if (kind === "post-offdiff") payloadPage({ ...real, comments: real.comments.filter((comment) => comment.id !== "Q2") }, ["Q2"]);
  else payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  postitPanel();
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  const button = bar.children[0];
  const status = bar.children[1];
  const mark = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row.cells[0].children[0];
    box.checked = true;
    box.change();
  };
  const confirmation = () => document.querySelectorAll("dialog").find((node) => hasClass(node, "postit-confirm")) || null;
  const pressed = () => {
    button.click();
    return confirmation();
  };
  const choose = (dialog) => dialog.querySelector(".postit-send").click();
  const cancel = (dialog) => dialog.querySelectorAll("button").find((node) => node.textContent === "Cancel").click();
  const radios = (dialog) => dialog.querySelectorAll("input").filter((node) => node.type === "radio");
  const pick = (dialog, value) => { const radio = radios(dialog).find((node) => node.value === value); radio.checked = true; radio.change(); };
  const typeBody = (dialog, text) => { const area = dialog.querySelector("#postit-review-body"); area.value = text; fire(area, "input"); };
  const textOf = (dialog, selector) => { const node = dialog.querySelector(selector); return node ? node.textContent : null; };
  const AW = "Approve is a stronger action: GitHub records your approval under your name, and it can let the pull request merge.";
  const RW = "Request changes is a stronger action: GitHub records a review under your name that asks for changes before merging.";
  const COMMENT_HINT = "A Comment review needs a ticked comment or a review body.";
  const REQUEST_HINT = "Request changes needs a review body.";
  const placed = [{ id: "B1", location: "src/pay.ts:30-32" }, { id: "G2", location: "general" }];
  const reviewAnswer = (event, url) => answering(200, { status: "posted", review: { event, id: 5101, url, comments: placed } });
  const failedAnswer = (error) => answering(502, { status: "failed", attempt: { event: "APPROVE", comments: placed, error } });
  const texts = (node) => descendants(node).map((kid) => kid.textContent);
  const two = () => { mark("B1"); mark("G2"); };
  const run = async () => {
    if (kind === "post-served") {
      const before = button.disabled === false && status.textContent === "";
      say(before && button.textContent === "Review..." && fetchCalls.length === 0 && confirmation() === null);
    }
    if (kind === "post-file" || kind === "post-notoken" || kind === "post-filetoken") {
      mark("B1");
      say(button.disabled === true && status.textContent === "Posting needs this page opened by code_review.py serve."
        && fetchCalls.length === 0);
    }
    if (kind === "post-single") {
      fakeFetch(reviewAnswer("COMMENT", null));
      mark("B1");
      const shown = texts(pressed());
      say(shown.includes("Post a review to " + real.target + " with 1 comment?") && !shown.some((text) => text.includes("with 1 comments")));
    }
    if (kind === "post-links") {
      fakeFetch(reviewAnswer("COMMENT", "javascript:alert(1)"));
      two();
      choose(pressed());
      await wait();
      const links = descendants(bar).filter((node) => node.tagName === "A");
      const unsafe = links[0];
      say(links.length === 1 && unsafe.textContent === "Open the review" && !unsafe.href && !unsafe.target && !unsafe.rel
        && status.textContent === "Review posted: Comment, 2 comments.");
    }
    if (kind === "post-403") {
      fakeFetch(answering(403, { status: "forbidden" }));
      two();
      choose(pressed());
      await wait();
      say(status.textContent === "The server refused the request (403)." && button.disabled === false
        && descendants(bar).filter((node) => node.tagName === "LI").length === 0);
    }
    if (kind === "post-offdiff") {
      const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "Q2");
      const off = row.cells[0].children[0];
      mark("G2");
      const dialog = pressed();
      const everything = texts(dialog).join("\n");
      say(off.disabled === true && off["aria-label"] === "Post it Q2 (not on a changed line)"
        && textOf(dialog, ".postit-confirm-title") === "Post a review to " + real.target + " with 1 comment?"
        && dialog.querySelectorAll(".postit-confirm-head").map((node) => node.textContent).join("|") === "G2 · GAP · general"
        && !everything.includes("Q2"));
    }
    if (kind === "post-dialog") {
      fakeFetch(reviewAnswer("COMMENT", null));
      two();
      const dialog = pressed();
      const draftOf = (id) => real.comments.find((comment) => comment.id === id).draft;
      const heads = dialog.querySelectorAll(".postit-confirm-head").map((node) => node.textContent);
      const bodies = dialog.querySelectorAll(".postit-confirm-body");
      const items = dialog.querySelectorAll(".postit-confirm-item");
      const choices = radios(dialog);
      const labels = dialog.querySelector(".postit-confirm-actions").children.map((node) => node.textContent);
      const open = dialog.open === true && dialog["aria-label"] === "Post review" && fetchCalls.length === 0
        && textOf(dialog, ".postit-confirm-title") === "Post a review to " + real.target + " with 2 comments?"
        && dialog.querySelectorAll("ul").length === 1 && items.length === 2
        && items.every((node) => node.children.length === 2 && node.children[0].tagName === "P" && node.children[1].tagName === "PRE")
        && heads.join("|") === "B1 · BLOCK · src/pay.ts:30-32|G2 · GAP · general"
        && bodies.map((node) => node.textContent).join("|") === [draftOf("B1"), draftOf("G2")].join("|")
        && textOf(dialog, ".postit-confirm-note") === "Comments with no line go into the review body, after your text."
        && textOf(dialog, "legend") === "Action"
        && choices.map((node) => node.value).join() === "COMMENT,APPROVE,REQUEST_CHANGES"
        && choices.every((node) => node.name === "postit-event") && choices.map((node) => node.checked).join() === "true,false,false"
        && textOf(dialog, ".postit-warning") === "" && dialog.querySelector(".postit-warning")["aria-live"] === "polite"
        && dialog.querySelector("#postit-review-body").value === "" && textOf(dialog, ".postit-review-body .postit-editor-label") === "Review body (optional)"
        && textOf(dialog, ".postit-hint") === "" && labels.join("|") === "Cancel|Post review: Comment"
        && dialog.querySelector(".postit-send").disabled === false;
      cancel(dialog);
      await wait();
      say(open && dialog.open === false && confirmation() === null && fetchCalls.length === 0
        && button.disabled === false && status.textContent === "");
    }
    if (kind === "post-bodies-text") {
      const editorOf = (id) => sectionOf(id).children.find((node) => hasClass(node, "postit-editor")).children.find((node) => node.tagName === "TEXTAREA");
      const first = editorOf("B1");
      first.value = "<b>x</b>";
      fire(first, "input");
      const second = editorOf("G1");
      second.value = "   ";
      fire(second, "input");
      mark("B1");
      mark("G1");
      const dialog = pressed();
      const bodies = dialog.querySelectorAll(".postit-confirm-body");
      say(bodies.map((node) => node.textContent).join("|") === "<b>x</b>|(empty)" && bodies.every((node) => node.children.length === 0)
        && descendants(dialog).every((node) => node.tagName !== "B"));
    }
    if (kind === "post-action") {
      two();
      const dialog = pressed();
      const send = dialog.querySelector(".postit-send");
      pick(dialog, "APPROVE");
      const approve = send.textContent === "Post review: Approve" && textOf(dialog, ".postit-warning") === AW && send.disabled === false
        && radios(dialog).map((node) => node.checked).join() === "false,true,false";
      pick(dialog, "REQUEST_CHANGES");
      const request = send.textContent === "Post review: Request changes" && textOf(dialog, ".postit-warning") === RW && send.disabled === false;
      pick(dialog, "COMMENT");
      say(approve && request && send.textContent === "Post review: Comment" && textOf(dialog, ".postit-warning") === "");
    }
    if (kind === "post-zero") {
      const first = pressed();
      const send = first.querySelector(".postit-send");
      const empty = textOf(first, ".postit-confirm-title") === "Post a review to " + real.target + " with 0 comments?"
        && first.querySelector("ul") === null && first.querySelector(".postit-confirm-note") === null;
      const comment = send.disabled === true && textOf(first, ".postit-hint") === COMMENT_HINT;
      typeBody(first, "LGTM");
      const typed = send.disabled === false && textOf(first, ".postit-hint") === "";
      typeBody(first, "");
      pick(first, "APPROVE");
      const approve = send.disabled === false && textOf(first, ".postit-hint") === "";
      pick(first, "REQUEST_CHANGES");
      const request = send.disabled === true && textOf(first, ".postit-hint") === REQUEST_HINT;
      cancel(first);
      mark("B1");
      const inline = pressed();
      pick(inline, "REQUEST_CHANGES");
      const refused = inline.querySelector(".postit-send").disabled === true && textOf(inline, ".postit-hint") === REQUEST_HINT;
      cancel(inline);
      mark("G2");
      const general = pressed();
      pick(general, "REQUEST_CHANGES");
      say(empty && comment && typed && approve && request && refused
        && general.querySelector(".postit-send").disabled === false && textOf(general, ".postit-hint") === "");
    }
    if (kind === "post-send") {
      fakeFetch(reviewAnswer("APPROVE", null));
      mark("L2");
      mark("B1");
      const dialog = pressed();
      pick(dialog, "APPROVE");
      typeBody(dialog, "Ship it.");
      choose(dialog);
      const during = status.textContent === "Posting..." && button.disabled === true;
      const wanted = JSON.stringify({ ...postitSelection(), event: "APPROVE", body: "Ship it." });
      await wait();
      const call = fetchCalls[0] || {};
      const init = call.init || {};
      say(during && fetchCalls.length === 1 && call.url === "/post" && init.method === "POST"
        && JSON.stringify(init.headers) === JSON.stringify({ "Content-Type": "application/json", "X-Postit-Token": "t" })
        && init.body === wanted && JSON.parse(init.body).comments.map((comment) => comment.id).join() === "B1,L2"
        && JSON.parse(init.body).event === "APPROVE" && JSON.parse(init.body).body === "Ship it.");
    }
    if (kind === "post-posted") {
      fakeFetch(reviewAnswer("APPROVE", "https://git.example.test/acme/widget/pull/12#pullrequestreview-5101"));
      two();
      const dialog = pressed();
      pick(dialog, "APPROVE");
      choose(dialog);
      await wait();
      const links = descendants(bar).filter((node) => node.tagName === "A");
      const rows = descendants(bar).filter((node) => node.tagName === "LI").map((node) => node.textContent);
      say(status.textContent === "Review posted: Approve, 2 comments." && links.length === 1
        && links[0].textContent === "Open the review" && links[0].href === "https://git.example.test/acme/widget/pull/12#pullrequestreview-5101"
        && links[0].rel === "noopener noreferrer" && links[0].target === "_blank"
        && rows.filter((text) => text.includes(" · ")).join("|") === "B1 · src/pay.ts:30-32|G2 · general"
        && button.disabled === true);
    }
    if (kind === "post-failed") {
      fakeFetch(failedAnswer("gh: <b>Can not</b> approve"));
      two();
      const dialog = pressed();
      pick(dialog, "APPROVE");
      choose(dialog);
      await wait();
      const rows = descendants(bar).filter((node) => node.tagName === "LI");
      say(status.textContent === "The review was not posted:" && rows.map((node) => node.textContent).join("|") === "gh: <b>Can not</b> approve"
        && rows.every((node) => node.children.length === 0) && descendants(bar).every((node) => node.tagName !== "B")
        && button.disabled === false && pressed() !== null);
    }
    if (kind === "post-persist") {
      two();
      const first = pressed();
      pick(first, "APPROVE");
      typeBody(first, "Ship it.");
      cancel(first);
      const second = pressed();
      say(second !== first && second.querySelector("#postit-review-body").value === "Ship it."
        && radios(second).map((node) => node.checked).join() === "true,false,false"
        && textOf(second, ".postit-warning") === "" && fetchCalls.length === 0);
    }
    if (kind === "post-rejected") {
      const problems = ["comments[0].draft: G2 has no draft: the body must be a non-empty string", "comments[1].head_sha: stale"];
      fakeFetch(answering(422, { status: "rejected", problems }));
      two();
      choose(pressed());
      await wait();
      const rows = descendants(bar).filter((node) => node.tagName === "LI").map((node) => node.textContent);
      say(status.textContent === "Nothing was posted:" && rows.join("|") === problems.join("|") && button.disabled === false);
    }
    if (kind === "post-down") {
      fakeFetch(() => Promise.reject(new TypeError("Failed to fetch")));
      two();
      choose(pressed());
      await wait();
      say(status.textContent === "The server is not running: the session ended after posting or after its timeout."
        && button.disabled === false);
    }
  };
  run().catch(() => say(0));
}
if (kind === "empty-columns") {
  const head = JSON.parse(js.match(/const POSTIT_HEAD = (\[[^\]]*\]);/)[1]);
  eval(constant(js, "POSTIT_HEAD") + "\n" + ["isFindingsTable", "postitBox", "postitCell", "postitColumns"].map((name) => block(js, name)).join("\n"));
  const table = () => {
    const cells = head.map((name) => ({ textContent: name }));
    const row = { cells: [{ textContent: "B1" }, { textContent: "BLOCK" }, { textContent: "pay.ts:30" }, { textContent: "code-qa" }, { textContent: "a title" }] };
    row.prepend = (cell) => row.cells.unshift(cell);
    return { tHead: { rows: [{ cells, prepend: (cell) => cells.unshift(cell) }] }, rows: [row], querySelectorAll: () => [row] };
  };
  const columns = (payload) => {
    setup(payload);
    const box = table();
    globalThis.out = { querySelectorAll: () => [box] };
    postitColumns();
    return [box.tHead.rows[0].cells.length, box.rows[0].cells.length];
  };
  const empty = columns({ ...real, comments: [] });
  const full = columns(real);
  say(empty[0] === head.length && empty[1] === 5 && full[0] === head.length + 1 && full[1] === 6);
}
if (kind === "jumps") {
  eval(constant(js, "OPEN_SECTIONS") + "\n" + ["sectionId", "details", "countFindings", "grouped", "groupCount", "span", "section"].map((name) => block(js, name)).join("\n"));
  const element = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };
  const ids = new Set();
  for (const line of marked(page).split("\n")) {
    if (!line.startsWith("## ")) continue;
    for (const node of section(element("h2", line.slice(3)), [])) if (node && node.id) ids.add(node.id);
  }
  const jumps = JSON.parse(js.match(/const JUMP = (\[[\s\S]*?\]);/)[1]);
  say(jumps.length > 0 && jumps.every((entry) => ids.has(entry[1])));
}
if (kind === "columns-dom") {
  eval(constant(js, "POSTIT_HEAD") + "\n" + ["isFindingsTable", "postitBox", "postitCell", "postitColumns"].map((name) => block(js, name)).join("\n"));
  const head = JSON.parse(js.match(/const POSTIT_HEAD = (\[[^\]]*\]);/)[1]);
  const draw = (names, list) => {
    const cells = names.map((name) => ({ textContent: name, className: "" }));
    const rows = list.map((id) => {
      const row = { cells: [{ textContent: id, className: "" }, ...names.slice(1).map(() => ({ textContent: "", className: "" }))] };
      row.prepend = (cell) => row.cells.unshift(cell);
      return row;
    });
    return {
      tHead: { rows: [{ cells, prepend: (cell) => cells.unshift(cell) }] },
      rows,
      querySelectorAll: () => rows,
    };
  };
  const groups = [["B1", "H2"], ["H1", "L2"], ["G2", "G1"], ["N1", "Q4"]];
  const findings = groups.map((list) => draw(head, list));
  const fyi = draw(["ID", "Location", "Sources", "Title"], ["Q2"]);
  const prior = draw(["Prior item", "Title", "Status"], ["r1:H1"]);
  const short = draw(["ID", "Severity", "Location", "Title"], ["L1"]);
  const tables = [...findings, fyi, prior, short];
  setup(real);
  globalThis.out = { querySelectorAll: () => tables };
  postitColumns();
  const postable = new Set(POSTIT.map((comment) => comment.id));
  const first = (node) => node.tHead.rows[0].cells[0];
  const boxOf = (row, id) => {
    const cell = row.cells[0];
    const box = cell.children[0];
    const aria = postable.has(id) ? "Post it " + id : "Post it " + id + " (range target)";
    return cell.tagName === "TD" && cell.className === "postit-cell" && cell.children.length === 1
      && box.tagName === "INPUT" && box.type === "checkbox" && box.value === id && box.checked === false
      && box.disabled !== postable.has(id) && box["aria-label"] === aria;
  };
  let carried = 0;
  findings.forEach((table, at) => {
    if (first(table).textContent !== "Post it" || first(table).className !== "postit-head") return;
    if (table.tHead.rows[0].cells.length !== head.length + 1) return;
    table.rows.forEach((row, index) => {
      const id = groups[at][index];
      if (row.cells.length !== head.length + 1) return;
      if (boxOf(row, id)) carried += 1;
    });
  });
  const boxes = tables.reduce((total, table) => total
    + table.rows.reduce((sum, row) => sum + (row.cells[0].children || []).length, 0), 0);
  const untouched = (table, name, size) => first(table).textContent === name && first(table).className === ""
    && table.tHead.rows[0].cells.length === size
    && table.rows.every((row) => row.cells.length === size && row.cells[0].className === "");
  say(carried === 8 && boxes === 8
    && untouched(fyi, "ID", 4) && untouched(prior, "Prior item", 3) && untouched(short, "ID", 4));
}
if (kind === "selection") {
  eval(constant(js, "drafts") + "\n" + ["checkedIds", "refreshPostit", "setPostitBoxes", "postitBox", "postitSelection"].map((name) => block(js, name)).join("\n"));
  setup(real);
  const later = postitBox("L2");
  const earlier = postitBox("B1");
  postitBox("N1");
  later.checked = true;
  later.change();
  earlier.checked = true;
  earlier.change();
  const picked = JSON.parse(JSON.stringify(postitSelection(), null, 2));
  const kept = ["schema", "target", "round", "head_sha", "report", "event", "body"];
  const whole = (comment) => JSON.stringify(real.comments.find((one) => one.id === comment.id));
  say(Object.keys(picked).join(",") === "schema,target,round,head_sha,report,event,body,comments"
    && kept.every((key) => picked[key] === real[key])
    && picked.comments.map((comment) => comment.id).join(",") === "B1,L2"
    && picked.comments.every((comment) => JSON.stringify(comment) === whole(comment)));
}

// The page the modal opens over: the tree marked builds out of the report, section by section, as the browser holds it.
// Every node comes from the markdown of the round, and the label of each block of an explanation is read off the line that
// writes it, so what the modal shows is compared against the report and not against the script that moves the nodes.
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function rowCells(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}
function plainCell(text) {
  return text.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").trim();
}
function tableFrom(lines) {
  const table = el("table");
  const head = el("thead");
  const headRow = el("tr");
  for (const name of rowCells(lines[0])) headRow.append(el("th", name));
  head.append(headRow);
  const body = el("tbody");
  for (const line of lines.slice(2)) {
    const row = el("tr");
    for (const name of rowCells(line)) row.append(el("td", plainCell(name)));
    body.append(row);
  }
  table.append(head, body);
  return table;
}
function bodyOf(lines, heading) {
  const start = lines.findIndex((line) => line.startsWith("## " + heading));
  const body = [];
  for (let at = start + 1; start >= 0 && at < lines.length && !lines[at].startsWith("## "); at++) body.push(lines[at]);
  return body;
}
function fyiIds(lines) {
  const body = bodyOf(lines, "Findings");
  const start = body.findIndex((line) => line.startsWith("### FYI"));
  const ids = [];
  let at = start + 1;
  while (start >= 0 && at < body.length && !body[at].trim().startsWith("|")) at += 1;
  for (at += 2; start >= 0 && at < body.length && body[at].trim().startsWith("|"); at++) ids.push(rowCells(body[at])[0]);
  return ids;
}
function flowNodes(lines) {
  const block = el("pre");
  block.className = "mermaid";
  block.textContent = bodyOf(lines, "Flow").join("\n");
  return block;
}
function findingsNodes(lines) {
  const body = bodyOf(lines, "Findings");
  const nodes = [];
  for (let at = 0; at < body.length; at++) {
    if (body[at].startsWith("### ")) {
      nodes.push(el("h3", body[at].slice(4)));
      continue;
    }
    if (!body[at].trim().startsWith("|")) continue;
    const rows = [];
    for (; at < body.length && body[at].trim().startsWith("|"); at++) rows.push(body[at]);
    at -= 1;
    nodes.push(tableFrom(rows));
  }
  return nodes;
}
function labelOf(line, quoted) {
  if (quoted) return line.startsWith("Draft comment:") ? "draft" : "raised";
  if (line.startsWith("Sources: ")) return "sources";
  if (line.startsWith("Example: ")) return "example";
  if (line.startsWith("Suggested fix:")) return "fix";
  if (line.startsWith("Already raised by ")) return "raised";
  if (line.startsWith("Locations: ") || line.startsWith("Outside the diff: ")) return "aside";
  return "text";
}
function explanationGroups(lines) {
  const body = bodyOf(lines, "Explanation");
  const groups = [];
  let group = null;
  for (let at = 0; at < body.length; at++) {
    const line = body[at];
    if (line.startsWith("### ")) {
      group = { id: line.slice(4).split(" ")[0], heading: el("h3", line.slice(4)), blocks: [] };
      groups.push(group);
      continue;
    }
    if (!group || !line.trim()) continue;
    if (line === "---") {
      group.blocks.push({ label: "rule", node: el("hr") });
      continue;
    }
    if (line.startsWith("```")) {
      const fence = [];
      for (at += 1; at < body.length && !body[at].startsWith("```"); at++) fence.push(body[at]);
      const pre = el("pre");
      pre.append(el("code", fence.join("\n")));
      group.blocks.push({ label: "code", node: pre });
      continue;
    }
    if (line.startsWith("> ")) {
      const quoted = [];
      for (; at < body.length && body[at].startsWith("> "); at++) quoted.push(body[at].slice(2));
      at -= 1;
      group.blocks.push({ label: labelOf(quoted[0], true), node: el("blockquote", quoted.join("\n")) });
      continue;
    }
    const label = labelOf(line, false);
    group.blocks.push({ label, node: el("p", line) });
    if (label === "fix" && body[at + 1] && body[at + 1].startsWith("```")) {
      for (at += 1; at + 1 < body.length && !body[at + 1].startsWith("```"); at++) {} 
      at += 1;
    }
  }
  return groups;
}
function buildPage() {
  const markdown = marked(page);
  const lines = markdown.split("\n");
  document.body = fakeElement("body");
  const report = el("script");
  report.id = "report";
  report.textContent = JSON.stringify(markdown);
  document.body.append(report);
  const out = el("div");
  out.id = "out";
  document.body.append(out);
  const groups = explanationGroups(lines);
  out.append(el("h1", lines.find((line) => line.startsWith("# ")).slice(2)));
  out.append(el("h2", "Flow"), flowNodes(lines));
  out.append(el("h2", "Findings"), ...findingsNodes(lines));
  out.append(el("h2", "Explanation"), ...groups.flatMap((group) => [group.heading, ...group.blocks.map((block) => block.node)]));
  const expected = {};
  for (const group of groups) expected[group.id] = group.blocks.map((block) => block.label).filter((label) => label !== "rule");
  return { markdown, expected, fyi: fyiIds(lines) };
}
// The page a round with a payload opens over: the tree of the report plus the two script elements the page reads its
// payload and the logins of the items already raised from, so the script sees what the browser hands it.
function payloadPage(doc = real, offdiff = null) {
  const spec = buildPage();
  const payload = el("script");
  payload.id = "postit";
  payload.textContent = JSON.stringify(JSON.stringify(doc));
  const raised = el("script");
  raised.id = "postit-raised";
  raised.textContent = JSON.stringify(JSON.stringify(realRaised));
  const suggestions = el("script");
  suggestions.id = "postit-suggestions";
  suggestions.textContent = JSON.stringify(JSON.stringify(realSuggestions));
  document.body.append(payload, raised, suggestions);
  if (offdiff) {
    const off = el("script");
    off.id = "postit-offdiff";
    off.textContent = JSON.stringify(JSON.stringify(offdiff));
    document.body.append(off);
  }
  return spec;
}
// The labels the page shows for one finding, read off the tree the modal holds.
function labelsOf(box) {
  return box.children.filter((node) => node.tagName !== "H3" && !hasClass(node, "finding-review")).map((node) => {
    if (!node.tagName) return "text";
    if (node.tagName === "PRE") return "code";
    if (node.tagName === "BLOCKQUOTE") return labelOf(node.textContent, true);
    if (node.tagName === "P") return labelOf(node.textContent, false);
    return node.tagName.toLowerCase();
  });
}
function pageSource(source) {
  const consts = source.split("\n").filter((line) => /^(const|let) [A-Za-z_$]/.test(line)).join("\n");
  const names = [...source.matchAll(/^(?:async )?function ([A-Za-z0-9_$]+)\(/gm)].map((found) => found[1]);
  return consts + "\n" + names.map((name) => block(source, name)).join("\n");
}
function rowOf(id) {
  return document.querySelectorAll("tbody tr").find((row) => row.cells.length && row.cells[0].textContent.trim() === id) || null;
}
function sectionOf(id) {
  const node = document.getElementById(id);
  return node ? node.closest("section.finding") : null;
}
function dialogOf() {
  return document.querySelectorAll("dialog")[0] || null;
}
const reviewOf = (id) => sectionOf(id).children.find((node) => hasClass(node, "finding-review")) || { tagName: "MISSING", textContent: "missing", handlers: {}, click() {} };
const rowFor = (id) => document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
const tableBox = (id) => rowFor(id).cells[0].children[0];
const openRow = (id) => fire(rowFor(id).cells[2], "click");
if (kind === "modal-dialog") {
  const spec = buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  const held = document.getElementById("out").querySelectorAll("section.finding").map((box) => ({ box, children: [...box.children] }));
  findingModal();
  const dialog = dialogOf();
  const ids = document.querySelectorAll("[id]").map((node) => node.id);
  const carried = Boolean(dialog) && dialog.tagName === "DIALOG" && dialog.className === "finding-dialog" && dialog.open === false
    && dialog.closest("#out") === null && document.contains(dialog)
    && dialog.children.length === held.length + 1
    && dialog.children[0].tagName === "BUTTON" && dialog.children[0].className === "finding-close" && dialog.children[0].textContent !== ""
    && held.length === Object.keys(spec.expected).length
    && dialog.children.slice(1).every((node, at) => node === held[at].box);
  const moved = held.every(({ box, children }) => box.children.length === children.length
    && box.children.every((node, at) => node === children[at]));
  const ordered = held.every(({ box }) => box.children[0].tagName === "H3" && box.children[0].id !== ""
    && spec.expected[box.children[0].id] !== undefined
    && labelsOf(box).join(",") === spec.expected[box.children[0].id].join(","));
  const headed = held.every(({ box }) => ["f-id", "f-place", "f-title"].every((name) => box.children[0].children.some((node) => hasClass(node, name)))
    && box.children[0].children.some((node) => hasClass(node, "sev")));
  const filled = held.every(({ box }) => box.children.slice(1).every((node) => node.children.length > 0 || node.textContent.trim() !== ""));
  say(document.querySelectorAll("dialog").length === 1 && carried && moved && ordered && headed && filled
    && document.getElementById("explanation") === null
    && document.getElementById("out").querySelectorAll("section.finding").length === 0
    && document.getElementById("B1") !== null && ids.length === new Set(ids).size);
}
if (kind === "modal-row") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const row = rowOf("B1");
  const fyi = rowOf("F1");
  const closed = Boolean(dialog) && dialog.open === false;
  fire(row.cells[1], "click");
  say(closed && row["data-finding"] === "B1" && hasClass(row, "finding-row")
    && (fyi === null || (fyi["data-finding"] === undefined && !hasClass(fyi, "finding-row")))
    && dialog.open === true && dialog.showModalCalls === 1
    && sectionOf("B1").hidden === false && sectionOf("H1").hidden === true);
}
if (kind === "modal-hidden") {
  const spec = buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const built = document.querySelectorAll("section.finding");
  const explained = Object.keys(spec.expected).length;
  const ids = built.map((box) => box.children[0].id);
  const atBuild = built.length === explained && built.every((box) => box.hidden === true);
  const noFyi = spec.fyi.length === 4 && spec.fyi.every((id) => !ids.includes(id));
  fire(rowOf("H1").cells[1], "click");
  const active = built.filter((box) => box.hidden === false);
  say(dialog.open === true && atBuild && noFyi && active.length === 1 && active[0] === sectionOf("H1"));
}
if (kind === "modal-id") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const link = rowOf("H2").cells[0].children[0];
  const event = fire(link, "click");
  say(link.tagName === "A" && link.href === "#H2" && event.defaultPrevented === true
    && dialog.open === true && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true
    && location.hash === "");
}
if (kind === "modal-skip") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const row = rowOf("L1");
  const box = el("input");
  box.type = "checkbox";
  const label = el("label", "Mark it");
  const link = el("a", "the ticket");
  link.href = "https://example.test/ticket";
  row.cells[4].append(box, label, link);
  fire(box, "click");
  const afterBox = dialog.open;
  fire(label, "click");
  const afterLabel = dialog.open;
  fire(link, "click");
  const afterLink = dialog.open;
  fire(row.cells[4], "click");
  say(afterBox === false && afterLabel === false && afterLink === false
    && dialog.open === true && sectionOf("L1").hidden === false);
}
if (kind === "modal-hash") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const findings = document.getElementById("findings");
  location.hash = "#H1";
  reveal();
  const opened = dialog.open === true && sectionOf("H1").hidden === false && sectionOf("B1").hidden === true;
  location.hash = "#findings";
  reveal();
  const walked = dialog.open === false && findings.scrolled === true && location.hash === "#findings";
  location.hash = "#B1";
  reveal();
  say(opened && walked && dialog.open === true
    && sectionOf("B1").hidden === false && sectionOf("H1").hidden === true && location.hash === "#B1");
}
if (kind === "modal-switch") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  fire(rowOf("B1").cells[1], "click");
  fire(rowOf("H2").cells[1], "click");
  say(dialog.showModalCalls === 1 && document.querySelectorAll("dialog").length === 1 && dialog.open === true
    && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true);
}
if (kind === "modal-close") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  const button = dialog.children[0];
  const first = rowOf("B1");
  const second = rowOf("H2");
  fire(first.cells[1], "click");
  focusedNode = null;
  fire(button, "click");
  const byButton = dialog.open === false && focusedNode === first;
  fire(first.cells[1], "click");
  focusedNode = null;
  fire(dialog, "cancel");
  dialog.close();
  const byEscape = dialog.open === false && focusedNode === first;
  const link = second.cells[0].children[0];
  fire(link, "click");
  focusedNode = null;
  fire(dialog, "click");
  const byBackdrop = dialog.open === false && focusedNode === link;
  fire(first.cells[1], "click");
  fire(second.cells[1], "click");
  focusedNode = null;
  fire(button, "click");
  const original = dialog.open === false && focusedNode === first && sectionOf("H2").hidden === true;
  location.hash = "#B1";
  reveal();
  const reopened = dialog.open === true && sectionOf("B1").hidden === false && location.hash === "#B1";
  say(byButton && byEscape && byBackdrop && original && reopened);
}
if (kind === "modal-still") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  const dialog = dialogOf();
  fire(rowOf("H2").cells[1], "click");
  const opened = dialog.open === true && sectionOf("H2").hidden === false;
  fire(sectionOf("H2").children[1], "click");
  const afterInside = dialog.open === true && sectionOf("H2").hidden === false;
  const bar = document.getElementById("out").querySelector(".bar");
  const [expand, collapse] = bar.children;
  fire(expand, "click");
  const afterExpand = dialog.open === true && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true;
  fire(collapse, "click");
  const afterCollapse = dialog.open === true && sectionOf("H2").hidden === false && sectionOf("B1").hidden === true;
  say(opened && afterInside && afterExpand && afterCollapse && dialog.closest("#out") === null);
}
// The editor of a posteable draft: the blockquote of the report gives way to a labelled textarea whose value is the draft
// of the payload, and the finding the payload left out keeps its blockquote and gains no editor.
if (kind === "editor-only") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  if (typeof postitEditors === "function") postitEditors();
  const draftsOf = new Map(real.comments.map((comment) => [comment.id, comment.draft]));
  const editorOf = (box) => box.children.find((node) => hasClass(node, "postit-editor")) || null;
  const quotedIn = (box) => box.children.filter((node) => node.tagName === "BLOCKQUOTE" && node.textContent.startsWith("Draft comment:"));
  const built = document.querySelectorAll("section.finding");
  const withEditor = built.filter((box) => editorOf(box) !== null);
  const ids = withEditor.map((box) => box.children[0].id);
  const edited = withEditor.every((box) => {
    const label = editorOf(box);
    const area = label.children.find((node) => node.tagName === "TEXTAREA" && hasClass(node, "postit-editor-area"));
    return Boolean(area) && area.value === draftsOf.get(box.children[0].id)
      && area.id === "draft-" + box.children[0].id && label.htmlFor === area.id
      && label.children.some((node) => node.textContent === "Draft comment")
      && quotedIn(box).length === 0;
  });
  const raised = sectionOf("H2");
  const raisedArea = raised && editorOf(raised) ? editorOf(raised).children.find((node) => node.tagName === "TEXTAREA") : null;
  say(ids.length === draftsOf.size && ids.every((id) => draftsOf.has(id)) && new Set(ids).size === ids.length && edited
    && built.filter((box) => !draftsOf.has(box.children[0].id)).every((box) => editorOf(box) === null)
    && Boolean(raised) && quotedIn(raised).length === 0 && Boolean(raisedArea) && raisedArea.value.startsWith("+1")
    && draftsOf.has("H2"));
}
// The text a browser hands the blockquote of the draft starts on the line that follows the tag, since the paragraph of the
// draft stands inside it: the editor takes the place of that blockquote too, so the tree of this case carries that newline.
if (kind === "editor-newline") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  const draftsOf = new Map(real.comments.map((comment) => [comment.id, comment.draft]));
  const posteable = document.querySelectorAll("section.finding").filter((box) => draftsOf.has(box.children[0].id));
  const quotedIn = (box) => box.children.filter((node) => node.tagName === "BLOCKQUOTE" && node.textContent.trim().startsWith("Draft comment:"));
  const drafted = posteable.filter((box) => quotedIn(box).length === 1);
  for (const box of drafted) quotedIn(box)[0].textContent = "\n" + quotedIn(box)[0].textContent;
  postitEditors();
  const editorOf = (box) => box.children.find((node) => hasClass(node, "postit-editor")) || null;
  const replaced = drafted.every((box) => {
    const label = editorOf(box);
    const area = label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
    return Boolean(area) && area.value === draftsOf.get(box.children[0].id) && quotedIn(box).length === 0;
  });
  say(posteable.length === draftsOf.size && drafted.length === draftsOf.size && replaced);
}
// What the editor writes is what the page copies: the selection carries the live text of the map as the draft of its
// comment and the edited mark only where that text differs from the payload, which stays as it was written.
if (kind === "editor-selection") {
  locate("http:", "?token=t");
  fakeFetch(posted());
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  postitPanel();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const mark = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row ? row.cells[0].children[0] : null;
    if (!box) throw new Error("no box for " + id);
    box.checked = true;
    box.change();
  };
  const original = (id) => real.comments.find((comment) => comment.id === id);
  const area = areaOf("B1");
  if (area) {
    area.value = "Could we reuse one key per order?";
    fire(area, "input");
  }
  mark("B1");
  mark("H1");
  const picked = postitSelection();
  const byId = (id) => picked.comments.find((comment) => comment.id === id);
  const edited = byId("B1") || {};
  const untouched = byId("H1") || {};
  postFromBar().then((written) => {
    const sent = JSON.parse(written[0] || "{}").comments || [];
    const mine = sent.find((comment) => comment.id === "B1") || {};
    const other = sent.find((comment) => comment.id === "H1") || {};
    say(Boolean(area) && edited.draft === "Could we reuse one key per order?" && edited.edited === true
      && edited.path === original("B1").path && edited.start === original("B1").start
      && edited.end === original("B1").end && edited.severity === original("B1").severity
      && untouched.draft === original("H1").draft && untouched.edited === false
      && written.length === 1 && mine.draft === "Could we reuse one key per order?" && mine.edited === true
      && other.edited === false && original("B1").draft !== "Could we reuse one key per order?"
      && original("B1").edited === false);
  }, () => say(0));
}
// The text of an editor outlives the dialog: closing and reopening the finding moves the same section back, the editor
// still holds what was written, and a text put back as the report wrote it stops counting as edited.
if (kind === "editor-reopen") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const dialog = dialogOf();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const rowById = (id) => document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id) || null;
  const openOn = (id) => {
    const row = rowById(id);
    if (row) fire(row.cells[1], "click");
  };
  const original = (id) => real.comments.find((comment) => comment.id === id);
  const area = areaOf("L2");
  if (area) {
    area.value = "Maybe pass the flag instead?";
    fire(area, "input");
  }
  openOn("L2");
  fire(dialog.children[0], "click");
  const closed = dialog.open === false;
  openOn("L2");
  const again = areaOf("L2");
  const row = rowById("L2");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  const picked = postitSelection().comments[0] || {};
  const keptAfterReopen = again === area && again.value === "Maybe pass the flag instead?";
  const editedAfterReopen = picked.id === "L2" && picked.draft === "Maybe pass the flag instead?" && picked.edited === true;
  if (area) {
    area.value = original("L2").draft;
    fire(area, "input");
  }
  const back = postitSelection().comments[0] || {};
  say(closed && Boolean(area) && keptAfterReopen && editedAfterReopen
    && back.draft === original("L2").draft && back.edited === false);
}
// A mixed selection comes out in the order of the payload, not the order of the clicks, each comment with the text its
// editor holds and the edited mark only on the one a reader rewrote. One id is marked in the table and the other in its
// finding, and the two boxes of an id stay in step, so no id reaches the selection twice.
if (kind === "editor-mixed") {
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const mark = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row ? row.cells[0].children[0] : null;
    if (box) {
      box.checked = true;
      box.change();
    }
  };
  const area = areaOf("L2");
  if (area) {
    area.value = "Maybe this branch can become a table of its own?";
    fire(area, "input");
  }
  mark("L2");
  openRow("B1");
  const modalButton = reviewOf("B1");
  modalButton.click();
  const picked = postitSelection().comments.map((comment) => comment.id + ":" + comment.edited);
  const drafts = postitSelection().comments.map((comment) => comment.draft);
  const original = (id) => real.comments.find((comment) => comment.id === id).draft;
  const tapped = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "B1").cells[0].children[0];
  say(picked.join(",") === "B1:false,L2:true" && drafts[0] === original("B1")
    && drafts[1] === "Maybe this branch can become a table of its own?"
    && tapped.checked === true && modalButton.textContent === "Remove from review");
}
// The body of the fetch is the document of the selection, the edited draft included, and a refusal of the server leaves the
// button enabled for another press.
if (kind === "editor-post") {
  locate("http:", "?token=t");
  fakeFetch(answering(422, { status: "rejected", problems: ["comments[0].draft: H1 has no draft: the body must be a non-empty string"] }));
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const area = areaOf("H1");
  if (area) {
    area.value = "Could we assert that 25.005 rounds up?";
    fire(area, "input");
  }
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "H1");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  const wanted = JSON.stringify(postitSelection());
  postitPanel();
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  postFromBar().then((written) => {
    const comment = JSON.parse(written[0] || "{}").comments[0] || {};
    say(written.length === 1 && written[0] === wanted && comment.draft === "Could we assert that 25.005 rounds up?"
      && comment.edited === true && bar.children[0].disabled === false);
  }, () => say(0));
}
// A round that admits no posting opens no editor, enables no box and shows no bar, and each of its boxes says it is a range
// target.
if (kind === "editor-unpostable") {
  buildPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  if (typeof postitEditors === "function") postitEditors();
  if (typeof postitPanel === "function") postitPanel();
  const rangeEditors = document.querySelectorAll("label").length;
  const rangeBoxes = document.querySelectorAll("button").filter((node) => hasClass(node, "finding-review"));
  const rangeBars = document.body.children.filter((child) => hasClass(child, "postit-bar")).length;
  const rangeOk = rangeEditors === 0 && rangeBoxes.length > 0 && rangeBoxes.every((node) => node.disabled === true) && rangeBars === 0;
  const modalBoxes = document.querySelectorAll("input").filter((node) => hasClass(node, "postit-box")).length;
  const labelled = rangeBoxes.every((node) => node.textContent === "Add to review (range target)" && (node.handlers.click || []).length === 0);
  say(rangeOk && labelled && modalBoxes === 0);
}
// An item with no draft has no blockquote in its explanation: its editor goes at the end of the section, empty, labelled,
// and the selection of a ticked item nobody typed in carries a null draft and edited false, a typed one the text.
function emptyDraftPage() {
  const none = { ...real, comments: real.comments.map((comment) => (comment.id === "L1" ? { ...comment, draft: null } : comment)) };
  payloadPage(none);
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  const found = sectionOf("L1");
  for (const node of found.children.filter((kid) => kid.tagName === "BLOCKQUOTE" && kid.textContent.startsWith("Draft comment:"))) node.remove();
  postitEditors();
  const label = found.children[found.children.length - 1];
  const area = label && label.children ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  const tick = () => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "L1");
    const box = row.cells[0].children[0];
    box.checked = true;
    box.change();
  };
  return { found, label, area, tick, selection: postitSelection };
}
if (kind === "editor-empty") {
  const { label, area, tick, selection } = emptyDraftPage();
  const shaped = Boolean(label) && hasClass(label, "postit-editor") && Boolean(area) && area.value === ""
    && area.id === "draft-L1" && label.htmlFor === area.id && area["aria-labelledby"] === "draft-label-L1"
    && label.children.some((node) => node.textContent === "Draft comment");
  tick();
  area.value = "Bound it?";
  fire(area, "input");
  const picked = selection().comments.find((comment) => comment.id === "L1") || {};
  say(shaped && picked.draft === "Bound it?" && picked.edited === true);
}
if (kind === "editor-empty-untouched") {
  const { area, tick, selection } = emptyDraftPage();
  tick();
  const picked = selection().comments.find((comment) => comment.id === "L1") || {};
  say(Boolean(area) && picked.draft === null && picked.edited === false);
}
// The suggestion control of a finding: the page with its editors, the control of one section, its box and its note, and
// the editor area it writes to. The fixture's real code for B1 and L1, written out here so no expected value is read back
// from the page.
const B1_CODE = "const requestId = idempotencyKey(order.id);\nfor (let attempt = 0; attempt < retries; attempt++) {\n  const receipt = await gateway.charge(order.total, requestId);\n  if (receipt.ok) return receipt;\n}";
const L1_CODE = "const rate = rates[kind] ?? 0;";
function suggestionPage(doc) {
  payloadPage(doc);
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  const found = doc ? sectionOf("L1") : null;
  if (found) for (const node of found.children.filter((kid) => kid.tagName === "BLOCKQUOTE" && kid.textContent.startsWith("Draft comment:"))) node.remove();
  postitEditors();
  const of = (id) => {
    const section = sectionOf(id);
    const control = section.children.find((node) => hasClass(node, "postit-suggestion")) || null;
    const editor = section.children.find((node) => hasClass(node, "postit-editor")) || null;
    const all = control ? descendants(control) : [];
    return {
      section, control, editor,
      box: all.find((node) => node.tagName === "INPUT") || { type: "missing", checked: false, disabled: false },
      label: all.find((node) => hasClass(node, "postit-suggest-label")) || null,
      note: all.find((node) => hasClass(node, "postit-suggest-note")) || null,
      text: all.filter((node) => node.tagName === "SPAN").map((node) => node.textContent).join(""),
      area: editor ? descendants(editor).find((node) => node.tagName === "TEXTAREA") : null,
    };
  };
  const tick = (id) => {
    const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === id);
    const box = row.cells[0].children[0];
    box.checked = true;
    box.change();
  };
  const pick = (id) => postitSelection().comments.find((comment) => comment.id === id) || {};
  return { of, tick, pick, ids: () => checkedIds(), panel: () => postitPanel() };
}
const withBlock = (text, code) => (text === "" ? "" : text + "\n\n") + "```suggestion\n" + code + "\n```";
// T5: the helpers that put the block in a text and take it out, over the constants of the script.
if (kind === "sugg-text") {
  try {
    eval(["SUGGESTION_BLOCK"].map((name) => constant(js, name)).join("\n") + "\n" + ["suggestionBlock", "withSuggestion", "withoutSuggestion"].map((name) => block(js, name)).join("\n"));
    const roundTrip = ["Why?", "", "One.\n```ts\nx\n```"].every((text) => withoutSuggestion(withSuggestion(text, "a")) === text);
    const once = withSuggestion("Why?", "a\nb");
    say(once === "Why?\n\n```suggestion\na\nb\n```" && withSuggestion("", "a") === "```suggestion\na\n```"
      && withSuggestion(once, "a\nb") === once && withSuggestion(once, "other") === once
      && roundTrip && withoutSuggestion("Why?") === "Why?" && withoutSuggestion(once) === "Why?");
  } catch (error) {
    console.error("sugg-text: " + error.message);
    say(false);
  }
}
// T6: the box is enabled only for an item with a fix and a line, and says why when it is not.
if (kind === "sugg-box") {
  const { of } = suggestionPage();
  const b1 = of("B1");
  const present = ["G2", "Q4", "N1"].every((id) => of(id).box.type === "checkbox");
  const reasonGeneral = "Include suggestion (unavailable: a general comment has no line to change)";
  const reasonNoFix = "Include suggestion (unavailable: this finding has no suggested fix)";
  const enabled = present && b1.box.type === "checkbox" && b1.box.checked === false && b1.box.disabled !== true
    && b1.text === "Include suggestion" && Boolean(b1.note)
    && b1.note.textContent === "The fix is illustrative: committing this suggestion replaces src/pay.ts:30-32 with the code in the block. Check it before you post.";
  const off = (id, reason) => {
    const one = of(id);
    return one.box.disabled === true && one.box.checked === false && one.text === reason
      && one.box["aria-label"] === reason && one.note === null;
  };
  say(enabled && off("G2", reasonGeneral) && off("Q4", reasonGeneral) && off("N1", reasonNoFix)
    && realSuggestions.B1 === B1_CODE);
}
// T7: ticking appends the block to the draft and the selection carries it as an edit, unticking restores the draft.
if (kind === "sugg-toggle") {
  const { of, tick, pick } = suggestionPage();
  tick("B1");
  const b1 = of("B1");
  const draft = real.comments.find((comment) => comment.id === "B1").draft;
  b1.box.checked = true;
  fire(b1.box, "change");
  const on = b1.area.value === draft + "\n\n```suggestion\n" + B1_CODE + "\n```";
  const sent = pick("B1");
  const onSent = sent.edited === true && sent.draft === b1.area.value;
  b1.box.checked = false;
  fire(b1.box, "change");
  const back = pick("B1");
  say(on && onSent && b1.area.value === draft && back.edited === false && back.draft === draft && b1.box.checked === false);
}
// T8: a text typed before the tick keeps what was typed, and the untick leaves it, still an edit.
if (kind === "sugg-typed") {
  const { of, tick, pick } = suggestionPage();
  tick("B1");
  const b1 = of("B1");
  b1.area.value = "Shorter?";
  fire(b1.area, "input");
  b1.box.checked = true;
  fire(b1.box, "change");
  const on = b1.area.value === "Shorter?\n\n```suggestion\n" + B1_CODE + "\n```";
  b1.box.checked = false;
  fire(b1.box, "change");
  const after = pick("B1");
  say(on && b1.area.value === "Shorter?" && after.edited === true && after.draft === "Shorter?");
}
// T9: the box follows the text: editing inside the block keeps it ticked, putting the draft back unticks it, a typed block
// ticks it, and ticking again leaves one block.
if (kind === "sugg-follow") {
  const { of } = suggestionPage();
  const b1 = of("B1");
  const draft = real.comments.find((comment) => comment.id === "B1").draft;
  b1.box.checked = true;
  fire(b1.box, "change");
  b1.area.value = b1.area.value.replace("retries", "limit");
  fire(b1.area, "input");
  const kept = b1.box.checked === true;
  b1.area.value = draft;
  fire(b1.area, "input");
  const cleared = b1.box.checked === false;
  b1.area.value = draft + "\n\n```suggestion\nx\n```";
  fire(b1.area, "input");
  const typed = b1.box.checked === true;
  b1.box.checked = true;
  fire(b1.box, "change");
  say(kept && cleared && typed && b1.area.value === draft + "\n\n```suggestion\nx\n```" && b1.box.checked === true);
}
// T10: an item with no draft gets the block alone, and the control stands right before the editor, which stays last.
if (kind === "sugg-empty") {
  const none = { ...real, comments: real.comments.map((comment) => (comment.id === "L1" ? { ...comment, draft: null } : comment)) };
  const { of, tick, pick } = suggestionPage(none);
  tick("L1");
  const l1 = of("L1");
  l1.box.checked = true;
  fire(l1.box, "change");
  const kids = l1.section.children;
  const picked = pick("L1");
  say(l1.area.value === "```suggestion\n" + L1_CODE + "\n```" && picked.edited === true && picked.draft === l1.area.value
    && kids[kids.length - 1] === l1.editor && kids[kids.length - 2] === l1.control && hasClass(l1.editor, "postit-editor"));
}
// The review button of the finding modal: it replaces the box of the modal, reads Add to review or Remove from review, toggles
// the same state as the box of the table and closes the modal.
if (kind === "review-dom") {
  suggestionPage();
  const sections = document.querySelectorAll("section.finding");
  const oneEach = sections.length > 0 && sections.every((box) => {
    const found = box.children.filter((node) => hasClass(node, "finding-review"));
    return found.length === 1 && found[0].tagName === "BUTTON" && found[0].type === "button"
      && box.children[0].tagName === "H3" && box.children[1] === found[0];
  });
  const noBox = sections.every((box) => !descendants(box).some((node) => node.tagName === "INPUT" && hasClass(node, "postit-box")));
  const tableBoxes = document.querySelectorAll("tbody input").filter((node) => hasClass(node, "postit-box"));
  const b1 = reviewOf("B1");
  say(oneEach && noBox && tableBoxes.length > 0 && b1.textContent === "Add to review" && b1.disabled !== true
    && b1["aria-pressed"] === undefined && (b1.handlers.click || []).length === 1);
}
if (kind === "sync") {
  const { tick, ids } = suggestionPage();
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "B1");
  const box = row.cells[0].children[0];
  const button = reviewOf("B1");
  const modalBoxes = document.querySelectorAll("section.finding").flatMap((node) => descendants(node)).filter((node) => node.tagName === "INPUT" && hasClass(node, "postit-box"));
  tick("B1");
  fire(row.cells[2], "click");
  const seen = button.textContent === "Remove from review";
  button.click();
  const back = box.checked === false && ids().length === 0;
  say(modalBoxes.length === 0 && seen && back);
}
if (kind === "review-suggest") {
  locate("http:", "?token=t");
  const { of, pick, ids, panel } = suggestionPage();
  panel();
  const b1 = of("B1");
  const button = reviewOf("B1");
  const before = ids().length === 0 && button.textContent === "Add to review" && tableBox("B1").checked === false;
  b1.box.checked = true;
  fire(b1.box, "change");
  const marked = ids().join(",") === "B1" && tableBox("B1").checked === true && button.textContent === "Remove from review"
    && pick("B1").id === "B1" && pick("B1").edited === true;
  const bar = document.body.children.filter((child) => hasClass(child, "postit-bar"))[0];
  bar.children[0].click();
  const dialog = document.querySelectorAll("dialog").find((node) => hasClass(node, "postit-confirm"));
  const heads = dialog.querySelectorAll(".postit-confirm-head").map((node) => node.textContent);
  const listed = heads.length === 1 && heads[0].startsWith("B1 \u00b7 ");
  dialog.close();
  b1.box.checked = false;
  fire(b1.box, "change");
  const kept = ids().join(",") === "B1" && tableBox("B1").checked === true && button.textContent === "Remove from review";
  say(before && marked && listed && kept);
}
if (kind === "review-toggle") {
  const { pick, ids } = suggestionPage();
  const dialog = dialogOf();
  openRow("B1");
  const button = reviewOf("B1");
  const opened = dialog.open === true && button.textContent === "Add to review";
  button.click();
  const done = dialog.open === false && ids().join(",") === "B1" && tableBox("B1").checked === true && pick("B1").id === "B1";
  openRow("B1");
  const again = dialog.open === true && dialog.showModalCalls === 2 && button.textContent === "Remove from review";
  button.click();
  const undone = dialog.open === false && ids().length === 0 && tableBox("B1").checked === false;
  tableBox("H1").checked = true;
  tableBox("H1").change();
  openRow("H1");
  const preset = reviewOf("H1").textContent === "Remove from review";
  say(opened && done && again && undone && preset);
}
if (kind === "review-raised") {
  const { ids } = suggestionPage();
  const raised = Object.prototype.hasOwnProperty.call(realRaised, "H2");
  const button = reviewOf("H2");
  const dialog = dialogOf();
  openRow("H2");
  button.click();
  say(raised && button.disabled !== true && button.textContent === "Remove from review" && ids().join(",") === "H2" && dialog.open === false);
}
if (kind === "review-off") {
  payloadPage({ ...real, comments: real.comments.filter((comment) => comment.id !== "Q2") }, ["Q2"]);
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const q2 = reviewOf("Q2");
  const holder = sectionOf("Q2");
  const off = q2.disabled === true && q2.textContent === "Add to review (not on a changed line)" && (q2.handlers.click || []).length === 0
    && !holder.children.some((node) => hasClass(node, "postit-suggestion"));
  const cell = rowFor("Q2").cells[0];
  const dialog = dialogOf();
  fire(cell, "click");
  const inert = tableBox("Q2").checked === false && checkedIds().length === 0 && dialog.open === false;
  const small = [reviewOf("B1"), reviewOf("G2")].every((node) => node.disabled !== true);
  say(off && inert && small);
}
if (kind === "review-nosuggest") {
  const { of, ids } = suggestionPage();
  for (const id of ["N1", "G2"]) {
    const box = of(id).box;
    box.checked = true;
    fire(box, "change");
  }
  const none = ids().length === 0 && reviewOf("N1").textContent === "Add to review" && of("N1").box.disabled === true && of("G2").box.disabled === true;
  say(none);
}
if (kind === "cell-hit") {
  const { ids } = suggestionPage();
  const cell = rowFor("B1").cells[0];
  const dialog = dialogOf();
  fire(cell, "click");
  const on = tableBox("B1").checked === true && ids().join(",") === "B1" && dialog.open === false;
  fire(cell, "click");
  const off = tableBox("B1").checked === false && ids().length === 0;
  fire(tableBox("B1"), "click");
  const skipped = dialog.open === false;
  openRow("B1");
  say(on && off && skipped && dialog.open === true);
}
// The row of an item already raised carries a tag in its Title cell, drawn as text: the login when the comment has one,
// the bare words when it has none, and no markup of a login becomes a node.
if (kind === "raised-tags") {
  const head = JSON.parse(js.match(/const POSTIT_HEAD = (\[[^\]]*\]);/)[1]);
  eval(constant(js, "POSTIT_HEAD") + "\n" + ["isFindingsTable", "span", "raisedTags"].map((name) => block(js, name)).join("\n"));
  const draw = () => {
    const table = document.createElement("table");
    const thead = document.createElement("thead");
    const header = document.createElement("tr");
    for (const name of head) { const cell = document.createElement("th"); cell.textContent = name; header.append(cell); }
    thead.append(header);
    const body = document.createElement("tbody");
    const rows = ["B1", "H2"].map((id) => {
      const row = document.createElement("tr");
      const cells = head.map(() => document.createElement("td"));
      cells[0].textContent = id;
      cells[4].className = "title-cell";
      row.append(...cells);
      body.append(row);
      return row;
    });
    table.append(thead, body);
    globalThis.out = { querySelectorAll: () => [table] };
    return rows.map((row) => row.querySelector(".title-cell"));
  };
  const tagsOf = (raised) => {
    setup(real, raised);
    const [first, second] = draw();
    raisedTags();
    return [first.children.length, second.children.map((node) => node.className + ":" + node.textContent), descendants(second).some((node) => node.tagName === "B")];
  };
  const named = tagsOf({ H2: "jdoe" });
  const bare = tagsOf({ H2: null });
  const hostile = tagsOf({ H2: "<b>x</b>" });
  say(named[0] === 0 && named[1].join() === "raised-tag:already raised by jdoe" && !named[2]
    && bare[0] === 0 && bare[1].join() === "raised-tag:already raised"
    && hostile[0] === 0 && hostile[1].join() === "raised-tag:already raised by <b>x</b>" && !hostile[2]);
}
// The chip of a severity carries the severity word as its text, whatever the case of the cell, in its own class.
if (kind === "sev-text") {
  eval(["span", "severityChip"].map((name) => block(js, name)).join("\n"));
  const words = ["BLOCK", "HIGH", "MEDIUM", "LOW", "NIT", "GAP", "QUESTION", "FYI"];
  const chips = words.map((word) => {
    const cell = document.createElement("td");
    cell.textContent = " " + word + " ";
    severityChip(cell);
    return cell.children.length === 1 ? [cell.children[0].className, cell.children[0].textContent] : [];
  });
  say(chips.every((chip, at) => chip[0] === "sev sev-" + words[at].toLowerCase() && chip[1] === words[at]));
}
// A draft carrying markup closes no element and builds none: what the editor writes goes out as the text of a JSON
// string, and the page it lives in gains no node from it.
if (kind === "editor-hostile") {
  locate("http:", "?token=t");
  fakeFetch(posted());
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const hostile = '</script><img src=x onerror="alert(1)"> <b>bold</b> & "quote"';
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const area = areaOf("N1");
  if (area) {
    area.value = hostile;
    fire(area, "input");
  }
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "N1");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  postitPanel();
  const before = document.querySelectorAll("*").length;
  postFromBar().then((written) => {
    const after = document.querySelectorAll("*").length;
    const sent = JSON.parse(written[0] || "{}").comments || [];
    const mine = sent.find((comment) => comment.id === "N1") || {};
    say(mine.draft === hostile && mine.edited === true && after === before
      && document.querySelectorAll("img").length === 0 && document.querySelectorAll("b").length === 0
      && area.value === hostile);
  }, () => say(0));
}
// A draft of white space only is posted as it was typed: the page trims nothing, and the command rejects the body the
// selection then carries, as the contract of the edited draft already holds.
if (kind === "editor-blank") {
  locate("http:", "?token=t");
  fakeFetch(posted());
  payloadPage();
  eval(pageSource(js));
  anchors();
  structure();
  findingBlocks();
  findingModal();
  postitColumns();
  postitEditors();
  const areaOf = (id) => {
    const label = sectionOf(id).children.find((node) => hasClass(node, "postit-editor"));
    return label ? label.children.find((node) => node.tagName === "TEXTAREA") : null;
  };
  const area = areaOf("G1");
  if (area) {
    area.value = "   \n\t";
    fire(area, "input");
  }
  const row = document.querySelectorAll("tbody tr").find((one) => one["data-finding"] === "G1");
  const box = row ? row.cells[0].children[0] : null;
  if (box) {
    box.checked = true;
    box.change();
  }
  postitPanel();
  postFromBar().then((written) => {
    const sent = JSON.parse(written[0] || "{}").comments || [];
    const mine = sent.find((comment) => comment.id === "G1") || {};
    say(mine.draft === "   \n\t" && mine.edited === true && area.value === "   \n\t");
  }, () => say(0));
}
// The zoom of the diagram: the page over a tree whose flow block holds a rendered svg (or none), the script evaluated, and
// mermaidZoom run the way main runs it once mermaid has drawn. The pure functions come back for the cases that read them.
function zoomPage(rendered) {
  buildPage();
  const pre = document.querySelectorAll("pre").find((node) => hasClass(node, "mermaid"));
  const svg = rendered ? el("svg") : null;
  if (svg) {
    svg.style.maxWidth = "400px";
    svg.append(el("g"));
    pre.append(svg);
  }
  eval(pageSource(js));
  if (typeof mermaidZoom === "function") mermaidZoom();
  const dialog = document.querySelectorAll("dialog").find((node) => hasClass(node, "zoom-dialog")) || null;
  const inside = (selector) => (dialog ? dialog.querySelector(selector) : null);
  const fn = (name) => { try { return eval("typeof " + name + ' === "function" ? ' + name + " : null"); } catch (error) { return null; } };
  return {
    pre, svg, dialog, button: pre.querySelector("button"), view: inside(".zoom-view"), stage: inside(".zoom-stage"),
    plus: inside(".zoom-in"), minus: inside(".zoom-out"), reset: inside(".zoom-reset"), close: inside(".zoom-close"),
    zoomAt: fn("zoomAt"), panBy: fn("panBy"), zoomTransform: fn("zoomTransform"),
  };
}
const FULL = "Open the diagram full screen";
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// A page with no dialog fails the case on that fact, instead of failing it on a null the script then trips over.
function needDialog(zoom) {
  if (zoom.dialog && zoom.button && zoom.view && zoom.stage) return zoom;
  say(0);
  process.exit(0);
}
const shows = (zoom, text) => Boolean(zoom.stage) && zoom.stage.style.transform === text;
if (kind === "zoom-button") {
  const zoom = needDialog(zoomPage(true));
  const buttons = zoom.pre.querySelectorAll("button");
  const bare = zoom.pre.querySelectorAll("button").length === 1 ? buttons[0] : null;
  const tools = zoom.dialog ? zoom.dialog.querySelectorAll("button").map((node) => node.textContent) : [];
  say(hasClass(zoom.pre, "mermaid") && hasClass(zoom.pre, "mermaid-zoomable") && zoom.pre.title === FULL
    && Boolean(bare) && hasClass(bare, "mermaid-zoom") && bare.type === "button" && bare["aria-haspopup"] === "dialog"
    && bare["aria-label"] === FULL && bare.textContent === "Zoom"
    && document.querySelectorAll("dialog").filter((node) => hasClass(node, "zoom-dialog")).length === 1
    && zoom.dialog.open === false && zoom.dialog["aria-label"] === "Diagram" && zoom.dialog.parentNode === document.body
    && same(tools, ["+", "-", "reset", "Close"]) && zoom.plus["aria-label"] === "Zoom in" && zoom.minus["aria-label"] === "Zoom out"
    && zoom.plus.type === "button" && zoom.view.tabindex === "-1" && zoom.stage.parentNode === zoom.view
    && zoom.stage.children.length === 0 && Boolean(zoom.dialog.querySelector(".zoom-tools")));
}
if (kind === "zoom-plain") {
  const zoom = zoomPage(false);
  say(zoom.pre.className === "mermaid" && !zoom.pre.title && !zoom.button && !zoom.dialog
    && document.querySelectorAll("button").length === 0 && document.querySelectorAll("dialog").length === 0);
}
if (kind === "zoom-open") {
  const zoom = needDialog(zoomPage(true));
  focusedNode = null;
  fire(zoom.pre, "click");
  const clone = zoom.stage.children[0];
  say(zoom.dialog.open === true && zoom.dialog.showModalCalls === 1 && zoom.stage.children.length === 1
    && Boolean(clone) && clone !== zoom.svg && clone.tagName === "SVG" && clone.children.length === 1
    && zoom.svg.parentNode === zoom.pre && zoom.svg.style.maxWidth === "400px"
    && Object.keys(clone.style).length === 0 && focusedNode === zoom.view);
}
if (kind === "zoom-button-open") {
  const zoom = needDialog(zoomPage(true));
  focusedNode = null;
  fire(zoom.button, "click");
  const opened = zoom.dialog.open === true && zoom.dialog.showModalCalls === 1 && focusedNode === zoom.view;
  zoom.dialog.close();
  say(opened && zoom.dialog.open === false && focusedNode === zoom.button);
}
if (kind === "zoom-math") {
  const zoom = zoomPage(true);
  const start = { scale: 1, x: 0, y: 0 };
  say(Boolean(zoom.zoomAt) && Boolean(zoom.panBy) && Boolean(zoom.zoomTransform)
    && same(zoom.zoomAt(start, 2, 100, 50), { scale: 2, x: -100, y: -50 })
    && zoom.zoomAt({ scale: 8, x: 0, y: 0 }, 1.25, 0, 0).scale === 8
    && zoom.zoomAt({ scale: 0.25, x: 0, y: 0 }, 0.8, 0, 0).scale === 0.25
    && same(zoom.panBy(start, 40, -40), { scale: 1, x: 40, y: -40 })
    && zoom.zoomTransform({ scale: 2, x: -100, y: -50 }) === "translate(-100px, -50px) scale(2)");
}
if (kind === "zoom-controls") {
  const zoom = needDialog(zoomPage(true));
  fire(zoom.pre, "click");
  const first = [];
  fire(zoom.plus, "click");
  first.push(shows(zoom, "translate(-100px, -75px) scale(1.25)"));
  fire(zoom.minus, "click");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  const wheel = fire(zoom.view, "wheel", { deltaY: -100, clientX: 0, clientY: 0 });
  first.push(shows(zoom, "translate(0px, 0px) scale(1.25)") && wheel.defaultPrevented === true);
  const key = (name) => fire(zoom.view, "keydown", { key: name });
  key("0");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  key("ArrowRight");
  first.push(shows(zoom, "translate(40px, 0px) scale(1)"));
  key("ArrowUp");
  first.push(shows(zoom, "translate(40px, -40px) scale(1)"));
  key("0");
  key("=");
  first.push(shows(zoom, "translate(-100px, -75px) scale(1.25)"));
  key("_");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  fire(zoom.plus, "click");
  fire(zoom.reset, "click");
  first.push(shows(zoom, "translate(0px, 0px) scale(1)"));
  say(first.length === 9 && first.every(Boolean));
}
if (kind === "zoom-drag") {
  const zoom = needDialog(zoomPage(true));
  fire(zoom.pre, "click");
  const steps = [];
  fire(zoom.view, "pointerdown", { clientX: 10, clientY: 10, pointerId: 7, button: 0 });
  steps.push(hasClass(zoom.view, "dragging") && zoom.view.captured === 7);
  fire(zoom.view, "pointermove", { clientX: 40, clientY: 30, pointerId: 7 });
  steps.push(shows(zoom, "translate(30px, 20px) scale(1)"));
  fire(zoom.view, "pointerup", { clientX: 40, clientY: 30, pointerId: 7 });
  steps.push(!hasClass(zoom.view, "dragging"));
  fire(zoom.view, "pointermove", { clientX: 90, clientY: 90, pointerId: 7 });
  steps.push(shows(zoom, "translate(30px, 20px) scale(1)"));
  say(steps.length === 4 && steps.every(Boolean));
}
if (kind === "zoom-close") {
  const ways = [
    (zoom) => fire(zoom.close, "click"),
    (zoom) => zoom.dialog.close(),
    (zoom) => fire(zoom.dialog, "click"),
  ];
  const results = ways.map((way) => {
    const zoom = needDialog(zoomPage(true));
    fire(zoom.button, "click");
    fire(zoom.plus, "click");
    fire(zoom.stage, "click");
    const stayed = zoom.dialog.open === true;
    focusedNode = null;
    way(zoom);
    const closed = zoom.dialog.open === false && zoom.stage.children.length === 0 && focusedNode === zoom.button && shows(zoom, "translate(0px, 0px) scale(1)");
    fire(zoom.pre, "click");
    return stayed && closed && zoom.dialog.open === true && shows(zoom, "translate(0px, 0px) scale(1)") && zoom.stage.children.length === 1;
  });
  say(results.length === 3 && results.every(Boolean));
}
if (kind === "zoom-wired") {
  const run = js.indexOf("await mermaid.run(");
  const wire = js.indexOf("mermaidZoom();");
  say(run > 0 && wire > run && js.indexOf("mermaidZoom();", wire + 1) < 0 && js.indexOf("structure();") < wire);
}
