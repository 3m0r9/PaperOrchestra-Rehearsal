"use strict";

// --- Building blocks ---------------------------------------------------------

// Text from papers and models only ever goes in as text, never as HTML.
function h(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(options)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "class") node.className = value;
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value != null) node.setAttribute(name, value);
  }
  node.append(...children.flat(3).filter((c) => c != null && c !== false && c !== ""));
  return node;
}
const SVG = "http://www.w3.org/2000/svg";
function draw(tag, attributes, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}
const icon = (name, small) => draw("svg", { class: small ? "i s" : "i", "aria-hidden": "true" }, draw("use", { href: "icons.svg#" + name }));

const main = document.getElementById("main");
const show = (...nodes) => { delete main.dataset.live; main.replaceChildren(...nodes.flat().filter(Boolean)); };

async function api(path, body = {}) {
  const raw = body instanceof Blob;
  let answer;
  try {
    answer = await fetch("/api/" + path, { method: "POST", headers: { "X-Rehearsal": "1" }, body: raw ? body : JSON.stringify(body) });
  } catch {
    throw new Error("The app is not responding. Close it and open it again.");
  }
  const data = await answer.json();
  if (!answer.ok) throw new Error(data.error);
  return data;
}

let toastTimer;
function toast(message) {
  const box = document.getElementById("toast");
  box.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.textContent = ""), 9000);
}

// Runs an action from a button: one press at a time, errors shown in words.
const press = (label, action, kind = "", symbol) => h("button", {
  class: kind, type: "button", onclick: async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try { await action(button); } catch (error) { toast(error.message); }
    button.disabled = false;
  },
}, symbol && icon(symbol, true), h("span", {}, label));
const relabel = (button, text) => (button.querySelector("span").textContent = text);

const notice = (kind, ...content) => h("div", { class: "notice " + kind },
  icon({ bad: "error", care: "warning", good: "check_circle" }[kind] || "info"), h("div", {}, content));
const field = (label, hint, input) => h("label", { class: "field" }, label, hint && h("span", { class: "soft" }, hint), input);
const tick = (label, hint, checked) => {
  const input = h("input", { type: "checkbox", checked });
  const node = h("label", { class: "tick" }, input, h("span", {}, label, hint && h("span", { class: "soft" }, h("br"), hint)));
  node.input = input;
  return node;
};
function pick(legend, name, choices, chosen) {
  return h("fieldset", {}, h("legend", {}, legend), h("div", { class: "pick" }, choices.map(([value, label]) =>
    h("label", {}, h("input", { type: "radio", name, value, checked: value === chosen }), h("span", {}, label)))));
}
const picked = (name) => main.querySelector(`input[name=${name}]:checked`).value;
const list = (items) => h("ul", { class: "plainlist" }, items.map((i) => h("li", {}, i)));
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

async function copy(text) {
  try { await navigator.clipboard.writeText(text); } catch {
    const box = h("textarea", {}, text);
    document.body.append(box); box.select(); document.execCommand("copy"); box.remove();
  }
  toast("Copied.");
}

// --- Drawer ------------------------------------------------------------------

const PLACES = [
  ["home", "Home", "home"], ["review", "Review", "rate_review"], ["check", "Check", "fact_check"],
  ["revise", "Revise", "edit_note"], ["respond", "Respond", "forum"], ["write", "Write", "article"],
];
const KINDS = { review: "Review", check: "Check", revise: "Revision", respond: "Response", write: "Draft" };
let state = {};

async function refresh() {
  state = await api("state");
  const here = location.hash || "#home";
  const link = ([id, label, symbol]) => h("a", { class: "go", href: "#" + id, "aria-current": here === "#" + id ? "page" : null }, icon(symbol), h("span", {}, label));
  document.getElementById("places").replaceChildren(...PLACES.map(link));
  document.getElementById("foot").replaceChildren(link(["settings", "Settings", "settings"]));
  const status = { running: "running", failed: "did not finish", stopped: "stopped" };
  document.getElementById("library").replaceChildren(...(state.jobs.length
    ? state.jobs.slice(0, 50).map((job) => h("a", { href: "#job/" + job.id, title: job.title, "aria-current": here === "#job/" + job.id ? "page" : null },
        h("span", {}, job.title),
        h("small", {}, (job.example ? "Example" : KINDS[job.kind]) + (status[job.status] ? ", " + status[job.status] : ""))))
    : [h("p", {}, "Finished work appears here.")]));
}

// --- Files -------------------------------------------------------------------

let held; // a file dropped on Home, carried to the screen the user picks

