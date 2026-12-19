// ============================================================================
// Law Lens - citations and the source drawer
// cidButton()          : chunk ID button that opens the passage in context
// sentencesParagraph() : validated sentences with numbered [n] citation markers
// sourcesList()        : numbered list of the citations used in a text
// validationChecks()   : summary of what the citation validator did
// ============================================================================

let lastSourceTrigger = null;

// Finds the quote inside the chunk text, ignoring case and spacing differences.
function findQuote(text, quote) {
  const parts = (quote || "").split(/\.\.\.|\u2026/).map((p) => p.trim()).filter(Boolean);
  const ranges = [];
  for (const part of parts) {
    const words = part.split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const match = new RegExp(words.join("\\s+"), "i").exec(text);
    if (!match) return [];
    ranges.push([match.index, match.index + match[0].length]);
  }
  return ranges.sort((a, b) => a[0] - b[0]);
}

function highlighted(text, quote) {
  const box = el("div", undefined, "src-main");
  const ranges = findQuote(text, quote);
  let pos = 0;
  ranges.forEach(([start, end]) => {
    if (start < pos) return;
    box.append(document.createTextNode(text.slice(pos, start)), el("mark", text.slice(start, end)));
    pos = end;
  });
  box.append(document.createTextNode(text.slice(pos)));
  return { box, found: ranges.length > 0 };
}

function contextBlock(label, text) {
  const box = el("div", undefined, "src-ctx");
  box.append(el("span", label, "src-ctx__label"), document.createTextNode(text));
  return box;
}

function openDrawer() {
  const panel = document.getElementById("sourcePanel");
  panel.hidden = false;
  requestAnimationFrame(() => panel.classList.add("is-open"));
  document.getElementById("sourceBackdrop").classList.add("is-active");
}

async function showSource(chunkId, quote, trigger) {
  lastSourceTrigger = trigger || null;
  const body = document.getElementById("sourceBody");
  document.getElementById("sourceTitle").textContent = chunkId;
  body.replaceChildren(el("p", "Loading passage...", "loading"));
  openDrawer();

  try {
    const data = await api(`/chunk/${encodeURIComponent(chunkId)}`);
    const c = data.chunk;

    const meta = el("div", undefined, "src-meta");
    meta.append(el("span", data.filename, "src-meta__file"));
    const row = el("div", undefined, "src-meta__row");
    row.append(el("span", `Page ${c.page}`, "badge badge--neutral"), el("span", `Paragraph ${c.paragraph}`, "badge badge--neutral"));
    if (c.source === "ocr") row.append(el("span", "Read by OCR", "badge badge--warn"));
    meta.append(row);
    const link = el("a", "Open the PDF at this page", "src-link");
    link.href = `/pdf/${encodeURIComponent(data.doc_id)}#page=${c.page}`;
    link.target = "_blank";
    link.rel = "noopener";
    link.prepend(icon("externalLink", 14));
    meta.append(link);

    const parts = [meta];
    if (data.before) parts.push(contextBlock("Paragraph before", data.before.text));
    const { box, found } = highlighted(c.text, quote);
    parts.push(box);
    if (data.after) parts.push(contextBlock("Paragraph after", data.after.text));

    if (quote) {
      const verdict = el("div", undefined, `notice ${found ? "notice--ok" : "notice--info"}`);
      verdict.append(
        icon(found ? "check" : "info"),
        el("span", found
          ? "The quoted text is highlighted above, exactly as it appears in the document."
          : "The quote matched after normalising punctuation and spacing.")
      );
      parts.push(verdict);
      if (!found) parts.push(el("p", quote, "quote"));
    }
    body.replaceChildren(...parts);
    document.getElementById("sourceClose").focus();
  } catch (err) {
    body.replaceChildren(el("div", err.message, "notice notice--error"));
  }
}

function closeSource() {
  const panel = document.getElementById("sourcePanel");
  if (panel.hidden) return;
  panel.classList.remove("is-open");
  document.getElementById("sourceBackdrop").classList.remove("is-active");
  setTimeout(() => { panel.hidden = true; }, 220);
  if (lastSourceTrigger && typeof lastSourceTrigger.focus === "function") lastSourceTrigger.focus();
}

document.getElementById("sourceClose").addEventListener("click", closeSource);
document.getElementById("sourceBackdrop").addEventListener("click", closeSource);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeSource();
});

function cidButton(chunkId, quote) {
  const b = el("button", chunkId, "cid");
  b.type = "button";
  b.title = "Read this passage in context";
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    showSource(chunkId, quote, b);
  });
  return b;
}

