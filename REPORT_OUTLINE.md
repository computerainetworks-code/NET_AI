# Final Project Report Outline — Net.ai (Cloud NES 312 Teaching Assistant)

## Chapter 1: Introduction & Problem Statement
1.1 Background on Computer Networks (NES 312) at JUST  
1.2 Limitations of Generic Chatbots (math hallucinations, homework cheating, no textbook citations)  
1.3 Project Objectives (Multi-User Cloud Architecture, Thin-Client Apps, 100% Free-Tier Stack)

## Chapter 2: Cloud System Architecture & Technology Stack
2.1 Stateless Cloud Architecture (`Flutter Thin Clients <-> Cloud Run Docker <-> Supabase + Gemini`)  
> `[Screenshot Placeholder 1: End-to-End Cloud Architecture Diagram]`

2.2 Why Stateless + Ephemeral Containers Matter for Auto-Scaling  
2.3 Persistent Cloud Layer: Supabase Postgres + `pgvector` + Auth + Storage  
2.4 Free-Tier Cost & Quota Engineering Analysis

## Chapter 3: Implementation Step-by-Step
3.1 **Pre-Built `pgvector` Knowledge Base (`ingest.py` & `001_init.sql`)**  
- Extracting Kurose & Ross and Tanenbaum PDFs with page numbers  
- Similarity search via `match_knowledge_chunks` RPC  

3.2 **Multi-User Auth, Rate Limiting & Gemini Quota Protection (`services/`)**  
- FastAPI proxy to Supabase Auth (no secrets in mobile/PC apps)  
- JWT verification, per-user rate limits, shared response cache, dual-model routing, and 429/503 exponential backoff  
> `[Screenshot Placeholder 2: Auth Screen (Sign In / Sign Up) on Android & Linux]`

3.3 **Socratic Agent & SSE Word-by-Word Streaming (`agent.py`)**  
- LangGraph `StateGraph`, Bilingual EN/AR prompt, Academic-Integrity Guardrail  
> `[Screenshot Placeholder 3: Streaming Chat with Academic-Integrity Guardrail & Source Chips]`

3.4 **Deterministic Networking Calculators & Cloud Diagrams (`tools/calculator.py`, `tools/diagram.py`)**  
- CIDR/VLSM, Delays, CRC, Internet Checksum, Dijkstra, Bellman-Ford, BDP  
- Ephemeral `/tmp` rendering -> Supabase Storage HTTPS URLs  
> `[Screenshot Placeholder 4: Rendered TCP 3-Way Handshake & Dijkstra Trace in Chat]`

3.5 **Structured Quizzes & Saved Student Scores (`tools/quiz.py`, `quiz_screen.dart`)**  
> `[Screenshot Placeholder 5: Quiz Screen with Wireshark Packet Snippet & Saved History]`

3.6 **Background Video Generation Jobs & Polling (`tools/video.py`, `videos_screen.dart`)**  
- `POST /video` (202 Accepted) -> bounded worker -> `/tmp` MP4 -> Supabase Storage -> `GET /video/{id}` polling  
> `[Screenshot Placeholder 6: Videos Screen showing Job Progress & MP4 Playback]`

3.7 **Voice Input/Output & Cross-Platform Builds (`speech_service.dart`, `DEPLOYMENT.md`)**  
> `[Screenshot Placeholder 7: Android Release APK & Linux Desktop Build Side by Side]`

## Chapter 4: Testing, Verification & Multi-User Benchmarks
4.1 Automated `pytest` Results (`test_backend.py`)  
4.2 Multi-User Isolation, Rate-Limit, Cache-Hit, and Cloud Run Verification (`TESTING.md`)

## Chapter 5: Conclusion & Future Work
5.1 Summary & Lessons Learned  
5.2 Future Enhancements (PCAP file upload, WebSocket real-time quiz battles)

## Appendix: Copyright-Free Educational Statement
Released under an open MIT-style copyright-free license (`LICENSE`) allowing any student or professor at JUST to use, modify, and distribute this project freely.
