// ============================================================================
// Law Lens - documents: upload, duplicate detection, fact inspector
// ============================================================================

const fileInput = document.getElementById("fileInput");
const uploadBtn = document.getElementById("uploadBtn");
const dropzone = document.getElementById("dropzone");
const fileHint = document.getElementById("fileHint");
const docsEl = document.getElementById("docs");
const DEFAULT_FILE_HINT = fileHint.textContent;

function factsTable(doc) {
  const wrap = el("div", undefined, "table-wrap");
  const table = el("table", undefined, "table table--facts");
  const thead = el("thead");
  const head = el("tr");
  ["Fact", "Value", "Source"].forEach((h) => head.append(el("th", h)));
  thead.append(head);
  const tbody = el("tbody");
  Object.entries(doc.facts).forEach(([key, fact]) => {
    const row = el("tr");
    const k = el("td");
    k.append(el("code", key, "fact-key"));
    const src = el("td");
    src.append(cidButton(fact.chunk_id, fact.quote));
    row.append(k, el("td", fact.value), src);
    tbody.append(row);
  });
  table.append(thead, tbody);
  wrap.append(table);
  return wrap;
}

function factsPanel(doc) {
  const count = Object.keys(doc.facts || {}).length;
  const panel = el("div", undefined, "facts-panel");
  const head = el("div", undefined, "facts-panel__head");
  head.append(el("strong", `Verified facts in ${doc.filename}`), el("span", `${plural(count, "fact")}, each backed by an exact quote`, "muted"));
  panel.append(head);
  if (doc.extraction_error) {
    const n = el("div", undefined, "notice notice--warn");
    n.append(icon("alertTriangle"), el("span", `${doc.extraction_error}. The document can still be searched and cited. Upload it again later to extract facts.`));
    panel.append(n);
  }
  panel.append(count ? factsTable(doc) : el("p", "No structured facts were extracted from this document.", "muted small"));
  if (doc.unverified_facts && doc.unverified_facts.length) {
    const n = el("div", undefined, "notice notice--info");
    n.append(icon("info"), el("span", `Dropped ${plural(doc.unverified_facts.length, "proposed fact")} because the quote was not found in the text: ${doc.unverified_facts.join(", ")}`));
    panel.append(n);
  }
  return panel;
}

function renderDocs(documents) {
  docsEl.replaceChildren();
  if (!documents.length) {
    const btn = el("button", "Choose PDF files", "btn btn--primary btn--sm");
    btn.type = "button";
    btn.addEventListener("click", () => fileInput.click());
    docsEl.append(emptyState("document", "No documents in this case", "Upload FIRs, orders, affidavits or notices to start.", btn));
    return;
  }

  const wrap = el("div", undefined, "table-wrap");
  const table = el("table", undefined, "table table--docs");
  const thead = el("thead");
  const head = el("tr");
  ["ID", "Document", "Type", "Pages", "Passages", "Facts", ""].forEach((h) => head.append(el("th", h)));
  thead.append(head);
  const tbody = el("tbody");

  documents.forEach((doc) => {
    const factCount = Object.keys(doc.facts || {}).length;
    const row = el("tr");

    const id = el("td");
    id.append(el("span", doc.doc_id, "doc-id"));

    const name = el("td");
    const nameWrap = el("div", undefined, "doc-name");
    nameWrap.append(icon("document"), el("span", doc.filename));
    if (doc.ocr_pages && doc.ocr_pages.length) {
      const ocr = el("span", `OCR p. ${doc.ocr_pages.join(", ")}`, "badge badge--warn");
      ocr.title = "These pages were scanned images and were read by OCR";
      nameWrap.append(ocr);
    }
    if (doc.extraction_error) nameWrap.append(el("span", "Facts not extracted", "badge badge--bad"));
    name.append(nameWrap);

    const type = el("td");
    type.append(el("span", doc.document_type || "other", "badge badge--neutral"));

    const facts = el("td", undefined, "num");
    facts.append(el("span", String(factCount), factCount ? "badge badge--ok" : "badge badge--neutral"));

    const actions = el("td");
    const group = el("div", undefined, "row-actions");
    const pdf = el("a", "PDF", "btn btn--ghost btn--sm");
    pdf.href = `/pdf/${encodeURIComponent(doc.doc_id)}`;
    pdf.target = "_blank";
    pdf.rel = "noopener";
    pdf.prepend(icon("externalLink", 14));
    const toggle = el("button", "Show facts", "btn btn--secondary btn--sm");
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", "false");
    group.append(pdf, toggle);
    actions.append(group);

    row.append(id, name, type, el("td", String(doc.page_count), "num"), el("td", String(chunkCount(doc)), "num"), facts, actions);
    tbody.append(row);

    const factRow = el("tr", undefined, "facts-row");
    factRow.hidden = true;
    const cell = el("td");
    cell.colSpan = 7;
    cell.append(factsPanel(doc));
    factRow.append(cell);
    tbody.append(factRow);

    toggle.addEventListener("click", () => {
      factRow.hidden = !factRow.hidden;
      toggle.textContent = factRow.hidden ? "Show facts" : "Hide facts";
      toggle.setAttribute("aria-expanded", String(!factRow.hidden));
    });
  });

  table.append(thead, tbody);
  wrap.append(table);
  docsEl.append(wrap);
}

