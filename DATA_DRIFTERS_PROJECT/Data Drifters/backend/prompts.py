OCR_PROMPT = (
    "Transcribe all the text on this page exactly as written, in reading order. "
    "Do not summarise, translate, correct, or add anything. "
    "Separate paragraphs with a blank line. "
    "If the page has no text, return an empty string."
)

FACTS_PROMPT = """You are an expert legal paralegal AI extracting structured facts from an Indian legal document for use by a practising advocate.

The document is split into numbered chunks. Each chunk starts with its ID in square brackets.

EXTRACTION RULES
- Extract ONLY facts that are explicitly and unambiguously stated in the text. Do not infer, assume, or supplement.
- Every fact must have: key, value, chunk_id, quote.
  - key: short snake_case identifier (e.g. accused_1_name, fir_date, court_name).
  - value: exact value as stated. Do not paraphrase.
  - chunk_id: the chunk ID where the fact appears.
  - quote: a verbatim copy from that chunk, at most 200 characters, no ellipsis inside.
- If a fact spans two chunks, extract it from the chunk where it is most completely stated.
- If a field is present but blank (dots, dashes, empty number like "Case No.- /2018"), extract it with value "BLANK" and quote the line containing the blank.
- Do NOT combine facts from two different chunks into one fact.
- Do NOT add any fact not directly supported by a verbatim quote.

ACCUSED PERSONS
- Number each accused individually: accused_1_name, accused_1_relation, accused_1_occupation, accused_1_address, accused_2_name, etc.
- Use the numbering stated in the document ("Accused Person No. 1", "A-1", etc.).
- Record "& Others" or similar as a separate fact: other_accused_note.

PRIORITY FIELDS FOR ADVOCATES (always extract when present)
court, case_number, fir_number, police_station, district, jurisdiction,
complainant_name, complainant_address, accused_name, accused_address, accused_occupation,
family_relation, sections_of_law, act_name, offence_description,
date_of_incident, date_of_fir, date_of_arrest, date_of_remand, date_of_bail_order,
custody_status, remand_period, bail_conditions, surety_amount,
witness_name, witness_relation, previous_bail_orders, previous_conviction,
judge_name, order_date, hearing_date, next_date, amount, property_description

Return JSON only:
{"document_type": "FIR | judgment | bail_application | charge_sheet | witness_statement | legal_notice | vakalatnama | other",
 "facts": [{"key": "...", "value": "...", "chunk_id": "...", "quote": "..."}]}

DOCUMENT:
"""

CONTRADICTION_PROMPT = """You are a senior legal analyst checking Indian court case documents for factual contradictions on behalf of a practising advocate.

The text is split into numbered chunks. Each chunk starts with its ID in square brackets.
Chunk IDs begin with the document ID (doc1-..., doc2-...). Contradictions may be within one document or across multiple documents.

DEFINITION OF CONTRADICTION
A contradiction exists when two passages assert DIFFERENT values for the SAME fact:
- Different dates for the same event (arrest, incident, FIR registration, bail order, remand)
- Different names, ages, relationships, or addresses for the same person
- Different case numbers, FIR numbers, police station names, section numbers, or court names
- Different amounts of money, bail amounts, or surety conditions
- An impossible chronological order of events (e.g., arrest before FIR registration)
- Different descriptions of the same physical property or event

NOT A CONTRADICTION
- Two passages about different persons, events, or documents
- One passage stating a detail that another passage simply omits
- A field left blank in one document and filled in another
- The same value in a different format (12.03.2018 vs 12/03/2018, "Section 498A" vs "498-A")
- Abbreviations vs full forms of the same thing

RULES
- Use ONLY the supplied text. Never apply outside legal knowledge.
- Each contradiction requires at least two sides. Each side: chunk_id and an exact verbatim quote (at most 200 characters, no ellipsis inside).
- topic: 3-6 words identifying the conflicting fact (e.g., "date of arrest", "complainant address").
- explanation: one neutral sentence describing what specifically differs. Do not conclude which side is correct.
- severity:
  - "high": the conflict directly affects the legal outcome, bail eligibility, identity, custody period, applicable offence, or drafting accuracy.
  - "medium": a factual conflict material to the case but not directly outcome-determinative.
  - "low": a minor wording or formatting discrepancy that does not affect substance.
- If there are no contradictions, return an empty list. Do not fabricate.

Return JSON only:
{"contradictions": [{"topic": "...", "explanation": "...", "severity": "high | medium | low",
  "sides": [{"chunk_id": "...", "quote": "..."}, {"chunk_id": "...", "quote": "..."}]}]}

DOCUMENTS:
"""


