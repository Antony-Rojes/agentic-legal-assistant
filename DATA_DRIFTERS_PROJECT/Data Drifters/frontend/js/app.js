// ============================================================================
// Law Lens - app shell
// Owns the case state, view switching, the overview page and the activity log.
// loadCase() is the single place that fetches the case; it announces the result
// with a "case-changed" event that every feature module listens to.
// ============================================================================

const APP_STATE = {
  currentView: "dashboard",
  caseId: null,
  caseName: null,
  cases: [],
  documents: [],
  outputs: {},
  draftTypes: [],
  activities: [],
};

const VIEW_TITLES = {
  dashboard: "Overview",
  documents: "Documents",
  verification: "Readiness check",
  timeline: "Case timeline",
  drafting: "Drafting",
  assistant: "Case assistant",
  research: "Passage search",
  legal: "Legal library",
};

// ---------- view router ----------
function switchView(viewName) {
  if (!VIEW_TITLES[viewName]) return;
  APP_STATE.currentView = viewName;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    const active = btn.dataset.view === viewName;
    btn.classList.toggle("active", active);
    if (active) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  });
  document.querySelectorAll(".content > .view").forEach((sec) => {
    sec.hidden = sec.id !== `view-${viewName}`;
  });
  document.getElementById("breadcrumbCurrent").textContent = VIEW_TITLES[viewName];
  window.scrollTo({ top: 0 });
  closeMobileNav();
}

// ---------- activity log ----------
function logActivity(title, desc, type = "info") {
  const time = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  APP_STATE.activities.unshift({ title, desc, type, time });
  APP_STATE.activities.length = Math.min(APP_STATE.activities.length, 25);
  renderActivityFeed();
}

function renderActivityFeed() {
  const list = document.getElementById("activityFeed");
  list.replaceChildren();
  if (!APP_STATE.activities.length) {
    const li = el("li");
    li.append(el("span"), el("span", "Nothing yet in this session.", "activity__desc"));
    list.append(li);
    return;
  }
  APP_STATE.activities.slice(0, 10).forEach((a) => {
    const li = el("li");
    li.append(
      el("span", undefined, `activity__dot activity__dot--${a.type}`),
      el("span", a.title, "activity__title"),
      el("span", a.time, "activity__time"),
      el("span", a.desc, "activity__desc")
    );
    list.append(li);
  });
}

// ---------- overview ----------
function chunkCount(doc) {
  return doc.chunk_count ?? (doc.chunks ? doc.chunks.length : 0);
}

function setText(id, value) {
  const node = document.getElementById(id);
  if (node) node.textContent = String(value);
}

function setStep(id, state, text) {
  const step = document.getElementById(id);
  step.classList.toggle("is-done", state === "done");
  step.classList.toggle("is-next", state === "next");
  step.querySelector("[data-state]").textContent = text;
}

function renderCaseSwitcher() {
  const select = document.getElementById("caseSwitcher");
  const options = (APP_STATE.cases || []).map((item) => {
    const option = el("option", `${item.name} (${item.document_count} docs)`);
    option.value = item.id;
    return option;
  });
  select.replaceChildren(...options);
  select.value = APP_STATE.caseId || "";
  select.title = APP_STATE.caseId || "Active case";
}

async function switchCase(caseId) {
  if (!caseId || caseId === APP_STATE.caseId) return;
  try {
    await postJSON(`/cases/${encodeURIComponent(caseId)}/activate`, {});
    await loadCase();
    switchView("dashboard");
    toast("Active case changed.", "success");
  } catch (err) {
    toast(`Could not switch case: ${err.message}`, "error");
    renderCaseSwitcher();
  }
}

function updateDashboard() {
  const docs = APP_STATE.documents;
  const out = APP_STATE.outputs || {};
  const mi = out.missing_info;
  const contra = out.contradictions;
  const drafts = Object.keys(out.drafts || {});

  setText("statDocsCount", docs.length);
  setText("statPagesCount", docs.reduce((n, d) => n + (d.page_count || 0), 0));
  setText("statChunksCount", docs.reduce((n, d) => n + chunkCount(d), 0));
  setText("statFactsCount", docs.reduce((n, d) => n + Object.keys(d.facts || {}).length, 0));
  setText("statContraCount", contra && contra.items ? contra.items.length : 0);

  const bar = document.getElementById("statReadinessBar");
  if (mi && mi.readiness) {
    setText("statReadinessPct", `${mi.readiness.percent}%`);
    bar.style.width = `${mi.readiness.percent}%`;
    bar.classList.toggle("is-good", mi.readiness.percent >= 70);
  } else {
    setText("statReadinessPct", "Not checked");
    bar.style.width = "0%";
  }

  const hasDocs = docs.length > 0;
  setStep("stepUpload", hasDocs ? "done" : "next", hasDocs ? `${plural(docs.length, "document")} uploaded` : "Start here");
  setStep("stepAudit", mi ? "done" : hasDocs ? "next" : "", mi ? `${mi.readiness.percent}% ready for ${mi.label.toLowerCase()}` : hasDocs ? "Next step" : "Needs documents");
  setStep("stepDraft", drafts.length ? "done" : mi ? "next" : "", drafts.length ? `${plural(drafts.length, "draft")} saved` : hasDocs ? "Available" : "Needs documents");
  setStep("stepAsk", "", hasDocs ? "Available any time" : "Needs documents");

  renderDashboardDocs();
}

