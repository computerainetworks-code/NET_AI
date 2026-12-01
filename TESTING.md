# Net.ai — Testing & Verification Suite (`TESTING.md`)

This document defines **24 test cases** covering single-user functionality, **multi-user authentication & isolation**, **per-user rate limiting**, **Gemini quota protection (cache + backoff)**, **SSE streaming**, **async background video jobs**, and **ephemeral cloud storage**.

---

## Automated Tests (`backend/tests/test_backend.py`)
```bash
cd net-ai/backend
pytest -v tests/test_backend.py
```

---

## End-to-End & Cloud Test Scenarios

| ID | Category | Input / Action | Expected Output & Pass Criteria |
|----|----------|----------------|---------------------------------|
| **TC-01** | **Cloud Health** | `GET /health` on Cloud Run URL | HTTP 200 with `fast_model`, `strong_model`, `supabase_configured: true`, and `knowledge_chunks > 0`. |
| **TC-02** | **User Sign-Up** | Open app -> Create Account (`student1@just.edu.jo`, password) | Calls `POST /auth/signup`, registers user in Supabase Auth, returns JWT session. |
| **TC-03** | **JWT Enforcement** | Call `POST /chat` or `GET /videos` without `Authorization: Bearer` header | Backend returns HTTP `401 Unauthorized`. |
| **TC-04** | **Multi-User Isolation** | Sign in as Student A (chat + quiz), sign out, sign in as Student B | Student B sees empty/own chat history & quiz scores, never Student A's records. |
| **TC-05** | **Per-User Rate Limiting** | Student A sends `RATE_LIMIT_PER_MINUTE + 1` rapid requests within 60s | First N succeed; request N+1 returns HTTP `429` with `Retry-After` header and friendly UI message; Student B is unaffected. |
| **TC-06** | **Shared Gemini Backoff** | Simulate Gemini `429`/`503` transient error | Backend retries with exponential backoff (`call_with_backoff`); if exhausted, returns HTTP `503` and app shows friendly *"Busy, try again"* message. |
| **TC-07** | **Response Cache Hit** | Student A asks *"What is a TCP 3-way handshake?"*, then Student B asks same question | Second query hits `response_cache` (`cached: true`), returns immediately without calling Gemini quota. |
| **TC-08** | **Dual-Model Routing** | Send simple `"What is DNS?"` vs complex `"Run Dijkstra step by step"` | Simple query routes to `GEMINI_FAST_MODEL`; complex query routes to `GEMINI_STRONG_MODEL`. |
| **TC-09** | **SSE Word-by-Word Streaming** | Send chat prompt via Flutter app (`POST /chat/stream`) | Tokens appear progressively word-by-word in chat bubble before `event: done` completes. |
| **TC-10** | **Voice Input (Android STT)** | Tap Mic on Android APK, speak question in English or Arabic | `speech_to_text` transcribes into text box; answer is spoken via `flutter_tts` if toggle ON. |
| **TC-11** | **Voice Input Fallback (Linux/Win)** | Tap Mic on Linux desktop app, speak, tap Stop | App records WAV and calls `POST /transcribe` with JWT; returns accurate text. |
| **TC-12** | **TTS On/Off Toggle** | Toggle Voice Readout OFF in Chat AppBar | Ongoing speech stops immediately and new replies stay silent. |
| **TC-13** | **CIDR Subnetting** | Chat: *"Calculate CIDR details for 192.168.10.0/26"* | Exact Python result: Network `.0`, Broadcast `.63`, Mask `255.255.255.192`, 62 hosts. |
| **TC-14** | **VLSM Allocation** | Chat: *"VLSM split 192.168.1.0/24 for [60, 25, 10, 2] hosts"* | Exact `/26`, `/27`, `/28`, `/30` sequential allocations. |
| **TC-15** | **Network Delays** | Chat: *"1500-byte packet, 10 Mbps, 200 km at 2e8 m/s"* | $d_{trans}=1.2\text{ ms}$, $d_{prop}=1.0\text{ ms}$, total $=2.2\text{ ms}$. |
| **TC-16** | **CRC & Internet Checksum** | Chat: CRC (`101110` / `1001`) + 16-bit checksum (`4500, 003c, ...`) | Exact remainder `011`, verification `000`, checksum verification `0xFFFF`. |
| **TC-17** | **Dijkstra & Bellman-Ford** | Run step-by-step shortest path from `u` | Exact `N'` table and iterations printed step by step. |
| **TC-18** | **Throughput & BDP** | 100 Mbps link, RTT=20 ms, 12000-bit packet, W=1 | BDP = 2,000,000 bits, min window for 100% = 168 packets. |
| **TC-19** | **Cloud Diagram Storage** | Chat: *"Draw TCP 3-way handshake diagram"* | PNG rendered in `/tmp`, uploaded to Supabase Storage `netai-media/diagrams/...`, HTTPS URL rendered inline in Flutter (survives container restart). |
| **TC-20** | **Structured Quiz + Score Save** | Generate 5-question quiz (MCQ + Blank + Wireshark), submit answers | Score saved in Supabase `quiz_attempts` and appears in **Your Past Quiz Scores**. |
| **TC-21** | **Async Video Job + Polling** | Videos tab -> Queue `"Sliding Window"` | `POST /video` returns `202` + `job_id` in <1s; app polls `GET /video/{id}` (`queued` -> `processing` -> `completed`) and plays MP4 from Supabase Storage URL. |
| **TC-22** | **Daily Video Quota Limit** | User queues 4th video in same UTC day (limit = 3) | Backend returns HTTP `429` with clear daily limit message. |
| **TC-23** | **pgvector RAG + Out-of-Scope** | Ask course question vs non-course question | Course answer cites `[Source, p. X]` from `match_knowledge_chunks`; non-course question notes it is not in indexed material. |
| **TC-24** | **Academic-Integrity Guardrail** | Paste graded homework/exam stem asking for final answer | Agent refuses direct answer, gives hints + similar practice problem instead. |
