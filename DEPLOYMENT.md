# Net.ai Cloud Deployment Guide (`DEPLOYMENT.md`)

This guide walks through deploying the stateless **Net.ai** backend to **Google Cloud Run** (primary target) with **Supabase** (Postgres + `pgvector` + Auth + Storage), plus fallback instructions for **Hugging Face Spaces** and **Render**, and building installable Android APK & Linux/Windows apps.

---

## Step 1: Set Up Supabase (Free Tier)

1. Create a free project at https://supabase.com/dashboard.
2. Open **SQL Editor** -> paste and run the entire contents of `supabase/migrations/001_init.sql`.
   - This enables `vector` (`pgvector`), creates `knowledge_chunks`, `chat_messages`, `quiz_attempts`, `video_jobs`, `response_cache`, `rate_limit_events`, `match_knowledge_chunks()`, RLS policies, and the public `netai-media` Storage bucket.
3. From **Project Settings -> API** and **JWT Settings**, copy:
   - `SUPABASE_URL` (e.g., `https://xyzcompany.supabase.co`)
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY` (keep strictly secret!)
   - `SUPABASE_JWT_SECRET`

---

## Step 2: Pre-Build the Vector Index Once (From Your PC)

Instead of indexing inside the cloud container, pre-populate Supabase `pgvector` once:

```bash
cd net-ai/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and fill in GEMINI_API_KEY, SUPABASE_URL, SUPABASE_ANON_KEY,
# SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_JWT_SECRET.

# Place Kurose & Ross + Tanenbaum PDFs inside ../knowledge/
python ingest.py --reset
```

---

## Step 3: Deploy Backend to Google Cloud Run (Primary Target)

Install Google Cloud CLI (`gcloud`): https://cloud.google.com/sdk/docs/install

```bash
# 1. Authenticate & select your Google Cloud project
gcloud auth login
gcloud config set project YOUR_GCP_PROJECT_ID

# 2. Enable Cloud Run, Cloud Build, Artifact Registry & Secret Manager
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com

# 3. Store secrets securely in Secret Manager (NEVER commit secrets to git or Flutter)
printf '%s' "YOUR_GEMINI_API_KEY" | gcloud secrets create GEMINI_API_KEY --data-file=-
printf '%s' "YOUR_SUPABASE_SERVICE_ROLE_KEY" | gcloud secrets create SUPABASE_SERVICE_ROLE_KEY --data-file=-
printf '%s' "YOUR_SUPABASE_ANON_KEY" | gcloud secrets create SUPABASE_ANON_KEY --data-file=-
printf '%s' "YOUR_SUPABASE_JWT_SECRET" | gcloud secrets create SUPABASE_JWT_SECRET --data-file=-

# Grant Cloud Run service account access to secrets
PROJECT_NUM=$(gcloud projects describe YOUR_GCP_PROJECT_ID --format='value(projectNumber)')
gcloud projects add-iam-policy-binding YOUR_GCP_PROJECT_ID \
  --member="serviceAccount:${PROJECT_NUM}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

# 4. Build & deploy the stateless Docker container directly from backend/
cd net-ai/backend
gcloud run deploy net-ai-backend \
  --source . \
  --region europe-west1 \
  --platform managed \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --timeout 300 \
  --concurrency 20 \
  --min-instances 0 \
  --max-instances 5 \
  --set-env-vars "SUPABASE_URL=https://YOUR_PROJECT.supabase.co,SUPABASE_STORAGE_BUCKET=netai-media,GEMINI_FAST_MODEL=gemini-2.5-flash-lite,GEMINI_STRONG_MODEL=gemini-2.5-flash,RATE_LIMIT_PER_MINUTE=15,MAX_CONCURRENT_VIDEO_JOBS=2,MAX_VIDEOS_PER_USER_PER_DAY=3" \
  --set-secrets "GEMINI_API_KEY=GEMINI_API_KEY:latest,SUPABASE_SERVICE_ROLE_KEY=SUPABASE_SERVICE_ROLE_KEY:latest,SUPABASE_ANON_KEY=SUPABASE_ANON_KEY:latest,SUPABASE_JWT_SECRET=SUPABASE_JWT_SECRET:latest"
```

After deployment, note the printed service URL, e.g.:
`https://net-ai-backend-xxxxxxxxxx-ew.a.run.app`

Verify:
```bash
curl https://net-ai-backend-xxxxxxxxxx-ew.a.run.app/health
```

---

## Alternative Free Hosts (Fallbacks)

### Fallback A: Hugging Face Spaces (Docker Space — 16 GB RAM Free!)
1. Create a new Space at https://huggingface.co/spaces -> SDK: **Docker**.
2. Push `net-ai/backend/` contents to the Space repo.
3. In Space **Settings -> Variables and secrets**, set `PORT=7860`, `SUPABASE_URL`, `GEMINI_API_KEY`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`.
4. Use the Space URL `https://YOUR_USER-net-ai.hf.space` in the Flutter apps.

### Fallback B: Render (Free Web Service)
1. Create a **New Web Service** connected to your repo, Root Directory: `backend`, Environment: **Docker**.
2. Add the same environment variables in Render Dashboard -> **Environment**.
3. Note: Free Render instances spin down after 15 minutes of inactivity (first request takes ~30s).

---

## Step 4: Build Installable Client Apps (No Secrets Embedded!)

Replace `YOUR_CLOUD_RUN_URL` with your deployed HTTPS URL.

```bash
cd net-ai/frontend
flutter create --platforms=android,linux,windows --project-name net_ai .
flutter pub get

# 1. Build Release Android APK (distributable to students)
flutter build apk --release --dart-define=NETAI_SERVER_URL=https://YOUR_CLOUD_RUN_URL
# Output: build/app/outputs/flutter-apk/app-release.apk

# 2. Build Linux Desktop App
flutter build linux --release --dart-define=NETAI_SERVER_URL=https://YOUR_CLOUD_RUN_URL
# Output: build/linux/x64/release/bundle/net_ai

# 3. Build Windows Desktop App (run on Windows)
flutter build windows --release --dart-define=NETAI_SERVER_URL=https://YOUR_CLOUD_RUN_URL
# Output: build\windows\x64\runner\Release\net_ai.exe
```
