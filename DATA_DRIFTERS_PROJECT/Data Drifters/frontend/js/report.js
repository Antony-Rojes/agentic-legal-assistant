// ============================================================================
// Law Lens - readiness check: missing information matrix and contradictions
// ============================================================================

const draftTypeSel = document.getElementById("draftType");
const analyzeBtn = document.getElementById("analyzeBtn");
const reportEl = document.getElementById("report");

const STATUS_BADGE = { found: "badge--ok", blank: "badge--warn", missing: "badge--bad" };
const CONFIDENCE_BADGE = { high: "badge--ok", medium: "badge--warn", low: "badge--bad", none: "badge--neutral" };
const SEVERITY_BADGE = { high: "badge--bad", medium: "badge--warn", low: "badge--neutral" };

function badge(text, cls) {
  return el("span", text, `badge ${cls}`);
}

function card(title, subtitle, aside) {
  const box = el("div", undefined, "card");
  const head = el("div", undefined, "card__head");
  const titles = el("div");
  titles.append(el("h2", title, "card__title"));
  if (subtitle) titles.append(el("p", subtitle, "card__sub"));
  head.append(titles);
  if (aside) head.append(aside);
  const body = el("div", undefined, "card__body");
  box.append(head, body);
  return { box, body };
}

function evidence(chunkId, quote, value) {
  const box = el("div", undefined, "evidence");
  if (value !== undefined) box.append(el("span", value, "evidence__value"));
  const line = el("div", undefined, "evidence__line");
  line.append(cidButton(chunkId, quote));
  if (quote) line.append(el("span", quote, "quote"));
  box.append(line);
  return box;
}

function readinessCard(mi) {
  const r = mi.readiness;
  const good = r.percent >= 70;
  const { box, body } = card(`Readiness for ${mi.label.toLowerCase()}`, `Checked ${formatTime(mi.analyzed_at)}`,
    badge(r.status.startsWith("Ready") ? "Ready to draft" : "Has gaps", good ? "badge--ok" : "badge--warn"));
  const grid = el("div", undefined, "readiness");
  const left = el("div");
  left.append(el("div", `${r.percent}%`, "readiness__pct"),
    el("p", `${r.required_found} of ${r.required_total} required items found. ${r.status}.`, "readiness__text"));
  const bar = el("div", undefined, "progress");
  const fill = el("div", undefined, `progress__fill ${good ? "is-good" : ""}`);
  fill.style.width = `${r.percent}%`;
  bar.append(fill);
  grid.append(left, bar);
  body.append(grid);
  return box;
}

function questionsCard(questions) {
  const { box, body } = card("Needs your attention", "Provide these details or resolve these conflicts before filing.",
    badge(plural(questions.length, "item"), "badge--warn"));
  const list = el("ul", undefined, "todo-list");
  questions.forEach((q) => list.append(el("li", q)));
  body.append(list);
  return box;
}

function matrixCard(mi) {
  const { box, body } = card("What the filing needs", "Each item, whether it was found, and the passage it came from.");
  body.className = "card__body card__body--flush";
  const wrap = el("div", undefined, "table-wrap");
  const table = el("table", undefined, "table table--matrix");
  const thead = el("thead");
  const head = el("tr");
  ["Item", "Status", "Confidence", "Source in the documents"].forEach((h) => head.append(el("th", h)));
  thead.append(head);
  const tbody = el("tbody");

  mi.fields.forEach((f) => {
    const row = el("tr");
    const item = el("td");
    item.append(el("span", f.label, "field-label"), badge(f.importance, f.importance === "required" ? "badge--stamp" : "badge--neutral"));

    const status = el("td");
    status.append(badge(f.status, STATUS_BADGE[f.status] || "badge--neutral"));

    const conf = el("td");
    conf.append(badge(f.confidence, CONFIDENCE_BADGE[f.confidence] || "badge--neutral"));
    if (f.reason) conf.append(el("p", f.reason, "cell-note"));

    const src = el("td");
    if (f.status === "missing") {
      src.append(el("span", "[information needed]", "s-missing"));
      if (f.possible_mentions && f.possible_mentions.length) {
        src.append(el("p", "Passages that may mention it:", "cell-note"));
        f.possible_mentions.forEach((m) => src.append(evidence(m.chunk_id, m.text)));
      }
    } else {
      f.sources.forEach((s) => src.append(evidence(s.chunk_id, s.quote, s.value)));
    }
    row.append(item, status, conf, src);
    tbody.append(row);
  });

  table.append(thead, tbody);
  wrap.append(table);
  body.append(wrap);

  if (mi.unverified_extractions && mi.unverified_extractions.length) {
    const note = el("div", undefined, "card__body");
    mi.unverified_extractions.forEach((u) => {
      note.append(el("p", `${u.doc_id}: dropped ${u.keys.join(", ")} because the quote was not found in the text.`, "small muted"));
    });
    box.append(note);
  }
  return box;
}