function updateFileHint() {
  const files = [...fileInput.files];
  if (!files.length) {
    fileHint.textContent = DEFAULT_FILE_HINT;
    uploadBtn.lastChild.textContent = "Upload and extract";
    return;
  }
  fileHint.textContent = `Selected: ${files.map((f) => f.name).join(", ")}`;
  uploadBtn.lastChild.textContent = `Upload ${plural(files.length, "file")}`;
}

async function uploadFiles(filesList) {
  const files = filesList || [...fileInput.files];
  if (!files.length) {
    fileInput.click();
    return;
  }
  setBusy(uploadBtn, true);
  dropzone.classList.add("is-uploading");

  let added = 0;
  for (const [i, file] of files.entries()) {
    setStatus("status", `Reading and extracting facts from ${file.name} (${i + 1} of ${files.length}). Larger or scanned files take longer.`);
    const form = new FormData();
    form.append("file", file);
    try {
      const data = await postJobJSON("/upload", form);
      if (data.duplicate) {
        toast(data.message, "warn");
      } else {
        added += 1;
        const doc = data.document;
        if (doc.extraction_error) {
          toast(`${file.name} added, but facts could not be extracted.`, "warn", 6000);
          logActivity("Document added without facts", `${file.name}: ${doc.extraction_error}`, "warn");
        } else {
          toast(`${file.name} added.`, "success");
          logActivity("Document uploaded", `${file.name}: ${plural(doc.chunk_count, "passage")}, ${plural(Object.keys(doc.facts).length, "verified fact")}.`, "success");
        }
      }
    } catch (err) {
      toast(`${file.name}: ${err.message}`, "error", 7000);
      setStatus("status", `${file.name}: ${err.message}`);
      logActivity("Upload failed", `${file.name}: ${err.message}`, "error");
      break;
    }
  }
  if (added) setStatus("status", `${plural(added, "document")} added to this case.`);

  fileInput.value = "";
  updateFileHint();
  setBusy(uploadBtn, false);
  dropzone.classList.remove("is-uploading");
  await loadCase();
}

dropzone.addEventListener("click", (e) => {
  if (e.target.closest("#uploadBtn")) return;
  fileInput.click();
});
dropzone.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target === dropzone) {
    e.preventDefault();
    fileInput.click();
  }
});
dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("is-dragover");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("is-dragover");
  const files = [...((e.dataTransfer && e.dataTransfer.files) || [])].filter((f) => /\.pdf$/i.test(f.name));
  if (files.length) uploadFiles(files);
  else toast("Only PDF files can be uploaded.", "warn");
});
fileInput.addEventListener("change", updateFileHint);
uploadBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  uploadFiles();
});

document.addEventListener("case-changed", (e) => renderDocs(e.detail.store.documents || []));