function drop({ title, hint, accept, symbol = "upload_file", small, onfile }) {
  const heading = h("strong", {}, title), line = h("span", { class: "soft" }, hint);
  const input = h("input", { type: "file", accept, hidden: true });
  const area = h("div", { class: "drop" + (small ? " has" : ""), role: "button", tabindex: "0" }, icon(symbol), h("div", {}, heading, h("br"), line), input);
  const fill = (file) => { heading.textContent = file.name; line.textContent = "Choose another file"; area.classList.add("has"); onfile(file); };
  const take = async (file) => {
    if (!file) return;
    if (!accept.split(",").some((end) => file.name.toLowerCase().endsWith(end))) return toast("Use one of these: " + accept.replaceAll(",", ", ") + ".");
    heading.textContent = "Adding " + file.name;
    try { fill(await api("upload?name=" + encodeURIComponent(file.name), file)); } catch (error) { heading.textContent = title; toast(error.message); }
  };
  area.addEventListener("click", () => input.click());
  area.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  input.addEventListener("click", (e) => e.stopPropagation());
  input.addEventListener("change", () => { take(input.files[0]); input.value = ""; });
  area.addEventListener("dragover", (e) => { e.preventDefault(); area.classList.add("over"); });
  area.addEventListener("dragleave", () => area.classList.remove("over"));
  area.addEventListener("drop", (e) => { e.preventDefault(); area.classList.remove("over"); take(e.dataTransfer.files[0]); });
  if (held && accept.split(",").some((end) => held.name.toLowerCase().endsWith(end))) { const file = held; held = null; queueMicrotask(() => fill(file)); }
  return area;
}
// A file dropped beside the target must not replace the app.
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => e.preventDefault());

const needAi = () => !state.ready && notice("care", h("p", {}, "This needs an AI model. ", h("a", { href: "#settings" }, "Connect one"), " with a key, or use one that runs on this computer."));
const uses = () => state.ready && h("span", { class: "soft" }, "Uses " + state.model);

async function start(kind, body) {
  const { id } = await api(kind, body);
  location.hash = "job/" + id;
}

// --- Screens -----------------------------------------------------------------

const DO = {
  review: ["rate_review", "Review it", "AI reviewers criticise it the way a conference would"],
  check: ["fact_check", "Check it", "Finds references that do not exist or were retracted. Needs no AI and no key"],
  revise: ["edit_note", "Revise it", "Rewrites weak parts and lets you accept each change"],
  respond: ["forum", "Answer its reviews", "Drafts a reply to every point your real reviewers made"],
};