function contradictionsCard(c) {
  const count = c.items.length;
  const { box, body } = card("Contradictions", `Compared by ${c.checked_by.join(" and ")}. ${plural(c.dropped_unverified, "unverified suggestion")} dropped.`,
    badge(count ? `${count} found` : "None found", count ? "badge--bad" : "badge--ok"));

  if (c.gemini_error) {
    const n = el("div", undefined, "notice notice--warn");
    n.append(icon("alertTriangle"), el("span", `Only the rule-based comparison ran. Gemini was unavailable: ${c.gemini_error}`));
    body.append(n);
  }
  if (!count) {
    body.append(emptyState("check", "No contradictions found", "Dates, names, numbers and sections agree across the documents."));
    return box;
  }

  const list = el("div", undefined, "conflicts");
  c.items.forEach((it) => {
    const item = el("article", undefined, `conflict conflict--${it.severity}`);
    const head = el("div", undefined, "conflict__head");
    const topic = el("div", undefined, "conflict__topic");
    topic.append(badge(it.severity, SEVERITY_BADGE[it.severity] || "badge--neutral"), el("span", it.topic));
    head.append(topic, el("span", `${it.scope}, found by ${it.detected_by}`, "conflict__meta"));
    item.append(head);
    if (it.explanation) item.append(el("p", it.explanation, "conflict__why"));
    const sides = el("div", undefined, "conflict__sides");
    it.sides.forEach((s, i) => {
      const side = el("div", undefined, "side");
      side.append(el("span", `Version ${i + 1}`, "side__label"), evidence(s.chunk_id, s.quote, s.value));
      sides.append(side);
    });
    item.append(sides);
    list.append(item);
  });
  body.append(list);
  return box;
}

function renderReport(missing, contradictions) {
  reportEl.replaceChildren();
  if (missing) {
    reportEl.append(readinessCard(missing));
    if (missing.questions && missing.questions.length) reportEl.append(questionsCard(missing.questions));
  }
  if (contradictions) reportEl.append(contradictionsCard(contradictions));
  if (missing) reportEl.append(matrixCard(missing));
}

function refreshReport(store) {
  const out = store.outputs || {};
  if (!store.documents.length) {
    reportEl.replaceChildren();
    setStatus("reportStatus", "Upload documents first, then run the check.");
    return;
  }
  if (out.missing_info && out.contradictions) {
    if (out.missing_info.draft_type) draftTypeSel.value = out.missing_info.draft_type;
    renderReport(out.missing_info, out.contradictions);
    setStatus("reportStatus", "");
  } else {
    reportEl.replaceChildren();
    setStatus("reportStatus", "Documents changed since the last check. Run the check to see the current report.");
  }
}

async function runAnalysis() {
  setBusy(analyzeBtn, true);
  setStatus("reportStatus", "Checking required items and comparing documents. This usually takes 20 to 60 seconds.");
  try {
    const data = await postJobJSON("/analyze", { draft_type: draftTypeSel.value });
    renderReport(data.missing_info, data.contradictions);
    setStatus("reportStatus", data.saved ? "" : "The documents changed while checking. Run the check again.");
    toast("Readiness check complete.", "success");
    logActivity("Readiness checked", `${data.missing_info.readiness.percent}% ready for ${data.missing_info.label.toLowerCase()}, ${plural(data.contradictions.items.length, "contradiction")}.`, "success");
    await loadCase();
  } catch (err) {
    toast(`Readiness check failed: ${err.message}`, "error", 7000);
    setStatus("reportStatus", err.message);
  } finally {
    setBusy(analyzeBtn, false);
  }
}

analyzeBtn.addEventListener("click", runAnalysis);
document.addEventListener("case-changed", (e) => refreshReport(e.detail.store));
