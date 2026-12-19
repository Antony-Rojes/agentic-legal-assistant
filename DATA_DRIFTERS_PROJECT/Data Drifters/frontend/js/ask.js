// ============================================================================
// Law Lens - case assistant (grounded multi-turn Q&A)
// Each answer can have up to three parts:
//   1. From the case record     : validated sentences with [n] citations
//   2. General legal context    : model knowledge and optional web lookup, kept separate
//   3. Reply                    : conversational text (greetings, what the assistant can do)
// The right-hand pane lists the passages cited by the selected answer.
// ============================================================================

const chatLog = document.getElementById("chatLog");
const askInput = document.getElementById("askInput");
const askBtn = document.getElementById("askBtn");
const clearChatBtn = document.getElementById("clearChatBtn");
const chatSourcesPane = document.getElementById("chatSourcesPane");

const SUGGESTED_QUESTIONS = [
  "Summarise the key facts of this case.",
  "Who are the parties, and how are they related?",
  "What details are still missing for a bail application?",
  "Are there any contradictions between the documents?",
  "What do the sections of law in this case deal with?",
];

let chatHistory = [];
let chatCaseId = null;
let selectedAnswer = null;
let asking = false;

function scrollChat() {
  chatLog.scrollTop = chatLog.scrollHeight;
}

function questionChips(questions) {
  const chips = el("div", undefined, "chips");
  questions.forEach((q) => {
    const b = el("button", q, "chip");
    b.type = "button";
    b.addEventListener("click", () => ask(q));
    chips.append(b);
  });
  return chips;
}

function renderSourcesPane(refs) {
  chatSourcesPane.replaceChildren();
  if (!refs || !refs.length) {
    chatSourcesPane.append(el("p", selectedAnswer
      ? "This answer did not cite any passage."
      : "Passages cited in an answer appear here.", "muted small"));
    return;
  }
  refs.forEach((c, idx) => {
    const item = el("div", undefined, "source-card");
    const head = el("div", undefined, "source-card__head");
    head.append(el("span", `[${idx + 1}]`, "source-card__n"), cidButton(c.chunk_id, c.quote));
    item.append(head, el("p", c.quote, "quote"));
    chatSourcesPane.append(item);
  });
}

function selectAnswer(msg, refs) {
  chatLog.querySelectorAll(".msg--bot.is-selected").forEach((m) => m.classList.remove("is-selected"));
  msg.classList.add("is-selected");
  selectedAnswer = msg;
  renderSourcesPane(refs);
}

function clearChat() {
  chatHistory = [];
  selectedAnswer = null;
  const welcome = el("div", undefined, "welcome");
  welcome.append(
    icon("message", 28),
    el("h3", "Ask about this case", "welcome__title"),
    el("p", "Facts about the case come only from your documents, each with a citation you can open. General legal context is added separately when it helps."),
    questionChips(SUGGESTED_QUESTIONS)
  );
  chatLog.replaceChildren(welcome);
  renderSourcesPane([]);
}

function addUserMessage(question) {
  const msg = el("div", undefined, "msg msg--user");
  const who = el("span", undefined, "msg__who");
  who.append(icon("user", 14), el("span", "You"));
  msg.append(who, el("div", question, "msg__body"));
  chatLog.append(msg);
}

function botShell(extraClass) {
  const msg = el("div", undefined, `msg msg--bot ${extraClass || ""}`.trim());
  const who = el("span", undefined, "msg__who");
  who.append(icon("scale", 14), el("span", "Law Lens"));
  const card = el("div", undefined, "msg__card");
  msg.append(who, card);
  return { msg, card };
}

function sectionLabel(iconName, text) {
  const label = el("div", undefined, "msg__label");
  label.append(icon(iconName, 14), el("span", text));
  return label;
}

function legalContextSection(ctx) {
  const points = (ctx && ctx.points) || [];
  const web = ctx && ctx.web;
  const authorities = (ctx && ctx.authorities) || [];
  if (!points.length && !web && !authorities.length) return null;
  const section = el("div", undefined, "msg__section legal");
  section.append(sectionLabel("book", "General legal context"));
  if (points.length) {
    const ul = el("ul");
    points.forEach((p) => ul.append(el("li", p)));
    section.append(ul);
  }
  if (web) {
    const box = el("div", undefined, "legal__web");
    const label = sectionLabel("globe", "From a web search");
    box.append(label, el("p", web.summary));
    if (web.sources && web.sources.length) {
      const links = el("div", undefined, "legal__links");
      web.sources.forEach((s) => {
        const a = el("a", s.title || s.url);
        a.href = s.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        links.append(a);
      });
      box.append(links);
    }
    section.append(box);
  }
  if (authorities.length) {
    const box = el("div", undefined, "legal__web");
    box.append(sectionLabel("shieldCheck", "Approved legal authorities"));
    authorities.forEach((source) => {
      const item = el("div", undefined, "legal-authority");
      const link = el("a", `${source.title}${source.provision ? ` — ${source.provision}` : ""}`);
      link.href = source.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.append(link, el("p", source.excerpt, "small muted"));
      box.append(item);
    });
    section.append(box);
  }
  section.append(el("p", "Not taken from your documents. Check the current law before relying on it.", "legal__note"));
  return section;
}

