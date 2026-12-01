# Net.ai Knowledge Base (`/knowledge`)

Place your Computer Networks (NES 312) course materials here before running `ingest.py`:

## Recommended Textbooks & Files
1. **Kurose & Ross** — *Computer Networking: A Top-Down Approach* (PDF)
2. **Andrew S. Tanenbaum & David J. Wetherall** — *Computer Networks* (PDF)
3. Lecture slides (`.pdf`, `.txt`, `.md`)
4. Selected IETF RFCs (e.g., `rfc791.txt` for IP, `rfc793.txt` / `rfc9293.txt` for TCP, `rfc768.txt` for UDP, `rfc1035.txt` for DNS)

## Supported File Extensions
- `.pdf` (extracted page-by-page with page number citations)
- `.txt` and `.md` (RFCs, lecture notes, lab handouts)

## Indexing Instructions
From the `backend/` directory:
```bash
python ingest.py
```
This chunks documents into overlapping segments, computes embeddings via the Gemini Embedding API, and stores them locally in ChromaDB (`backend/chroma_db/`).

A concise starter reference (`nes312_quick_notes.md`) is included in this folder so the RAG pipeline can be tested immediately even before you copy the full textbook PDFs.