const screens = {
  home() {
    const next = h("div", { class: "choices" });
    const choose = (file) => {
      const kinds = /\.pdf$/i.test(file.name) ? ["review", "check", "respond"] : /\.bib$/i.test(file.name) ? ["check"] : ["revise", "check"];
      next.replaceChildren(...kinds.map((kind) => h("button", { type: "button", onclick: () => { held = file; location.hash = kind; } },
        h("span", { class: "disc" }, icon(DO[kind][0])), h("span", {}, h("b", {}, DO[kind][1]), h("span", { class: "soft" }, DO[kind][2])), icon("arrow_forward"))));
    };
    show(
      h("h1", {}, "Rehearse your paper before the reviewers see it"),
      h("p", { class: "lead" }, "Drop in your paper and choose what should happen to it. Your own files are never changed."),
      h("div", { class: "stack" },
        drop({ title: "Drop your paper here", hint: "PDF, LaTeX ZIP from Overleaf, .tex or .bib", accept: ".pdf,.zip,.tex,.bib", onfile: choose }), next,
        h("div", { class: "row" },
          press("See an example review", async () => { location.hash = "job/" + (await api("example")).id; }, "tonal", "lightbulb"),
          press("Start a new draft", async () => { location.hash = "write"; }, "", "article")),
        !state.ready && h("p", { class: "soft about" }, "Check works straight away. The other tools need an AI model, which you can ", h("a", { href: "#settings" }, "connect in Settings"), ".")));
  },

  review() {
    let upload;
    const venue = h("input", { type: "text", maxlength: "200", placeholder: "For example, Seismological Research Letters" });
    const closest = tick("Compare with the closest published work", "Sends a few search words about your topic to OpenAlex, a public database.", true);
    show(
      h("h1", {}, "Get your paper reviewed"),
      h("p", { class: "lead" }, "Each reviewer looks for something different. A chair combines what they say and ties every point to a sentence in your paper."),
      h("div", { class: "stack" }, needAi(),
        drop({ title: "Drop your PDF here", hint: "or click to choose it", accept: ".pdf", onfile: (f) => (upload = f.upload) }),
        pick("Reviewers", "panel", [["3", "Three specialists"], ["5", "Five specialists"], ["google", "Google's original panel"]], "3"),
        field("Where are you sending it?", "Optional. Reviewers judge by that venue's standards.", venue), closest,
        h("div", { class: "row" }, press("Start the review", () => {
          const panel = picked("panel");
          return start("review", { upload, venue: venue.value, closest_work: closest.input.checked, panel, reviewers: panel === "5" ? 5 : 3 });
        }, "main"), uses())));
  },

  check() {
    let upload;
    const blind = tick("Double-blind submission", "Also looks for names, links and phrases that reveal who you are.", false);
    const limit = h("input", { type: "number", min: "0", max: "500", placeholder: "None" });
    show(
      h("h1", {}, "Check your references and submission"),
      h("p", { class: "lead" }, "Looks up every reference in Crossref, OpenAlex and arXiv, and finds slips such as broken references and leftover notes. No AI, no key, no cost."),
      h("div", { class: "stack" },
        drop({ title: "Drop your paper or .bib file here", hint: "LaTeX or .bib gives the most exact result. PDF works too", accept: ".pdf,.zip,.tex,.bib", onfile: (f) => (upload = f.upload) }),
        blind, field("Page limit for a PDF", "Optional. Counted up to the page where the references start.", limit),
        h("div", { class: "row" }, press("Start the check", () => start("check", { upload, blind: blind.input.checked, page_limit: limit.value }), "main"),
          h("span", { class: "soft" }, "Reference titles are sent to the three databases."))));
  },

  revise() {
    let upload;
    const results = h("textarea", { placeholder: "Model A, MAE 0.312\nModel B, MAE 0.345\nTraining time, 3.5 hours" });
    const guidelines = h("textarea", { placeholder: "Paste the journal's author guidelines" });
    show(
      h("h1", {}, "Improve your paper, one change at a time"),
      h("p", { class: "lead" }, "PaperOrchestra reviews your paper, rewrites the weak parts and reviews it again. You decide on every change."),
      h("div", { class: "stack" }, needAi(),
        drop({ title: "Drop your LaTeX here", hint: "the source ZIP from Overleaf, or one .tex file", accept: ".zip,.tex", onfile: (f) => (upload = f.upload) }),
        field("Your real results", "Paste numbers, tables or logs. Any number in the rewrite that is not in here or in your paper gets flagged.", results),
        h("details", {}, h("summary", {}, "Journal guidelines"), guidelines),
        pick("Rounds of rewriting", "rounds", [["1", "One"], ["2", "Two"], ["3", "Three"]], "2"),
        h("div", { class: "row" }, press("Start revising", () => start("revise", { upload, results: results.value, guidelines: guidelines.value, rounds: picked("rounds") }), "main"), uses())));
  },

  respond() {
    let upload;
    const reviews = h("textarea", { placeholder: "Reviewer 1\nThe paper is well written, but …" });
    reviews.style.minHeight = "240px";
    show(
      h("h1", {}, "Answer your reviewers"),
      h("p", { class: "lead" }, "Splits the reviews you received into single points and drafts a reply to each. It never claims work you have not done, and it shows you anything it left out."),
      h("div", { class: "stack" }, needAi(),
        drop({ title: "Drop the paper they reviewed", hint: "PDF", accept: ".pdf", onfile: (f) => (upload = f.upload) }),
        field("The reviews", "Paste them word for word.", reviews),
        notice("", h("p", {}, "Only paste reviews of your own paper. Papers you review for others are confidential.")),
        h("div", { class: "row" }, press("Draft the replies", () => start("respond", { upload, reviews: reviews.value }), "main"), uses())));
  },

  write() {
    const title = h("input", { type: "text", maxlength: "120" });
    const idea = h("textarea", { placeholder: "The problem, your method and why it works" });
    const results = h("textarea", { placeholder: "Datasets, settings, every result you want in the paper" });
    const names = {
      article: "Plain article", "ieee-conference": "IEEE conference", "ieee-journal": "IEEE journal", elsevier: "Elsevier journal", acm: "ACM conference",
      "springer-lncs": "Springer LNCS", iclr2025: "ICLR 2025", cvpr2025: "CVPR 2025", own: "My own template",
    };
    let own;
    const ownDrop = h("div", { hidden: true }, drop({ small: true, title: "Drop your template ZIP", hint: "with its .tex and style files", accept: ".zip", onfile: (f) => (own = f.upload) }));
    const template = h("select", { onchange: (e) => (ownDrop.hidden = e.target.value !== "own") },
      Object.keys(names).filter((n) => n === "own" || state.templates.includes(n)).map((n) => h("option", { value: n }, names[n])));
    const figures = h("div", { class: "tight" }), added = [];
    show(
      h("h1", {}, "Turn an idea and real results into a first draft"),
      h("p", { class: "lead" }, "PaperOrchestra plans the paper, looks up related work, writes a draft, reviews it and improves it. You check it and make it yours."),
      h("div", { class: "stack" }, needAi(),
        field("Working title", null, title), field("Your idea", null, idea),
        field("Your results", "The draft may only use what you put here, so include everything.", results),
        drop({ small: true, symbol: "add_photo_alternate", title: "Add a figure", hint: "PDF, PNG or JPG", accept: ".pdf,.png,.jpg", onfile: (f) => {
          const caption = h("input", { type: "text", placeholder: "What it shows" });
          added.push({ upload: f.upload, caption });
          figures.append(field(f.name, null, caption));
        } }), figures, field("Template", null, template), ownDrop,
        h("div", { class: "row" }, press("Write the draft", () => start("write", {
          title: title.value, idea: idea.value, results: results.value, template: template.value, own_template: own,
          figures: added.map((f) => ({ upload: f.upload, caption: f.caption.value })),
        }), "main"), uses())));
  },

  settings() {
    const card = (p) => {
      const on = state.provider === p.id && p.has_key;
      const key = h("input", { type: "password", autocomplete: "off", spellcheck: "false", placeholder: p.has_key && p.id !== "local" ? "A key is saved. Paste a new one to replace it" : "Paste your key" });
      const url = h("input", { type: "text", spellcheck: "false", value: p.url || "" });
      const model = h("select", { onchange: async (e) => {
        try { await api("model", { provider: p.id, model: e.target.value }); await refresh(); screens.settings(); toast("Now using " + state.model + "."); } catch (error) { toast(error.message); }
      } }, p.models.map((m) => h("option", { value: m, selected: m === p.model }, m)));
      const about = {
        gemini: "What PaperOrchestra was built for, and the only one that can search Google. Flash models have a free tier.",
        openai: "Uses your OpenAI API account.", anthropic: "Uses your Anthropic API account.",
        openrouter: "One key for models from many companies.",
        local: "Your paper never leaves this computer. Needs Ollama or LM Studio and a strong graphics card. Smaller models review less well.",
      }[p.id];
      const connect = h("div", { class: "tight" },
        p.id === "local" ? field("Address", "Ollama uses port 11434 and LM Studio uses 1234.", url)
          : field("Key", h("span", {}, "Create one at ", h("a", { href: p.keys, target: "_blank" }, new URL(p.keys).hostname), ". It is kept in this computer's password store."), key),
        p.id === "openai" && h("details", {}, h("summary", { class: "soft" }, "Another address that speaks OpenAI's format"), url),
        h("div", { class: "row" }, press(p.has_key && p.model ? "Update" : "Connect", async (button) => {
          relabel(button, "Checking");
          try {
            const answer = await api("connect", { provider: p.id, key: key.value, url: p.url ? url.value : null });
            await refresh(); screens.settings(); toast(`Connected. Now using ${answer.model}.`);
          } finally { relabel(button, "Connect"); }
        }, "tonal"), p.model && press("Remove", async () => { await api("forget", { provider: p.id }); await refresh(); screens.settings(); toast("Removed."); }, "plain")));
      return h("section", { class: "provider" + (on ? " on" : "") },
        h("div", { class: "top" }, icon(p.id === "local" ? "computer" : "key"), h("div", {}, h("h3", {}, p.label), h("span", { class: "soft" }, about)),
          on ? h("span", { class: "chip info" }, "In use") : p.has_key && p.model && press("Use this", async () => { await api("model", { provider: p.id, model: p.model }); await refresh(); screens.settings(); })),
        p.model && field("Model", null, model),
        p.model ? h("details", {}, h("summary", { class: "soft" }, "Connection"), connect) : h("details", { open: p.id === "gemini" && !state.ready }, h("summary", {}, "Connect"), connect));
    };
    const scholar = h("input", { type: "password", autocomplete: "off", placeholder: state.has_scholar_key ? "A key is saved" : "Paste your key" });
    show(
      h("h1", {}, "Settings"),
      h("div", { class: "stack" },
        h("h2", {}, "AI model"),
        h("p", { class: "soft about" }, "Papers go straight from this computer to the provider you choose, and to nobody else. You pay the provider yourself. Read how it may use your text before you send unpublished work, above all on free tiers."),
        state.providers.map(card),
        h("h2", {}, "Semantic Scholar"),
        field("Key for Write", "Optional. Without one, references come from OpenAlex.", scholar),
        h("div", { class: "row" }, press("Save key", async () => { await api("scholar-key", { key: scholar.value }); await refresh(); screens.settings(); toast("Saved."); })),
        h("h2", {}, "About"),
        h("p", { class: "about" }, "Everything is saved in " + state.library),
        h("p", { class: "soft about" }, `PaperOrchestra Rehearsal ${state.version} is an unofficial app built on PaperOrchestra, which Google Research published under the Apache License 2.0. Google did not make it and does not endorse it. `,
          h("a", { href: state.homepage, target: "_blank" }, "Project page"))));
  },
};