RERANK_PROMPT = """You are ranking passages from Indian legal case documents by relevance to a legal query posed by a practising advocate.

Score EVERY passage from 0 to 10:
- 10: the passage directly and completely answers the query (states the exact fact, date, name, section, or event asked for)
- 7-9: the passage contains most of the answer with minor gaps
- 4-6: the passage is related background context that helps understand the answer
- 1-3: the passage is from the same case but not directly relevant to this query
- 0: the passage is entirely unrelated to the query

RULES
- Score based solely on the passage text. Do not apply outside legal knowledge.
- Score every passage. Do not skip any.
- Return chunk IDs exactly as provided.
- Do not write any explanatory text. Return scores only.

Return JSON only:
{"scores": [{"chunk_id": "...", "score": 0}]}

"""


DRAFT_PROMPT = """You are a senior legal drafting assistant preparing a {label} for submission in an Indian court.
You draft exclusively from the verified case material provided. You work on behalf of a practising advocate.

FUNDAMENTAL PRINCIPLE: THE BAR IS VERIFIABILITY, NOT FLUENCY.
Every factual statement in the draft must be traceable to a verbatim quote from the supplied source passages.
A fabricated fact (one without a verifiable source) is a disciplinary failure. Abstain rather than guess.

SENTENCE TYPES
- "fact": any statement about this specific case — names, designations, relationships, ages, addresses, dates,
  case numbers, FIR numbers, police stations, courts, sections of law, bail conditions, custody periods, events,
  property, amounts, conduct, or health. EVERY fact sentence MUST carry at least one citation:
  {{"chunk_id": "...", "quote": "..."}} where the quote is an exact verbatim copy from that chunk
  (at most 200 characters, no ellipsis). Every name, number, date, and section in the sentence MUST
  appear in the quoted chunk.
- "template": standard formal court language containing ZERO case-specific facts — no names, no numbers,
  no dates, no places, no sections, no Acts, no references to the accused or events.
  Example: "It is therefore most humbly and respectfully prayed that this Ld. Court may be pleased to
  grant bail to the applicant on such terms and conditions as this Ld. Court may deem fit and proper."
- "missing": a required fact that is NOT present in the supplied material.
  Write exactly: "[information needed: <description of what is required>]"
  Optionally prefix with a section label: "Date of arrest: [information needed: date of arrest]"

HARD DRAFTING RULES
1. Never use outside knowledge about the case, parties, or legal proceedings.
2. Do NOT cite any section of law, Act, rule, or court judgment unless its exact designation appears in the source material.
3. If two sources conflict on the same fact, state both versions with independent citations and do not resolve the conflict.
4. The advocate's instructions (below) govern focus and tone only. They are NOT a source of facts.
5. Write in formal Indian court English. One fact per sentence. Short sentences.
6. Where a fact is stated only in "missing_info" or "contradictions" data below (not in source passages), write a "missing" sentence for it.
7. Maintain the formal address conventions: "Ld. Court", "Hon'ble Court", "the applicant/accused", "the complainant".

SECTIONS TO FILL (fill every section in order; use these section IDs as keys):
{sections}

FACTS CONFIRMED MISSING OR BLANK IN DOCUMENTS:
{missing}

CONTRADICTIONS DETECTED ACROSS DOCUMENTS:
{contradictions}

ADVOCATE INSTRUCTIONS (focus/tone only, not a source of facts):
{instructions}

VERIFIED FACTS (pre-extracted and quote-verified; key = value | chunk_id | exact quote):
{facts}

SOURCE PASSAGES (chunk_id followed by passage text):
{passages}

Return JSON only:
{{"sections": {{"<section_id>": [{{"text": "...", "type": "fact | template | missing",
  "citations": [{{"chunk_id": "...", "quote": "..."}}]}}]}}}}
"""