function footerSection(data) {
  const v = data.validation;
  const verified = v.verified + v.repaired;
  const foot = el("div", undefined, "msg__foot");
  const parts = [];
  if (verified) parts.push(`${plural(verified, "statement")} verified against the record`);
  if (data.source === "extractive_backup") parts.push("quoted directly from the documents because Gemini was unavailable");
  if (!parts.length && !(data.supports || []).length) return null;

  if (parts.length) {
    foot.append(icon("shieldCheck", 14), el("span", parts.join(", ") + "."));
  }
  const supports = el("div", undefined, "supports");
  (data.supports || []).forEach((s) => {
    const chip = el("span", s.label, "support");
    chip.append(el("span", s.detail));
    supports.append(chip);
  });
  if (supports.childElementCount) foot.append(supports);

  if (data.removed && data.removed.length) {
    const details = el("details");
    details.append(el("summary", `${plural(data.removed.length, "statement")} removed by the citation check`));
    data.removed.forEach((r) => {
      const item = el("div", undefined, "removed-item");
      item.append(el("s", r.original_text), el("p", r.reason, "removed-item__why"));
      details.append(item);
    });
    details.addEventListener("click", (e) => e.stopPropagation());
    foot.append(details);
  }
  return foot;
}

function addAnswer(data) {
  const { msg, card } = botShell();
  const refs = [];

  if (data.reply) {
    const section = el("div", undefined, "msg__section answer");
    section.append(el("p", data.reply));
    card.append(section);
  }

  if (data.sentences && data.sentences.length) {
    const section = el("div", undefined, "msg__section");
    section.append(sectionLabel("document", "From the case record"));
    const answer = el("div", undefined, "answer");
    answer.append(sentencesParagraph(data.sentences, refs));
    section.append(answer);
    card.append(section);
  }

  const legal = legalContextSection(data.legal_context);
  if (legal) card.append(legal);

  const otherNotes = (data.notes || []).filter((n) => /unavailable/i.test(n));
  if (otherNotes.length) {
    const section = el("div", undefined, "msg__section");
    const n = el("div", undefined, "notice notice--warn");
    n.append(icon("alertTriangle"), el("span", otherNotes.join(" ")));
    section.append(n);
    card.append(section);
  }

  const foot = footerSection(data);
  if (foot) card.append(foot);

  if (data.follow_ups && data.follow_ups.length) {
    const follow = questionChips(data.follow_ups);
    follow.classList.add("msg__followups");
    msg.append(follow);
  }

  card.addEventListener("click", (e) => {
    if (!e.target.closest("button, a, summary")) selectAnswer(msg, refs);
  });
  chatLog.append(msg);
  selectAnswer(msg, refs);
  scrollChat();

  const pieces = [data.reply, ...(data.sentences || []).map((s) => s.text)].filter(Boolean);
  return pieces.join(" ");
}

async function ask(customQuestion) {
  const question = (customQuestion || askInput.value || "").trim();
  if (!question || asking) return;
  if (!APP_STATE.documents.length) {
    toast("Upload at least one document before asking questions.", "warn");
    return;
  }
  asking = true;
  const welcome = chatLog.querySelector(".welcome");
  if (welcome) welcome.remove();

  addUserMessage(question);
  askInput.value = "";
  setBusy(askBtn, true);
  setStatus("askStatus", "Searching the record...");

  const { msg: loading, card } = botShell("msg--loading");
  card.append(icon("refresh", 16), el("span", "Reading the relevant passages and checking citations..."));
  chatLog.append(loading);
  scrollChat();

  try {
    const data = await postJSON("/ask", { question, history: chatHistory });
    loading.remove();
    const answerText = addAnswer(data);
    chatHistory.push({ question, answer: answerText });
    logActivity("Question answered", question.length > 70 ? `${question.slice(0, 70)}...` : question, "info");
  } catch (err) {
    loading.remove();
    const { msg, card: errCard } = botShell("msg--error");
    errCard.append(el("p", `Could not answer: ${err.message}`));
    chatLog.append(msg);
    scrollChat();
  } finally {
    asking = false;
    setBusy(askBtn, false);
    setStatus("askStatus", "");
    askInput.focus();
  }
}

askBtn.addEventListener("click", () => ask());
askInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    ask();
  }
});
clearChatBtn.addEventListener("click", clearChat);

document.addEventListener("case-changed", (e) => {
  const id = e.detail && e.detail.caseId;
  if (id && id !== chatCaseId) {
    chatCaseId = id;
    clearChat();
  }
});

clearChat();