// Validated sentences as one paragraph. Every citation becomes a numbered marker; refs collects them.
function sentencesParagraph(sentences, refs, reviewHandler = null, sectionId = null) {
  const p = el("p");
  (sentences || []).forEach((s, sentenceIndex) => {
    const span = el("span");
    if (s.status === "replaced") {
      span.textContent = s.text;
      span.className = "s-replaced";
      span.title = `Removed by the citation check. Original: "${s.original_text || ""}"`;
    } else {
      s.text.split(/(\[information needed[^\]]*\])/i).forEach((part) => {
        if (!part) return;
        span.append(/^\[information needed/i.test(part) ? el("span", part, "s-missing") : document.createTextNode(part));
      });
    }
    p.append(span);

    if (s.status === "needs_review") {
      span.classList.add("s-review");
      span.title = (s.issues || []).join(" ") || "Semantic support needs lawyer review.";
    }
    if (s.review && s.review.status === "rejected") span.classList.add("s-rejected");
    if (s.review && s.review.status === "approved") span.classList.add("s-approved");
    (s.citations || []).forEach((c) => {
      refs.push(c);
      const n = refs.length;
      const b = el("button", String(n), "cite");
      b.type = "button";
      b.title = `${c.chunk_id}: "${c.quote}"`;
      b.setAttribute("aria-label", `Source ${n}, ${c.chunk_id}`);
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        showSource(c.chunk_id, c.quote, b);
      });
      p.append(b);
    });
    if (reviewHandler) {
      const controls = el("span", undefined, "review-controls");
      const state = (s.review && s.review.status) || "pending";
      const approve = el("button", state === "approved" ? "Approved" : "Approve", "review-btn review-btn--approve");
      approve.type = "button";
      approve.disabled = state === "approved";
      approve.addEventListener("click", (event) => {
        event.stopPropagation();
        reviewHandler("approved", sectionId, sentenceIndex, s);
      });
      const edit = el("button", "Edit", "review-btn");
      edit.type = "button";
      edit.addEventListener("click", (event) => {
        event.stopPropagation();
        const editedText = window.prompt("Edit this statement. Its citations will be checked again.", s.text);
        if (editedText !== null && editedText.trim() && editedText.trim() !== s.text) {
          reviewHandler("approved", sectionId, sentenceIndex, s, editedText.trim());
        }
      });
      const reject = el("button", state === "rejected" ? "Restore" : "Reject", "review-btn review-btn--reject");
      reject.type = "button";
      reject.addEventListener("click", (event) => {
        event.stopPropagation();
        reviewHandler(state === "rejected" ? "pending" : "rejected", sectionId, sentenceIndex, s);
      });
      controls.append(approve, edit, reject);
      p.append(controls);
    }
    p.append(document.createTextNode(" "));
  });
  return p;
}

function sourcesList(refs) {
  const ol = el("ol", undefined, "sources-list");
  refs.forEach((c, idx) => {
    const li = el("li");
    li.append(el("span", `[${idx + 1}]`, "sources-list__n"), cidButton(c.chunk_id, c.quote), el("span", c.quote, "quote"));
    ol.append(li);
  });
  return ol;
}

function validationChecks(v) {
  const box = el("div", undefined, "checks");
  const item = (value, label, tone, iconName) => {
    const card = el("div", undefined, `check ${tone ? `check--${tone}` : ""}`);
    const top = el("span", undefined, "check__label");
    top.append(icon(iconName, 14), el("span", label));
    card.append(top, el("strong", String(value), "check__value"));
    box.append(card);
  };
  item(v.verified + v.repaired, "Statements verified", "good", "check");
  item(v.citations_corrected, "Citations corrected", "", "refresh");
  item(v.replaced, "Replaced with a gap", v.replaced ? "warn" : "", "alertTriangle");
  item(v.removed, "Template lines removed", v.removed ? "warn" : "", "trash");
  item(`${v.groundedness_before_pct}%`, "Grounded before check", "", "info");
  item(`${v.groundedness_after_pct}%`, "Grounded after check", "good", "shieldCheck");
  item(v.fabrications_left, "Unsupported left", v.fabrications_left ? "bad" : "good", "shieldCheck");
  item(v.needs_review || 0, "Semantic review pending", v.needs_review ? "warn" : "good", "alertTriangle");
  item(v.semantic_entailed || 0, "Semantically supported", "good", "check");
  return box;
}