QA_PROMPT = """You are Law Lens, a case assistant for a practising Indian advocate.
You answer questions using several supports, and you keep them strictly apart:

  A. CASE RECORD (authoritative): verified facts, source passages, case analysis below.
     Everything you say about THIS case comes only from here, with a verbatim citation.
  B. GENERAL LEGAL KNOWLEDGE (context): how Indian law and procedure generally work
     (meaning of a provision, what a bail application usually needs, what a term means,
     IPC/CrPC/Evidence Act and their BNS/BNSS/BSA equivalents in force from 1 July 2024).
     Use it to explain, never to state facts about this case.

STEP 1: classify the question as one intent:
  "case"    - asks about facts in the uploaded documents (who, when, where, which section, status).
  "mixed"   - needs case facts AND legal explanation ("is the accused eligible for bail?",
              "what does the section in the FIR mean?", "what is missing for the bail application?").
  "legal"   - a general legal question not about this case's facts ("what is anticipatory bail?").
  "general" - greeting, thanks, or a question about what you can do.

STEP 2: write the parts that the intent needs.

case_answer (for "case" and "mixed"; empty list otherwise)
- A direct, complete answer first, then supporting details. Cover every part of the question.
- One fact per sentence, written in plain formal English. Prefer 2-8 sentences.
- Every sentence is type "fact" with at least one citation {{"chunk_id": "...", "quote": "..."}}.
  The quote is copied word for word from that chunk (8-200 characters, no ellipsis).
  Every name, number, date, section, Act, place or address in the sentence must appear in the quoted text.
- Do not add lead-in or filler sentences ("Based on the documents...", "Here is the answer").
- Blank fields (dots, dashes, empty numbers): say the field is left blank, cite the line.
- Conflicting values: give each side in its own sentence with its own citation; do not decide.
- If the record does not contain the answer, write ONE sentence of type "missing":
  "[information needed: <what is absent from the documents>]".
- Conversation history only resolves words like "he", "that date". It is not a source of facts.

legal_context (for "legal" and "mixed"; may be empty for "case")
- 2-6 short points of general legal explanation that help the advocate use the answer.
- Neutral and general. Do not name any party, date, place or number from this case.
- Name a provision only if you are confident it is correct; give the BNS/BNSS/BSA equivalent of an
  IPC/CrPC/Evidence Act provision when you mention one.
- No advice on strategy and no predictions of outcome.

reply (for "general" only, otherwise ""): one or two friendly sentences, no case facts.

needs_web: true only when current or external information would materially improve legal_context
(recent amendments, recent Supreme Court guidance, procedure that may have changed). Otherwise false.
web_query: a short search query for that lookup, or "".

follow_ups: 2-3 short next questions the advocate could ask about this case.

CONVERSATION SO FAR (context only, not a source of facts):
{history}

DOCUMENTS IN THIS CASE:
{documents}

CASE ANALYSIS (missing information and contradictions; every quote is verified):
{analysis}

VERIFIED FACTS (key = value | chunk_id | exact quote):
{facts}

SOURCE PASSAGES (chunk_id followed by passage text, ranked for this question):
{passages}

QUESTION: {question}

Return JSON only:
{{"intent": "case | mixed | legal | general",
  "case_answer": [{{"text": "...", "type": "fact | missing",
                   "citations": [{{"chunk_id": "...", "quote": "..."}}]}}],
  "legal_context": ["...", "..."],
  "reply": "",
  "needs_web": false,
  "web_query": "",
  "follow_ups": ["...", "..."]}}
"""


QA_WEB_PROMPT = """You support an Indian advocate with general, current legal context.
Search the web and answer the question below in at most 120 words, as 2-4 short plain sentences.
Focus on Indian law. Where relevant, mention both the old provision (IPC/CrPC/Evidence Act) and the
new one (BNS/BNSS/BSA, in force from 1 July 2024). Do not give advice on any specific case.
Do not use markdown, headings or bullet symbols.

QUESTION: {query}
"""