// --- A job while it runs -----------------------------------------------------

const PARTS = {
  read: "Reading", search: "Closest published work", chair: "Chair", evidence: "Quotes and claims", submission: "Submission details", lookup: "Looking up references",
  typeset: "Building your paper", "first-review": "First review", layout: "Fixing the layout", check: "Numbers and citations",
  answer: "Drafting replies", cover: "Checking nothing is missed", outline: "Outline", literature: "Finding references", introduction: "Introduction",
  sections: "Main sections", refine: "Reviewing and refining",
};
const SPECIALISTS = ["Methods", "Novelty", "Evidence", "Clarity", "Reproducibility"];
function expected(job) {
  const count = (prefix, n) => Array.from({ length: n }, (_, i) => prefix + (i + 1));
  if (job.kind === "review") return ["read", ...(job.closest_work ? ["search"] : []), ...count("reviewer-", job.reviewers), ...(job.reviewers > 1 ? ["chair"] : []), "evidence"];
  if (job.kind === "check") return /\.bib$/i.test(job.file) ? ["read", "lookup"] : ["read", "submission", "lookup"];
  if (job.kind === "respond") return ["read", "answer", "cover"];
  if (job.kind === "revise") return ["typeset", "first-review", ...count("round-", job.rounds), "layout", "check"];
  return ["outline", "literature", "introduction", "sections", "refine", "layout", "check"];
}
function label(name, job) {
  const reviewer = /^reviewer-(\d)$/.exec(name);
  if (reviewer) return job.panel === "specialists" ? SPECIALISTS[reviewer[1] - 1] : "Reviewer " + reviewer[1];
  return PARTS[name] || name.replace(/^round-/, "Rewrite ");
}

