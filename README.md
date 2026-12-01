# Net.ai — Cloud-Based AI Teaching Assistant for Computer Networks (NES 312)

**Net.ai** is a multi-user, cloud-native Socratic Teaching Assistant for **Computer Networks (NES 312)** at **Jordan University of Science and Technology (JUST)**.

- **Thin-Client Apps (Android APK + Linux/Windows Desktop):** Built from a single **Flutter** codebase. Nothing runs locally except UI rendering, microphone STT capture, and TTS audio playback. No API keys or database secrets are stored in the apps.
- **Stateless Cloud Backend (Docker on Google Cloud Run):** FastAPI + LangGraph + Gemini dual-model routing (`fast` for normal chat, `strong` for complex reasoning/quizzes/video scripts) + SSE word-by-word streaming + response caching + exponential backoff on 429/503 + per-user rate limiting + async background MP4 video jobs.
- **Cloud Persistence (Supabase Free Tier):** Postgres + **`pgvector`** (pre-indexed Kurose & Ross / Tanenbaum embeddings), **Supabase Auth** (email/password + JWT), per-user chat history & quiz scores, and **Supabase Storage** (`netai-media` bucket) for rendered PNG diagrams and MP4 educational videos.

---

## 1. Project Folder Tree

```text
net-ai/
├── LICENSE
├── README.md
├── DEPLOYMENT.md
├── TESTING.md
├── REPORT_OUTLINE.md
├── PROPOSAL_SUMMARY.md
├── supabase/
│   └── migrations/
│       └── 001_init.sql            # Postgres + pgvector + RLS + Storage bucket
├── knowledge/
│   ├── README.md
│   └── nes312_quick_notes.md       # Place Kurose & Ross + Tanenbaum PDFs here
├── backend/
│   ├── Dockerfile                  # Slim stateless container (Cloud Run / HF / Render)
│   ├── .dockerignore
│   ├── .env.example
│   ├── requirements.txt
│   ├── config.py
│   ├── ingest.py                   # Pre-builds pgvector index in Supabase
│   ├── rag.py                      # pgvector similarity RPC retrieval
│   ├── agent.py                    # LangGraph Socratic agent + SSE + dual models
│   ├── main.py                     # FastAPI endpoints (Auth, SSE Chat, Quiz, Video jobs)
│   ├── services/
│   │   ├── __init__.py
│   │   ├── supabase_client.py      # DB client & Storage uploader
│   │   ├── auth.py                 # Supabase Auth proxy & JWT verification
│   │   └── quota.py                # Per-user rate limit, response cache, 429/503 backoff
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── calculator.py           # Exact CIDR/VLSM, delays, CRC, Dijkstra, Bellman-Ford, BDP
│   │   ├── diagram.py              # Graphviz/Pillow -> /tmp -> Supabase Storage PNG URL
│   │   ├── quiz.py                 # Structured JSON quiz generator
│   │   └── video.py                # Background job MP4 generator -> Supabase Storage
│   └── tests/
│       └── test_backend.py
└── frontend/
    ├── pubspec.yaml
    ├── analysis_options.yaml
    ├── android/app/src/main/AndroidManifest.xml
    └── lib/
        ├── main.dart
        ├── models/
        ├── providers/app_state.dart
        ├── services/
        │   ├── api_service.dart    # JWT Bearer, SSE stream, job polling
        │   ├── settings_service.dart
        │   └── speech_service.dart # STT + /transcribe fallback + TTS
        ├── screens/
        │   ├── auth_screen.dart    # Email/password Sign Up & Sign In
        │   ├── home_screen.dart
        │   ├── chat_screen.dart
        │   ├── quiz_screen.dart
        │   ├── videos_screen.dart  # Polls GET /video/{id} & streams MP4
        │   ├── settings_screen.dart
        │   └── about_screen.dart
        └── widgets/
```

---

## 2. Quick Start (Cloud Deployment + Installable Apps)

Follow [DEPLOYMENT.md](./DEPLOYMENT.md) for full step-by-step commands. Summary:

1. **Supabase:** Run [001_init.sql](./supabase/migrations/001_init.sql) in Supabase SQL Editor.
2. **Pre-Index Course Textbooks Once:**
   ```bash
   cd net-ai/backend
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env   # Fill GEMINI_API_KEY & SUPABASE_* env vars
   python ingest.py --reset
   ```
3. **Deploy Stateless Backend to Cloud Run:**
   ```bash
   gcloud run deploy net-ai-backend --source . --region europe-west1 --allow-unauthenticated
   ```
4. **Build Installable Android APK & Linux/Windows Desktop Apps:**
   ```bash
   cd net-ai/frontend
   flutter create --platforms=android,linux,windows --project-name net_ai .
   flutter pub get
   flutter build apk --release --dart-define=NETAI_SERVER_URL=https://YOUR_CLOUD_RUN_URL
   flutter build linux --release --dart-define=NETAI_SERVER_URL=https://YOUR_CLOUD_RUN_URL
   ```

---

## 3. Running Local Container & Unit Tests

```bash
# Run unit & resilience tests
cd net-ai/backend
pytest -v tests/test_backend.py

# Test Docker build locally
docker build -t net-ai-backend .
docker run --rm -p 8080:8080 --env-file .env net-ai-backend
```

---

## 4. Copyright-Free License

See [LICENSE](./LICENSE). Copyright-free MIT license for any student or professor at JUST.
