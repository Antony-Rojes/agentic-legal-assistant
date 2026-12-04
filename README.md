# Agentic Legal Assistant

A citation-grounded legal document analysis and drafting platform. Upload case PDFs to generate missing-information and contradiction reports, draft bail applications, legal notices, or affidavits, and run multi-turn Q&A. **Every extracted fact carries a clickable citation (`chunk ID` + exact quote), and a deterministic Python validator strips any claim it cannot verify.**

---

## Core Design Principles

- **Code-Owned Grounding:** Source text and chunk IDs are assigned deterministically in Python—never by the LLM.
- **Strict Verification:** Gemini outputs structured JSON referencing chunk IDs and exact quotes; Python validates every quote, name, number, date, section, and Act against the source text.
- **Per-Document Fact Isolation:** Facts are tracked per uploaded document to enable reliable cross-document and intra-document contradiction detection.
- **Abstain Over Guess:** Unsupported fields or claims are replaced with `[information needed]` rather than hallucinated.
- **Zero External Legal Fabrication:** The system never cites statutes, sections, or judgments absent from the uploaded case files.

---

## Key Features

1. **PDF Ingestion & OCR Fallback:** Extracts native text via **PyMuPDF** and invokes **Gemini OCR** only on scanned pages; retains facts only when verbatim quotes match the source.
2. **Hybrid Retrieval Pipeline:** Combines **BM25** (`rank_bm25`) and **Gemini embeddings** via **Reciprocal Rank Fusion (RRF)** plus **Gemini reranking**, with automatic fallback to BM25 if the API is unavailable.
3. **Missing-Info & Confidence Report:** Surfaces found, blank, and missing case fields with confidence indicators prior to drafting.
4. **Contradiction Detection:** Identifies conflicting facts across and within documents using rule-based checks and verified LLM suggestions.
5. **Grounded Legal Drafting:** Generates **bail applications**, **legal notices**, and **affidavits** where every sentence is typed as `fact`, `template`, or `missing`.
6. **Deterministic Claim & Citation Validator:** Pure-Python audit verifying verbatim quotes and entity consistency (names, dates, numbers, sections, Acts).
7. **Grounded RAG Q&A:** Multi-turn conversational Q&A enforced by the same citation and claim validator.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python, Flask, `python-dotenv` |
| **AI & Retrieval** | Google Gemini (`google-genai`), `rank_bm25`, `chromadb`, NumPy |
| **Document Processing** | PyMuPDF (`pymupdf`), PyArrow |
| **Frontend** | HTML5, CSS3, Vanilla JavaScript |
| **Testing & Evaluation** | `unittest` / `pytest`, custom ablation & zero-fabrication evaluation suite |

---

## Getting Started

### 1. Clone the Repository
```bash
git clone https://github.com/<your-username>/Data-Drifters.git
cd Data-Drifters
```

### 2. Create Virtual Environment & Install Dependencies
**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure Environment Variables
```powershell
copy .env.example .env
```
Open `.env` and add your Gemini API key.

### 4. Run the Application
```bash
python app.py
```
Open the dashboard in your browser and follow the workflow:
1. **Upload** one or more PDFs belonging to the same case.
2. **Analyze Case** to review found/missing fields and detected contradictions.
3. **Generate Draft** (`Bail Application`, `Legal Notice`, or `Affidavit`) — click any `[n]` citation to highlight the exact source passage, then download or print.
4. **Ask Questions** in the grounded Q&A panel with inline citations.
5. **New Case** archives the current session to `data/archive/` and resets the workspace.

---

## Evaluation & Testing

Run the evaluation suite (compares baseline vs. full pipeline and retrieval ablations; exits with a non-zero code if `ours_full` produces any fabrication):

```bash
# Generate held-out sample PDFs (if needed)
python eval/make_sample_case.py

# Run evaluation on held-out or dev splits
python eval/run_eval.py --split heldout
python eval/run_eval.py --split dev

# Rate-limited mode for free-tier API quotas
python eval/run_eval.py --skip-drafts --pause 4
```

Outputs are written to `eval/results/results.md`, `eval/results/results.json`, and `eval/results/usefulness_sheet.csv`.  
To evaluate on custom unseen cases, place PDFs in `eval/heldout/<case_name>/` and register the case in `eval/queries.json`.

Run unit tests:
```bash
python -m unittest discover -s tests
```

---

## Project Structure

```text
├── app.py                     # Flask server & REST endpoints (/upload, /analyze, /draft, /ask, etc.)
├── backend/
│   ├── config.py              # Paths, limits, and model settings (.env)
│   ├── storage.py             # Thread-safe atomic store.json persistence & case archiving
│   ├── gemini_client.py       # Gemini API client with retry/backoff, fallback model & embeddings
│   ├── extractor.py           # PDF -> code-assigned chunks -> verified fact extraction
│   ├── analyzer.py            # Missing-info report, confidence scoring & contradiction detection
│   ├── retrieval.py           # BM25 + embeddings + RRF + reranker (4 ablation modes)
│   ├── validator.py           # Pure-Python citation & claim validator
│   ├── drafter.py             # Grounded legal drafting & backup template mode
│   ├── qa.py                  # Multi-turn grounded RAG Q&A
│   ├── critic.py              # Claim critique and verification helpers
│   ├── local_pipeline.py      # Local/offline pipeline & classifier support
│   ├── local_rag.py           # Local vector/RAG retrieval helpers
│   └── prompts.py             # Prompt templates
├── frontend/                  # Dashboard UI (index.html, css/style.css, js/)
├── eval/                      # Evaluation scripts, queries, held-out cases & results
├── tests/                     # Validator, RAG, and critic unit tests
├── docs/                      # Architecture writeup & demo checklist
├── requirements.txt
└── .env.example
```
