// ============================================================================
// Law Lens - passage search (hybrid retrieval over every document)
// ============================================================================

const researchInput = document.getElementById("researchInput");
const researchBtn = document.getElementById("researchBtn");
const researchModeSel = document.getElementById("researchMode");
const researchResults = document.getElementById("researchResults");

const RESEARCH_STOP = new Set("a an the of to in on at by for and or is are was were be what which who when where how does did do any there with from this that".split(" "));

// Highlights query words in the passage. Builds text nodes only, so passage text is never parsed as HTML.
function markTerms(text, query) {
  const node = el("div", undefined, "result__text");
  const terms = [...new Set((query.toLowerCase().match(/[a-z0-9]+/g) || []).filter((w) => w.length > 2 && !RESEARCH_STOP.has(w)))];
  if (!terms.length) {
    node.textContent = text;
    return node;
  }
  const pattern = new RegExp(`\\b(${terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\w*`, "gi");
  let pos = 0;
  for (const m of text.matchAll(pattern)) {
    node.append(document.createTextNode(text.slice(pos, m.index)), el("mark", m[0]));
    pos = m.index + m[0].length;
  }
  node.append(document.createTextNode(text.slice(pos)));
  return node;
}

function modeText(mode) {
  const names = { bm25: "keyword", dense: "meaning", rerank: "re-rank" };
  return String(mode || "")
    .split("+")
    .map((m) => m.replace(/^(bm25|dense|rerank)/, (x) => names[x]))
    .join(" + ");
}

function scoreText(r) {
  if (typeof r.rerank_score === "number") return `Relevance ${r.rerank_score}/10`;
  if (typeof r.fused_score === "number") return `Score ${r.fused_score.toFixed(4)}`;
  return "";
}

function rankText(r) {
  const parts = [`Page ${r.page}`];
  if (r.bm25_rank) parts.push(`keyword rank ${r.bm25_rank}`);
  if (r.dense_rank) parts.push(`meaning rank ${r.dense_rank}`);
  return parts.join(", ");
}

function renderResearchResults(query, data) {
  researchResults.replaceChildren();
  const results = data.results || [];
  if (!results.length) {
    const card = el("div", undefined, "card");
    card.append(emptyState("search", "No matching passages", `Nothing in this case matched "${query}". Try other words, or use meaning-based ranking.`));
    researchResults.append(card);
    return;
  }

  const list = el("div", undefined, "results");
  const summary = el("div", undefined, "results__summary");
  summary.append(el("span", `${plural(results.length, "passage")} for "${query}"`), el("span", `Ranked by ${modeText(data.mode_used)}`));
  list.append(summary);

  if (data.notes && data.notes.length) {
    const n = el("div", undefined, "notice notice--warn");
    n.append(icon("alertTriangle"), el("span", `Some ranking signals were skipped: ${data.notes.join(" ")}`));
    list.append(n);
  }

  results.forEach((r, idx) => {
    const card = el("article", undefined, "card result");
    const head = el("div", undefined, "result__head");
    head.append(el("span", String(idx + 1), "result__rank"), cidButton(r.chunk_id, ""), el("span", scoreText(r), "result__score"));
    const foot = el("div", undefined, "result__foot");
    const open = el("button", "Read in context", "btn btn--ghost btn--sm");
    open.type = "button";
    open.prepend(icon("externalLink", 14));
    open.addEventListener("click", () => showSource(r.chunk_id, "", open));
    foot.append(el("span", rankText(r)), open);
    card.append(head, markTerms(r.text, query), foot);
    list.append(card);
  });
  researchResults.append(list);
}

async function runLegalResearch() {
  const query = researchInput.value.trim();
  if (!query) {
    toast("Type something to search for.", "warn");
    researchInput.focus();
    return;
  }
  setBusy(researchBtn, true);
  setStatus("researchStatus", "Searching all passages...");
  try {
    const data = await postJSON("/retrieve", { query, k: 10, mode: researchModeSel.value });
    renderResearchResults(query, data);
    setStatus("researchStatus", "");
    logActivity("Passages searched", `"${query.slice(0, 60)}": ${plural((data.results || []).length, "result")}.`, "info");
  } catch (err) {
    researchResults.replaceChildren();
    const n = el("div", undefined, "notice notice--error");
    n.append(icon("alertTriangle"), el("span", err.message));
    researchResults.append(n);
    setStatus("researchStatus", "");
  } finally {
    setBusy(researchBtn, false);
  }
}

function researchEmpty() {
  const card = el("div", undefined, "card");
  card.append(emptyState("search", "Search the record", "Enter a name, date, section or idea. Results show the exact passage and where it is in the PDF."));
  researchResults.replaceChildren(card);
}

researchBtn.addEventListener("click", runLegalResearch);
researchInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") runLegalResearch();
});
document.addEventListener("case-changed", (e) => {
  if (e.detail.isNewCase) researchEmpty();
});
researchEmpty();