// Each part gets a stave. A note is about two seconds of work, so a longer
// line really did take longer.
function stave(name, part, now) {
  const W = 600, gap = 7, top = 15, left = 6;
  const svg = draw("svg", { viewBox: `0 0 ${W} 58`, preserveAspectRatio: "xMinYMid meet", "aria-hidden": "true" });
  for (let i = 0; i < 5; i++) svg.append(draw("line", { x1: 0, x2: W, y1: top + i * gap, y2: top + i * gap }));
  if (!part) return svg;
  const seconds = Math.max(0, (part.state === "running" ? now : part.updated) - part.started);
  const count = Math.min(Math.max(1, Math.round(seconds / 2)), 48), step = Math.min(24, (W - 34) / count);
  let seed = [...name].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 9973, 7), pitch = 3 + (seed % 3);
  for (let i = 0; i < count; i++) {
    seed = (seed * 211 + 23) % 9973;
    pitch = Math.min(8, Math.max(0, pitch + (seed % 5) - 2));
    const x = left + 8 + i * step, y = top + 4 * gap - pitch * (gap / 2), up = pitch < 4;
    svg.append(draw("g", { class: "note" },
      draw("ellipse", { cx: x, cy: y, rx: 4.4, ry: 3.2, transform: `rotate(-20 ${x} ${y})` }),
      draw("path", { d: `M${x + (up ? 3.8 : -3.8)} ${y}v${up ? -19 : 19}`, fill: "none" })));
    if (i % 4 === 3 && i < count - 1) svg.append(draw("line", { x1: x + step / 2, x2: x + step / 2, y1: top, y2: top + 4 * gap }));
  }
  if (part.state === "done") {
    const x = Math.min(W - 4, left + 8 + count * step);
    svg.append(draw("line", { class: "bar", x1: x - 6, x2: x - 6, y1: top, y2: top + 4 * gap }), draw("line", { class: "bar end", x1: x, x2: x, y1: top, y2: top + 4 * gap }));
  }
  return svg;
}

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const thousands = (n) => n.toLocaleString("en-US");
const spent = (s) => s && s.calls > 0 && `${thousands(s.input + s.output)} tokens` + (s.cost != null ? `, about $${s.cost < 0.1 ? s.cost.toFixed(3) : s.cost.toFixed(2)}` : "");
let poll;

async function jobScreen(id) {
  clearTimeout(poll);
  const data = await api("job", { id });
  if (location.hash !== "#job/" + id) return;
  if (data.status !== "running") { await refresh(); return finished(id, data); }

  // Built once, then updated in place, so focus and scrolling stay put.
  if (main.dataset.live !== id) {
    show(
      h("h1", {}, data.job.title), h("p", { class: "lead" }), h("div", { class: "score" }),
      h("div", { class: "row" }, press("Stop", async () => { await api("stop", { id }); await jobScreen(id); }, "", "stop_circle"),
        h("span", { class: "soft" }, "You can use other apps while this runs. If you stop, you can continue later.")),
      h("div", { class: "stack" }, h("details", {}, h("summary", { class: "soft" }, "Details"), h("pre"))));
    main.dataset.live = id;
  }
  const parts = Object.fromEntries(data.parts.map((p) => [p.name, p]));
  const doing = {
    review: "Your reviewers are reading.", check: "Your references are being looked up.", revise: "Your paper is being reviewed and rewritten.",
    respond: "Your replies are being drafted.", write: "Your draft is being written.",
  }[data.job.kind];
  const begun = Math.min(...data.parts.map((p) => p.started), data.now);
  main.querySelector(".lead").textContent = `${doing} ${clock(data.now - begun)} so far` + (spent(data.spent) ? `, ${spent(data.spent)}.` : ".");
  main.querySelector(".score").replaceChildren(...expected(data.job).map((name, i) => {
    const part = parts[name];
    return h("div", { class: `part c${(i % 5) + 1} ${part?.state || "waiting"}` }, h("div", {}, h("b", {}, label(name, data.job)), part?.note && h("small", {}, part.note)), stave(name, part, data.now));
  }));
  const pre = main.querySelector("pre"), atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
  pre.textContent = data.log || "Nothing yet.";
  if (atEnd) pre.scrollTop = pre.scrollHeight;
  poll = setTimeout(() => jobScreen(id).catch((e) => toast(e.message)), 1000);
}

// --- A finished job ----------------------------------------------------------

const opens = (id, text, file, kind = "", symbol = "open_in_new") => press(text, () => api("open", { id, file }), kind, symbol);
const removal = (id) => press("Delete", async (button) => {
  if (button.dataset.sure) { await api("remove", { id }); location.hash = "home"; return; }
  button.dataset.sure = "1";
  relabel(button, "Delete for good?");
}, "plain", "delete");
const byWhom = (data) => h("p", { class: "soft" }, data.job.example ? "An example about an invented paper, written by hand."
  : `Written by ${data.job.model}, not by a person. Check each point before you act on it.` + (spent(data.spent) ? ` Used ${spent(data.spent)}.` : ""));

function finished(id, data) {
  const { job, result } = data;
  if (result?.ok) return ({ review: reviewResult, check: checkResult, revise: reviseResult, respond: respondResult, write: writeResult })[job.kind](id, data);
  show(
    h("h1", {}, job.title),
    h("div", { class: "stack" },
      data.status === "stopped" ? notice("", h("p", {}, "You stopped this before it finished. Steps that are done will not be paid for again.")) : notice("bad", h("p", {}, result.error)),
      h("div", { class: "row" }, press("Continue", async () => { await api("resume", { id }); await refresh(); await jobScreen(id); }, "main", "replay"), opens(id, "Open the folder", null), removal(id)),
      data.log && h("details", {}, h("summary", { class: "soft" }, "Details"), h("pre", {}, data.log))));
}

