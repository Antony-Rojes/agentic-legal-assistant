"""In-memory DOCX and PDF exports for validated, lawyer-reviewed drafts."""
from html import escape
from io import BytesIO

from docx import Document
from docx.shared import Pt
from weasyprint import HTML


def _content(result):
    sections, sources = [], []
    for section in result.get("sections", []):
        sentences = []
        for sentence in section.get("sentences", []):
            if (sentence.get("review") or {}).get("status") == "rejected":
                continue
            markers = ""
            for citation in sentence.get("citations") or []:
                sources.append(citation)
                markers += f"[{len(sources)}]"
            sentences.append((sentence.get("text") or "") + markers)
        if sentences:
            sections.append((section.get("heading") or "", sentences))
    return sections, sources


def draft_docx(result):
    document = Document()
    document.core_properties.title = result.get("title") or "Legal draft"
    style = document.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)
    document.add_heading((result.get("title") or "Legal draft").upper(), level=1)
    sections, sources = _content(result)
    for heading, sentences in sections:
        document.add_heading(heading.upper(), level=2)
        for sentence in sentences:
            document.add_paragraph(sentence)
    if sources:
        document.add_heading("SOURCES", level=2)
        for index, citation in enumerate(sources, 1):
            document.add_paragraph(f"[{index}] {citation['chunk_id']}: \"{citation['quote']}\"")
    authorities = result.get("legal_authorities") or []
    if authorities:
        document.add_heading("APPROVED LEGAL AUTHORITIES (SEPARATE FROM CASE EVIDENCE)", level=2)
        for source in authorities:
            document.add_paragraph(f"{source['title']} | {source.get('provision') or ''} | {source['source_url']}")
    output = BytesIO()
    document.save(output)
    output.seek(0)
    return output


def draft_pdf(result):
    sections, sources = _content(result)
    parts = ["<html><head><meta charset='utf-8'><style>",
             "body{font-family:'Times New Roman',serif;font-size:11pt;line-height:1.55;margin:22mm}h1{text-align:center;font-size:17pt}h2{font-size:12pt;margin-top:20px}p{margin:7px 0}sup{font-size:8pt}.sources{font-size:9pt}.authority{font-size:9pt}",
             "</style></head><body>"]
    parts.append(f"<h1>{escape((result.get('title') or 'Legal draft').upper())}</h1>")
    for heading, sentences in sections:
        parts.append(f"<h2>{escape(heading.upper())}</h2>")
        for sentence in sentences:
            parts.append(f"<p>{escape(sentence)}</p>")
    if sources:
        parts.append("<h2>SOURCES</h2>")
        for index, citation in enumerate(sources, 1):
            parts.append(f"<p class='sources'>[{index}] {escape(citation['chunk_id'])}: &quot;{escape(citation['quote'])}&quot;</p>")
    authorities = result.get("legal_authorities") or []
    if authorities:
        parts.append("<h2>APPROVED LEGAL AUTHORITIES (SEPARATE FROM CASE EVIDENCE)</h2>")
        for source in authorities:
            parts.append(f"<p class='authority'>{escape(source['title'])} | {escape(source.get('provision') or '')} | {escape(source['source_url'])}</p>")
    parts.append("</body></html>")
    output = BytesIO(HTML(string="".join(parts)).write_pdf())
    output.seek(0)
    return output
