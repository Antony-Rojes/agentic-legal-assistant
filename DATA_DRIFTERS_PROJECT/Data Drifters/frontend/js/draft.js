// ============================================================================
// Law Lens - drafting: generate, show as court paper, download, print, copy
// ============================================================================

const draftKind = document.getElementById("draftKind");
const draftBtn = document.getElementById("draftBtn");
const draftInstructions = document.getElementById("draftInstructions");
const draftOut = document.getElementById("draftOut");

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (_) {
    const area = el("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
}

function printDraft() {
  document.body.classList.add("printing-draft");
  const done = () => {
    document.body.classList.remove("printing-draft");
    window.removeEventListener("afterprint", done);
  };
  window.addEventListener("afterprint", done);
  window.print();
  setTimeout(done, 1000);
}

function draftPaper(d) {
  const paper = el("article", undefined, "paper");
  paper.append(el("h3", d.title, "paper__title"));
  const refs = [];
  d.sections.forEach((sec) => {
    if (!sec.sentences.length) return;
    const section = el("section", undefined, "paper__section");
    section.append(el("h4", sec.heading, "paper__heading"), sentencesParagraph(sec.sentences, refs, reviewDraftSentence, sec.id));
    paper.append(section);
  });
  if (refs.length) {
    const sources = el("section", undefined, "paper__sources");
    sources.append(el("h4", "Sources", "paper__heading"), sourcesList(refs));
    paper.append(sources);
  }
  const wrap = el("div", undefined, "paper-wrap");
  wrap.append(paper);
  return wrap;
}

function draftToolbar(d, paperWrap) {
  const bar = el("div", undefined, "toolbar");
  const download = el("a", "Download DOCX", "btn btn--primary btn--sm");
  download.href = `/draft/${encodeURIComponent(d.draft_type)}.docx`;
  download.prepend(icon("download", 14));
  const pdf = el("a", "Download PDF", "btn btn--secondary btn--sm");
  pdf.href = `/draft/${encodeURIComponent(d.draft_type)}.pdf`;
  pdf.prepend(icon("download", 14));
  const txt = el("a", "Plain text", "btn btn--ghost btn--sm");
  txt.href = `/draft/${encodeURIComponent(d.draft_type)}.txt`;
  txt.prepend(icon("download", 14));

  const print = el("button", "Print", "btn btn--secondary btn--sm");
  print.type = "button";
  print.prepend(icon("printer", 14));
  print.addEventListener("click", printDraft);

  const copy = el("button", "Copy text", "btn btn--secondary btn--sm");
  copy.type = "button";
  copy.prepend(icon("copy", 14));
  copy.addEventListener("click", async () => {
    await copyText(paperWrap.innerText);
    toast("Draft copied to the clipboard.", "success");
  });
  const approveAll = el("button", "Approve all", "btn btn--secondary btn--sm");
  approveAll.type = "button";
  approveAll.prepend(icon("check", 14));
  approveAll.addEventListener("click", async () => {
    try {
      await postJSON(`/draft/${encodeURIComponent(d.draft_type)}/approve-all`, {});
      toast("All statements marked as reviewed and approved.", "success");
      await loadCase();
    } catch (error) {
      toast(error.message, "error");
    }
  });
  bar.append(approveAll, download, pdf, txt, print, copy);
  return bar;
}

async function reviewDraftSentence(action, sectionId, sentenceIndex, sentence, editedText = null) {
  setStatus("draftStatus", "Saving review and checking edited evidence...");
  try {
    await postJSON(`/draft/${encodeURIComponent(draftKind.value)}/review`, {
      action, section_id: sectionId, sentence_index: sentenceIndex, edited_text: editedText,
    });
    setStatus("draftStatus", "");
    toast(`Statement ${action === "approved" ? "approved" : action === "rejected" ? "rejected" : "updated"}.`, "success");
    await loadCase();
  } catch (error) {
    setStatus("draftStatus", error.message);
    toast(error.message, "error");
  }
}

function renderDraft(d) {
  draftOut.replaceChildren();

  const checks = el("div", undefined, "card");
  const checksHead = el("div", undefined, "card__head");
  const checksTitle = el("div");
  checksTitle.append(el("h2", "Citation check", "card__title"),
    el("p", "Every factual sentence was compared with the passage it cites before the draft was shown.", "card__sub"));
  checksHead.append(checksTitle);
  const checksBody = el("div", undefined, "card__body");
  checksBody.append(validationChecks(d.validation));
  checks.append(checksHead, checksBody);
  draftOut.append(checks);

  const notes = [...(d.notes || [])];
  if (d.source === "backup_template") notes.unshift("Gemini was unavailable, so this draft was assembled from the verified facts only.");
  if (notes.length) {
    const n = el("div", undefined, "notice notice--warn");
    const text = el("div");
    notes.forEach((t) => text.append(el("p", t)));
    n.append(icon("alertTriangle"), text);
    draftOut.append(n);
  }

  const paperWrap = draftPaper(d);
  const docCard = el("div", undefined, "card draft-doc");
  const head = el("div", undefined, "card__head");
  const titles = el("div");
  titles.append(el("h2", d.label || d.title, "card__title"));
  const meta = [`Generated ${formatTime(d.generated_at)} from ${d.doc_ids.join(", ")}`];
  if (d.readiness) meta.push(`${d.readiness.required_found} of ${d.readiness.required_total} required items found`);
  titles.append(el("p", meta.join(". ") + ".", "card__sub"));
  head.append(titles, draftToolbar(d, paperWrap));
  const body = el("div", undefined, "card__body");
  body.append(paperWrap);
  docCard.append(head, body);
  draftOut.append(docCard);

  if (d.legal_authorities && d.legal_authorities.length) {
    const card = el("div", undefined, "card");
    const head = el("div", undefined, "card__head");
    const title = el("div");
    title.append(el("h2", "Approved legal authorities", "card__title"),
      el("p", "Provided separately for lawyer review; not automatically treated as case evidence.", "card__sub"));
    head.append(title);
    const body = el("div", undefined, "card__body");
    d.legal_authorities.forEach((source) => {
      const item = el("div", undefined, "legal-authority");
      const link = el("a", `${source.title}${source.provision ? ` — ${source.provision}` : ""}`);
      link.href = source.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.append(link, el("p", source.excerpt, "small muted"));
      body.append(item);
    });
    card.append(head, body);
    draftOut.append(card);
  }

  if (d.removed && d.removed.length) {
    const box = el("details", undefined, "disclosure");
    box.append(el("summary", `${plural(d.removed.length, "statement")} removed by the citation check`));
    const list = el("div", undefined, "disclosure__body");
    d.removed.forEach((r) => {
      const item = el("div", undefined, "removed-item");
      item.append(el("s", r.original_text), el("p", `${r.section ? `${r.section}: ` : ""}${r.reason}`, "removed-item__why"));
      list.append(item);
    });
    box.append(list);
    draftOut.append(box);
  }
}

function refreshDraft(store) {
  const saved = ((store.outputs || {}).drafts || {})[draftKind.value];
  if (saved) {
    renderDraft(saved);
    setStatus("draftStatus", "");
    return;
  }
  draftOut.replaceChildren();
  if (store.documents.length) {
    const card = el("div", undefined, "card");
    card.append(emptyState("edit", "No draft of this type yet", "Choose a filing type and generate a draft. Running the readiness check first shows what will be marked as missing."));
    draftOut.append(card);
    setStatus("draftStatus", "");
  } else {
    setStatus("draftStatus", "Upload documents before drafting.");
  }
}

async function generateDraft() {
  setBusy(draftBtn, true);
  setStatus("draftStatus", "Writing the draft and checking every citation. This usually takes 30 to 60 seconds.");
  try {
    const data = await postJobJSON("/draft", { draft_type: draftKind.value, instructions: draftInstructions.value });
    renderDraft(data);
    setStatus("draftStatus", data.saved ? "" : "The documents changed while drafting. Generate the draft again.");
    toast("Draft ready.", "success");
    logActivity("Draft generated", `${data.label}: ${plural(data.validation.verified + data.validation.repaired, "verified statement")}.`, "success");
    await loadCase();
  } catch (err) {
    toast(`Drafting failed: ${err.message}`, "error", 7000);
    setStatus("draftStatus", err.message);
  } finally {
    setBusy(draftBtn, false);
  }
}

draftBtn.addEventListener("click", generateDraft);
draftKind.addEventListener("change", () => refreshDraft({ documents: APP_STATE.documents, outputs: APP_STATE.outputs }));
document.addEventListener("case-changed", (e) => refreshDraft(e.detail.store));
