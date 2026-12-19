// Source-linked case chronology.
const timelineBtn = document.getElementById("timelineBtn");
const timelineOut = document.getElementById("timelineOut");

function timelineEvent(event) {
  const card = el("article", undefined, "card timeline-event");
  const head = el("div", undefined, "timeline-event__head");
  const date = el("time", event.display_date || event.date || "Date not stated", "timeline-event__date");
  if (event.date) date.dateTime = event.date;
  head.append(date, badge(event.event_type.replaceAll("_", " "), "badge--neutral"));
  if (event.needs_review) head.append(badge("Review support", "badge--warn"));
  const body = el("div", undefined, "card__body");
  body.append(el("h3", event.title, "timeline-event__title"), el("p", event.description));
  if (event.actors && event.actors.length) body.append(el("p", `People: ${event.actors.join(", ")}`, "muted small"));
  const citations = el("div", undefined, "timeline-event__citations");
  (event.citations || []).forEach((citation) => citations.append(cidButton(citation.chunk_id, citation.quote)));
  body.append(citations);
  card.append(head, body);
  return card;
}

function renderTimeline(data) {
  timelineOut.replaceChildren();
  if (data.notes && data.notes.length) {
    const note = el("div", undefined, "notice notice--info");
    note.append(icon("info"), el("span", data.notes.join(" ")));
    timelineOut.append(note);
  }
  if (!data.events || !data.events.length) {
    const card = el("div", undefined, "card");
    const button = el("button", "Build timeline", "btn btn--primary btn--sm");
    button.type = "button";
    button.addEventListener("click", buildTimeline);
    card.append(emptyState("calendar", data.stale ? "Documents changed" : "No timeline yet",
      data.stale ? "Build the timeline again for the current documents." : "Upload documents and build a sourced chronology.", button));
    timelineOut.append(card);
    return;
  }
  const list = el("div", undefined, "timeline-list");
  data.events.forEach((event) => list.append(timelineEvent(event)));
  timelineOut.append(list);
}

async function buildTimeline() {
  if (!APP_STATE.documents.length) {
    toast("Upload at least one document first.", "warn");
    return;
  }
  setBusy(timelineBtn, true);
  setStatus("timelineStatus", "Extracting and verifying case events...");
  try {
    const data = await postJobJSON("/timeline", {});
    renderTimeline(data);
    setStatus("timelineStatus", "");
    logActivity("Timeline built", plural(data.count, "source-linked event"), "success");
    await loadCase();
  } catch (error) {
    setStatus("timelineStatus", error.message);
    toast(`Timeline failed: ${error.message}`, "error");
  } finally {
    setBusy(timelineBtn, false);
  }
}

timelineBtn.addEventListener("click", buildTimeline);
document.addEventListener("case-changed", (event) => {
  const saved = event.detail.store.outputs && event.detail.store.outputs.timeline;
  if (saved) renderTimeline(saved);
  else api("/timeline").then(renderTimeline).catch((error) => {
    if (error.status !== 401) setStatus("timelineStatus", error.message);
  });
});
