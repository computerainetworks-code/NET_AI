# Project Proposal Summary — Net.ai (Cloud-Based NES 312 AI Teaching Assistant)

*(Ready to copy and email to the course professor)*

**Subject:** Project Proposal: Net.ai — Scalable Cloud AI Teaching Assistant for Computer Networks (NES 312)

Dear Dr. [Professor's Last Name],

I am proposing **Net.ai**, a multi-user, cloud-hosted AI teaching assistant built for **Computer Networks (NES 312)** at JUST. Students install lightweight mobile (Android APK) or desktop (Linux/Windows) apps that connect to a stateless containerized backend on Google Cloud Run backed by Supabase.

### 1. System Inputs & Outputs
- **Inputs:** Student text or **voice** questions (English & Arabic), user login credentials, course textbooks (*Kurose & Ross*, *Tanenbaum*) and RFCs pre-indexed into `pgvector`, and quiz/video generation parameters.
- **Outputs:** Streaming word-by-word Socratic guidance (SSE) with textbook/page citations, optional **Text-to-Speech** readout, exact Python-computed networking solutions (never LLM-guessed), cloud-hosted PNG diagrams, interactive quizzes with saved scores, and asynchronously generated MP4 micro-videos.

### 2. Mobile & PC Thin-Client Apps
- **Android Mobile App (`.apk`) & PC Desktop App (Linux / Windows):** Built from a single Flutter codebase. The client runs only the Material 3 UI, microphone capture, and TTS playback; zero AI models, vector stores, or API secrets reside on user devices.

### 3. Cloud Methods & Multi-User Protections
- **Stateless Auto-Scaling Backend:** Dockerized FastAPI + LangGraph deployed on Google Cloud Run (`0` local disk state; temporary files live strictly in `/tmp` before upload to Supabase Storage).
- **Multi-User Isolation:** Supabase Auth (email/password + JWT on every API route) isolates each student's chat history, quiz scores, and video jobs.
- **Gemini Quota Protection:** Dual-model routing (`gemini-2.5-flash-lite` for fast chat, `gemini-2.5-flash` for complex reasoning/quizzes/video scripts), shared Postgres response cache for repeated questions, per-user rate limiting (15 req/min), per-user daily video cap (3/day), and exponential backoff on HTTP 429/503.
- **Academic-Integrity Guardrail:** Refuses direct answers to pasted graded homework/exams and provides Socratic hints + a similar practice problem instead.

### 4. Free Services Used & Free-Tier Limits (Zero Cost Architecture)

| Service / Tool | Role | Tier | Free-Tier Limits & Notes |
|---|---|---|---|
| **Google Cloud Run** | Stateless FastAPI container hosting (auto-scales to many users) | **Free Tier** | 2 million requests/month, 360,000 GB-seconds RAM, 180,000 vCPU-seconds/month free |
| **Supabase** (Postgres + `pgvector` + Auth + Storage) | Vector index, user accounts/JWT, chat & quiz DB, diagram/MP4 storage | **Free Tier** | 500 MB database, 1 GB file storage, 50,000 monthly active users, 5 GB egress/month |
| **Google Gemini API** (AI Studio) | LLM (`gemini-2.5-flash-lite` / `flash`), audio STT fallback, embeddings | **Free Tier** | Generous RPM/TPM & daily RPD free quota; protected via caching, rate-limits & backoff |
| **Flutter** (Android, Linux, Windows) | Single codebase cross-platform thin-client apps | **Free / OSS** | 100% free & open-source |
| **LangGraph & LangChain** | Tool-calling agent orchestration & SSE streaming | **Free / OSS** | 100% free & open-source |
| **Graphviz + Pillow + FFmpeg + `edge-tts`/`gTTS`** | Diagram rendering, animated slides, free TTS voiceover, MP4 muxing | **Free / OSS** | Runs locally inside the Cloud Run container; ElevenLabs supported only as optional paid upgrade |
| **Hugging Face Spaces / Render** | Optional fallback container hosts | **Free Tier** | HF Spaces: 2 vCPU / 16 GB RAM free; Render: 750 free instance hours/month |

All project code will be released under an open, copyright-free MIT license for any JUST student or professor to use freely.

Best regards,  
[Your Name]  
[Student ID] — NES 312