function tabs(views) {
  const page = h("div", { class: "stack" });
  const bar = h("div", { class: "tabs" }, views.map(([name, render], i) => h("button", { type: "button", "aria-pressed": String(!i), onclick: (e) => {
    bar.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget)));
    page.replaceChildren(...[render()].flat().filter(Boolean));
  } }, name)));
  page.append(...[views[0][1]()].flat().filter(Boolean));
  return [bar, page];
}
const quote = (q) => q && h("blockquote", {}, "“" + q.text + "” ", h("span", { class: "page" }, "page " + q.page));

function reviewResult(id, data) {
  const { job, result } = data, { review } = result;
  const ticked = new Set(data.ticked), all = [...review.weaknesses, ...review.questions];
  const progress = h("p", { class: "lead" });
  const count = () => (progress.textContent = all.length ? `${all.filter((t) => ticked.has(t)).length} of ${all.length} points dealt with` : "The reviewers raised no points.");
  const point = (text) => {
    const place = result.located?.[text] || {};
    const box = h("input", { type: "checkbox", checked: ticked.has(text), onchange: async (e) => {
      e.target.checked ? ticked.add(text) : ticked.delete(text);
      node.classList.toggle("done", e.target.checked); count();
      try { await api("tick", { id, ticked: [...ticked] }); } catch (error) { toast(error.message); }
    } });
    box.id = "p" + all.indexOf(text);
    const node = h("div", { class: "point" + (ticked.has(text) ? " done" : "") }, box, h("div", {}, h("label", { for: box.id }, text),
      h("div", { class: "under" }, quote(place.quote), place.action && h("p", {}, h("b", {}, "What to do: "), place.action))));
    return node;
  };
  const major = (t) => (result.located?.[t]?.size || "major") === "major";
  const group = (title, items) => items.length > 0 && h("section", {}, h("h2", {}, title), h("div", { class: "items" }, items.map(point)));
  const plain = (title, items) => items.length > 0 && h("section", { class: "tight" }, h("h2", {}, title), list(items));
  const verdicts = { supported: ["good", "Supported"], partly: ["care", "Partly"], "not shown": ["bad", "Not shown"] };
  const scores = (r) => h("table", {}, Object.entries(r.scores).map(([name, [a, b]]) => h("tr", {}, h("td", {}, name), h("td", {}, `${a} of ${b}`))));
  const views = [
    ["To do", () => [group("Fix first", review.weaknesses.filter(major)), group("Then fix", review.weaknesses.filter((t) => !major(t))), group("Questions to expect", review.questions)]],
    result.claims?.length && ["Claims", () => [h("p", { class: "soft about" }, "Each main claim and the best evidence for it inside your paper."), h("div", { class: "items" }, result.claims.map((c) => h("div", { class: "item" },
      h("div", { class: "row" }, h("span", { class: "chip " + verdicts[c.verdict][0] }, verdicts[c.verdict][1])), quote(c.claim), h("p", {}, c.why), c.evidence && h("p", { class: "soft" }, "Evidence: “" + c.evidence.text + "” page " + c.evidence.page))))]],
    ["What works", () => [plain("Strengths", review.strengths), plain("Limitations", review.limitations), review.summary && h("section", { class: "tight" }, h("h2", {}, "How they understood your paper"), h("p", { class: "about" }, review.summary))]],
    result.closest?.length && ["Closest work", () => [h("p", { class: "soft about" }, "From a search of OpenAlex. It can miss important papers, so do your own search too."), h("div", { class: "items" }, result.closest.map((p) => h("div", { class: "item" },
      h("a", { href: p.url, target: "_blank" }, p.title), h("span", { class: "soft" }, [p.authors.join(", "), p.year, p.venue].filter(Boolean).join(", ")))))]],
    result.reviews.length > 1 && ["Each reviewer", () => result.reviews.map((r) => h("details", { open: r === result.reviews[0] }, h("summary", {}, r.name || "Reviewer"), h("div", { class: "stack" }, plain("Weaknesses", r.weaknesses), plain("Questions", r.questions), plain("Strengths", r.strengths), scores(r))))],
    ["Scores", () => [h("p", { class: "soft about" }, "These are a model's opinion and change from run to run. The comments are worth more."), scores(review)]],
  ].filter(Boolean);
  count();
  show(
    h("h1", {}, job.title), progress, byWhom(data),
    h("div", { class: "row stack" }, opens(id, "Open in Word", "review.docx", "tonal", "description"),
      press("Copy", () => copy(all.map((t) => "- [ ] " + t).join("\n")), "", "content_copy"), opens(id, "Open the folder", null, "", "folder_open"), removal(id)),
    ...tabs(views));
}

const VERDICTS = {
  retracted: ["Retracted", "bad"], missing: ["Not found", "bad"], different: ["Details differ", "care"], unchecked: ["Could not check", ""], found: ["Confirmed", "good"],
};

