# Approved legal corpus

Place JSON files here only when you have permission to use their contents. The application never scrapes a legal website implicitly.

A file contains either a list or `{ "sources": [...] }`. Each source has:

```json
{
  "source_key": "india-code-act-section-stable-id",
  "title": "Official title of the Act or judgment",
  "provision": "Section or paragraph identifier",
  "jurisdiction": "India",
  "text": "Retrieved legal text, preserved without generated additions",
  "source_url": "https://official-or-approved-source.example/...",
  "effective_from": "YYYY-MM-DD or null",
  "effective_to": "YYYY-MM-DD or null"
}
```

Import through Flask:

```powershell
flask --app app.py legal-import "legal_corpus/your_file.json"
```

`source_key` is the update identifier. Re-importing it replaces the text and updates the SHA-256 checksum and retrieval timestamp. Search results display the source URL and effective dates so a lawyer can verify currency and provenance. The example URL above is illustrative and is not a legal source.