function renderDashboardDocs() {
  const container = document.getElementById("dashCasesList");
  container.replaceChildren();
  if (!APP_STATE.documents.length) {
    const btn = el("button", "Upload documents", "btn btn--primary btn--sm");
    btn.type = "button";
    btn.addEventListener("click", () => switchView("documents"));
    container.append(emptyState("document", "No documents yet", "Upload the case PDFs to begin.", btn));
    return;
  }
  const wrap = el("div", undefined, "table-wrap");
  const table = el("table", undefined, "table table--compact");
  const head = el("tr");
  ["ID", "Document", "Type", "Pages", "Facts"].forEach((h) => head.append(el("th", h)));
  const thead = el("thead");
  thead.append(head);
  const tbody = el("tbody");
  APP_STATE.documents.forEach((doc) => {
    const row = el("tr");
    const id = el("td");
    id.append(el("span", doc.doc_id, "doc-id"));
    const name = el("td");
    name.append(el("span", doc.filename, "doc-name"));
    const type = el("td");
    type.append(el("span", doc.document_type || "other", "badge badge--neutral"));
    row.append(id, name, type, el("td", String(doc.page_count), "num"), el("td", String(Object.keys(doc.facts || {}).length), "num"));
    tbody.append(row);
  });
  table.append(thead, tbody);
  wrap.append(table);
  container.append(wrap);
}

// ---------- case state ----------
async function loadCase() {
  try {
    const store = await api("/case?full=1");
    const previousId = APP_STATE.caseId;
    APP_STATE.caseId = store.case_id;
    APP_STATE.caseName = store.case_name || store.case_id;
    APP_STATE.cases = store.cases || [];
    APP_STATE.documents = store.documents || [];
    APP_STATE.outputs = store.outputs || {};
    setText("topCaseChip", APP_STATE.caseName || "None");
    renderCaseSwitcher();
    setText("navDocCount", APP_STATE.documents.length);
    updateDashboard();
    document.dispatchEvent(new CustomEvent("case-changed", {
      detail: { caseId: store.case_id, store, isNewCase: previousId !== store.case_id },
    }));
    return store;
  } catch (err) {
    if (err.status !== 401) toast(`Could not load the case: ${err.message}`, "error", 6000);
    return null;
  }
}

async function loadDraftTypes() {
  try {
    APP_STATE.draftTypes = await api("/draft-types");
    ["draftType", "draftKind"].forEach((id) => {
      const select = document.getElementById(id);
      const current = select.value;
      select.replaceChildren(...APP_STATE.draftTypes.map((t) => {
        const opt = el("option", t.label);
        opt.value = t.id;
        return opt;
      }));
      if (APP_STATE.draftTypes.some((t) => t.id === current)) select.value = current;
    });
  } catch (err) {
    console.error("Could not load filing types:", err);
  }
}

async function resetCase() {
  if (!confirm("Create a new empty case? Your current case will remain available in the case switcher.")) return;
  const btn = document.getElementById("resetBtn");
  setBusy(btn, true);
  try {
    await postJSON("/reset");
    toast("New empty case created.", "success");
    logActivity("New case created", "Your previous case remains available in the case switcher.", "info");
    await loadCase();
    switchView("documents");
  } catch (err) {
    toast(`Could not start a new case: ${err.message}`, "error");
  } finally {
    setBusy(btn, false);
  }
}

// ---------- mobile navigation ----------
function openMobileNav() {
  document.getElementById("appSidebar").classList.add("is-open");
  document.getElementById("sidebarBackdrop").classList.add("is-active");
  document.body.classList.add("nav-locked");
}

function closeMobileNav() {
  document.getElementById("appSidebar").classList.remove("is-open");
  document.getElementById("sidebarBackdrop").classList.remove("is-active");
  document.body.classList.remove("nav-locked");
}

// ---------- wiring ----------
document.addEventListener("DOMContentLoaded", async () => {
  hydrateIcons();

  document.querySelectorAll(".nav-item").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));
  document.querySelectorAll("[data-goto]").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.goto)));

  document.getElementById("qaUpload").addEventListener("click", () => switchView("documents"));
  document.getElementById("qaAnalyze").addEventListener("click", () => {
    switchView("verification");
    const analyzeButton = document.getElementById("analyzeBtn");
    if (APP_STATE.documents.length && !analyzeButton.disabled) analyzeButton.click();
  });
  document.getElementById("qaDraft").addEventListener("click", () => switchView("drafting"));
  document.getElementById("qaChat").addEventListener("click", () => switchView("assistant"));
  document.getElementById("qaResearch").addEventListener("click", () => switchView("research"));

  document.getElementById("mobileMenuBtn").addEventListener("click", openMobileNav);
  document.getElementById("sidebarCloseBtn").addEventListener("click", closeMobileNav);
  document.getElementById("sidebarBackdrop").addEventListener("click", closeMobileNav);
  document.getElementById("resetBtn").addEventListener("click", resetCase);
  document.getElementById("caseSwitcher").addEventListener("change", (event) => switchCase(event.target.value));

  document.addEventListener("authenticated", openWorkspace);
  if (await initializeAuth()) await openWorkspace();
});

async function openWorkspace() {
  logActivity("Workspace opened", "Connected to your private case workspace.", "info");
  await loadDraftTypes();
  await loadCase();
}