function checkResult(id, data) {
  const { job, result } = data, refs = result.references;
  const groups = Object.keys(VERDICTS).map((v) => [v, refs.filter((r) => r.verdict === v)]).filter(([, rows]) => rows.length);
  const meter = h("div", { class: "meter", "aria-hidden": "true" }, groups.map(([v, rows]) => { const bar = h("i", { class: "v-" + v }); bar.style.flexGrow = rows.length; return bar; }));
  const row = (r) => h("div", { class: "item" },
    h("div", { class: "row" }, h("span", { class: "chip " + VERDICTS[r.verdict][1] }, VERDICTS[r.verdict][0]), h("span", { class: "soft" }, r.key)),
    h("p", {}, r.title || r.raw.slice(0, 320)), r.notes.map((n) => h("p", { class: "soft" }, n)),
    r.match && r.verdict !== "found" && h("p", { class: "soft" }, "Closest match: ", h("a", { href: r.match.url, target: "_blank" }, r.match.title), r.match.year && ` (${r.match.year})`));
  const attention = groups.filter(([v]) => v !== "found").flatMap(([, rows]) => rows), fine = refs.filter((r) => r.verdict === "found");
  show(
    h("h1", {}, job.title),
    h("p", { class: "lead" }, refs.length ? `${fine.length} of ${plural(refs.length, "reference", "references")} confirmed.` : "No reference list was found in this file."),
    h("div", { class: "row stack" }, opens(id, "Open in Word", "check.docx", "tonal", "description"), opens(id, "Open the folder", null, "", "folder_open"), removal(id)),
    h("div", { class: "stack" },
      refs.length > 0 && h("div", { class: "tight" }, meter, h("div", { class: "key" }, groups.map(([v, rows]) => h("span", { class: "v-" + v }, `${VERDICTS[v][0]} ${rows.length}`)))),
      (result.problems.length > 0 || !result.only_list) && h("section", { class: "tight" }, h("h2", {}, "Before you submit"), result.problems.length
        ? result.problems.map((p) => notice({ error: "bad", warning: "care" }[p.level] || "", h("p", {}, h("b", {}, p.title)), p.detail && h("p", { class: "soft" }, p.detail), p.items.length > 0 && list(p.items)))
        : notice("good", h("p", {}, "No slips were found."))),
      attention.length > 0 && h("section", {}, h("h2", {}, "References to look at"), h("div", { class: "items" }, attention.map(row))),
      fine.length > 0 && h("details", {}, h("summary", {}, `Confirmed references (${fine.length})`), h("div", { class: "items" }, fine.map(row))),
      result.left_out > 0 && notice("care", h("p", {}, `${result.left_out} references were left out because the list is very long.`)),
      h("p", { class: "soft about" }, result.from_pdf && "These references were read from a PDF, which is less exact than a .bib file. ", "Confirmed means that a paper with this title, author and year exists. It does not mean that the paper says what you cite it for.")));
}

function warnings(check) {
  const lines = [
    [check.new_numbers, "Numbers that are not in your paper or results: "], [check.unknown_citations, "Citations that are not in your references: "],
    [check.lost_numbers, "Numbers that disappeared: "], [check.lost_citations, "Citations that disappeared: "],
  ].filter(([items]) => items.length);
  return lines.length ? notice("bad", h("p", {}, h("b", {}, "Check these first")), lines.map(([items, text]) => h("p", {}, text + items.join(", "))))
    : notice("good", h("p", {}, "No new or missing numbers or citations were found."));
}

function reviseResult(id, data) {
  const { job, result } = data, decisions = { ...data.decisions }, tally = h("span", {}), cards = [];
  const update = () => {
    const yes = Object.values(decisions).filter(Boolean).length, no = Object.values(decisions).length - yes;
    tally.textContent = `${yes} accepted, ${no} kept as they were, ${result.changes.length - yes - no} to decide`;
    cards.forEach((paint) => paint());
  };
  const save = async () => { update(); await api("decide", { id, decisions }); };
  const runs = (parts, tag) => parts.map(([changed, text]) => (changed ? h(tag, {}, text) : text));
  const card = (change) => {
    const yours = h("div", { class: "side" }, h("h3", {}, "Yours"), h("div", { class: "text" }, change.before.length ? runs(change.before, "del") : "Nothing here"));
    const theirs = h("div", { class: "side" }, h("h3", {}, "Suggested"), h("div", { class: "text" }, change.after.length ? runs(change.after, "ins") : "Remove this"));
    const accept = press("Accept", () => { decisions[change.id] = true; return save(); });
    const keep = press("Keep mine", () => { decisions[change.id] = false; return save(); });
    cards.push(() => {
      const d = decisions[change.id];
      accept.className = d === true ? "chosen" : ""; keep.className = d === false ? "chosen" : "";
      yours.classList.toggle("off", d === true); theirs.classList.toggle("off", d === false);
    });
    return h("article", { class: "change" }, h("div", { class: "row" }, h("h3", {}, change.section || "Before the first section"), change.warnings.map((w) => h("span", { class: "chip bad" }, w))),
      yours, theirs, h("div", { class: "row" }, accept, keep));
  };
  const built = h("div", { class: "row" });
  const mine = (files) => built.replaceChildren(...(files.includes("my_version.pdf") ? [
    opens(id, "Open my PDF", "my_version.pdf"), opens(id, "Open my LaTeX", "my_version.tex"),
    press("Review it again", () => start("review", { from_job: id, file: "my_version.pdf", title: job.title }), "", "rate_review"),
  ] : []));
  const any = result.changes.length > 0;
  show(
    h("h1", {}, job.title),
    h("p", { class: "lead" }, any ? `${plural(result.changes.length, "suggested change", "suggested changes")}. Your version uses only the ones you accept.` : "No rewrite scored better than your own text, so there is nothing to change."),
    byWhom(data),
    h("div", { class: "stack" }, warnings(result.check),
      result.needs_author.length > 0 && h("section", { class: "tight" }, h("h2", {}, "Only you can do these"), list(result.needs_author)),
      result.review.weaknesses.length > 0 && h("details", {}, h("summary", {}, "What the reviewers criticised"), list(result.review.weaknesses)),
      any && h("section", { class: "tight" }, h("h2", {}, "Changes"), result.changes.map(card)),
      h("div", { class: "row" }, opens(id, "Open the full suggestion", "suggested.pdf"), opens(id, "Open the folder", null, "", "folder_open"), removal(id)),
      any && h("div", { class: "finish" }, h("div", { class: "row" }, tally, press("Accept the rest without warnings", async () => {
        for (const c of result.changes) if (!(c.id in decisions) && !c.warnings.length) decisions[c.id] = true;
        await save();
      }, "plain")), h("div", { class: "row" }, press("Build my version", async (button) => {
        relabel(button, "Building the PDF");
        try { await api("assemble", { id }); mine(["my_version.pdf"]); toast("Your version is ready. Your original files are unchanged."); } finally { relabel(button, "Build my version"); }
      }, "main"), built))));
  mine(data.files);
  update();
}

