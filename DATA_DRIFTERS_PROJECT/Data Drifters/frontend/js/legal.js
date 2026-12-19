// Approved legal corpus search. Authorities are never displayed as case evidence.
const legalInput = document.getElementById("legalInput");
const legalSearchBtn = document.getElementById("legalSearchBtn");
const legalResults = document.getElementById("legalResults");

async function loadCorpusStatus() {
  try {
    const data = await api("/legal/status");
    const node = document.getElementById("corpusStatus");
    node.textContent = data.ready ? plural(data.sources, "approved source") : "Corpus not imported";
    node.className = `badge ${data.ready ? "badge--ok" : "badge--warn"}`;
  } catch (error) {
    if (error.status !== 401) setStatus("legalStatus", error.message);
  }
}

function authorityCard(source) {
  const card = el("article", undefined, "card legal-source");
  const head = el("div", undefined, "card__head");
  const titles = el("div");
  titles.append(el("h3", source.title, "card__title"), el("p", source.provision || "Provision not specified", "card__sub"));
  head.append(titles, badge(source.jurisdiction || "India", "badge--neutral"));
  const body = el("div", undefined, "card__body");
  body.append(el("p", source.excerpt || source.text, "legal-source__text"));
  const provenance = el("p", `Effective: ${source.effective_from || "not stated"}${source.effective_to ? ` to ${source.effective_to}` : ""} · SHA-256: ${source.checksum.slice(0, 12)}…`, "muted small");
  body.append(provenance);
  const actions = el("div", undefined, "row-actions");
  const link = el("a", "Open official source", "btn btn--ghost btn--sm");
  link.href = source.source_url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.prepend(icon("externalLink", 14));
  actions.append(link);
  if (!source.text) {
    const read = el("button", "Read retrieved text", "btn btn--secondary btn--sm");
    read.type = "button";
    read.addEventListener("click", async () => {
      setBusy(read, true);
      try {
        const full = await api(`/legal/sources/${encodeURIComponent(source.source_key)}`);
        body.replaceChild(el("p", full.text, "legal-source__text"), body.querySelector(".legal-source__text"));
        read.remove();
      } catch (error) {
        toast(error.message, "error");
      } finally {
        setBusy(read, false);
      }
    });
    actions.append(read);
  }
  body.append(actions);
  card.append(head, body);
  return card;
}

async function searchLegalSources() {
  const query = legalInput.value.trim();
  if (!query) {
    toast("Enter a statute, provision, or legal topic.", "warn");
    return;
  }
  setBusy(legalSearchBtn, true);
  setStatus("legalStatus", "Searching approved legal sources...");
  try {
    const data = await api(`/legal/search?query=${encodeURIComponent(query)}&k=10`);
    legalResults.replaceChildren();
    if (data.notes && data.notes.length) setStatus("legalStatus", data.notes.join(" "));
    else setStatus("legalStatus", data.results.length ? "" : "No matching approved sources found.");
    const list = el("div", undefined, "legal-results");
    data.results.forEach((source) => list.append(authorityCard(source)));
    legalResults.append(list);
  } catch (error) {
    setStatus("legalStatus", error.message);
  } finally {
    setBusy(legalSearchBtn, false);
  }
}

legalSearchBtn.addEventListener("click", searchLegalSources);
legalInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") searchLegalSources();
});
document.addEventListener("case-changed", loadCorpusStatus);