function respondResult(id, data) {
  const { job, result } = data, replies = { ...data.replies };
  const kinds = { request: ["info", "Request"], question: ["info", "Question"], criticism: ["care", "Criticism"], praise: ["good", "Praise"] };
  let timer;
  const save = () => api("reply", { id, replies });
  const card = (p, i) => {
    const text = h("textarea", { "aria-label": "Your reply", oninput: (e) => {
      replies[p.id] = e.target.value;
      clearTimeout(timer);
      timer = setTimeout(() => save().catch((error) => toast(error.message)), 700);
    } });
    text.value = replies[p.id] ?? p.reply;
    const block = h("blockquote", {}, p.comment);
    block.classList.add("c" + ((new Set(result.points.slice(0, i + 1).map((x) => x.reviewer)).size - 1) % 5 + 1));
    return h("article", { class: "change" },
      h("div", { class: "row" }, h("h3", {}, p.reviewer), h("span", { class: "chip " + kinds[p.kind][0] }, kinds[p.kind][1]), !p.exact && h("span", { class: "chip care" }, "Not quoted word for word"), p.todo && h("span", { class: "chip bad" }, "Needs you")),
      block, field("Your reply", null, text), p.todo && h("p", {}, h("b", {}, "Only you can do this: "), p.todo), p.change && h("p", {}, h("b", {}, "Change in the paper: "), p.change), p.where && quote(p.where));
  };
  const open = result.points.filter((p) => p.todo).length;
  show(
    h("h1", {}, job.title),
    h("p", { class: "lead" }, `${plural(result.points.length, "point", "points")} from your reviewers` + (open ? `, ${open} of them need something only you can do.` : ".")),
    byWhom(data),
    h("div", { class: "row stack" }, press("Open the letter in Word", async () => { clearTimeout(timer); await save(); await api("open", { id, file: "response.docx" }); }, "tonal", "description"), opens(id, "Open the folder", null, "", "folder_open"), removal(id)),
    h("div", { class: "stack" },
      notice("care", h("p", {}, "These are drafts. Replace everything in [AUTHOR: …], and only say that you did something once you have done it.")),
      result.missed.length > 0 && notice("bad", h("p", {}, h("b", {}, "Not answered yet")), h("p", { class: "soft" }, "These sentences are in the reviews, but no reply covers them."), list(result.missed)),
      h("div", { class: "tight" }, result.points.map(card))));
}

function writeResult(id, data) {
  const { job, result } = data;
  show(
    h("h1", {}, job.title),
    h("p", { class: "lead" }, result.references ? `Your first draft is ready, with ${plural(result.references, "reference", "references")} to check.` : "Your first draft is ready, but without references."), byWhom(data),
    h("div", { class: "stack" }, warnings(result.check),
      !result.references && notice("care", h("p", {}, "The search found no papers. Try again later, or add references yourself.")),
      h("p", { class: "about" }, "Read all of it before you share it. Open every reference and make sure it says what the draft claims. Many journals and universities ask you to say that you used AI."),
      h("div", { class: "row" }, opens(id, "Open the PDF", "draft.pdf", "main"), opens(id, "Open the LaTeX", "draft.tex"),
        press("Review this draft", () => start("review", { from_job: id, file: "draft.pdf", title: job.title }), "", "rate_review"), opens(id, "Open the folder", null, "", "folder_open"), removal(id))));
}

// --- Moving around -----------------------------------------------------------

async function route() {
  clearTimeout(poll);
  document.getElementById("toast").textContent = "";
  const [name, id] = (location.hash.slice(1) || "home").split("/");
  try {
    await refresh();
    if (name === "job" && id) await jobScreen(id);
    else (screens[name] || screens.home)();
  } catch (error) {
    show(h("h1", {}, "That did not work"), h("p", { class: "lead" }, error.message));
  }
  main.scrollTop = 0;
  main.focus({ preventScroll: true });
}
addEventListener("hashchange", route);
setInterval(() => api("ping").catch(() => {}), 60000); // in a browser, this keeps the app open
route();
