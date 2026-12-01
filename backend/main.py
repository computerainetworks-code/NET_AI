"""Stateless cloud FastAPI backend for Net.ai (Cloud Run + Supabase)."""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent import run_chat_agent, stream_chat_agent
from config import configure_logging, settings
from rag import get_knowledge_chunk_count
from services.auth import (
    AuthenticatedUser,
    get_current_user,
    login_with_email,
    refresh_session,
    signup_with_email,
)
from services.quota import GeminiBusyError, call_with_backoff, enforce_rate_limit
from services.supabase_client import get_supabase_admin
from tools.quiz import QuizRequest, QuizResponse, generate_quiz_data
from tools.video import enqueue_video_job, get_video_job, list_user_videos, process_video_job

logger = logging.getLogger("net_ai.api")

app = FastAPI(
    title="Net.ai Cloud API",
    description="Stateless NES 312 Socratic AI Teaching Assistant (Cloud Run + Supabase)",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request / Response Schemas
# ---------------------------------------------------------------------------

class AuthCredentials(BaseModel):
    email: str = Field(..., min_length=4)
    password: str = Field(..., min_length=6)
    full_name: str = ""


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=4)


class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    history: list[HistoryTurn] = Field(default_factory=list)
    language: Optional[str] = "en"


class SourceCitation(BaseModel):
    source: str
    page: Any


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceCitation] = Field(default_factory=list)
    image_urls: list[str] = Field(default_factory=list)
    video_urls: list[str] = Field(default_factory=list)
    cached: bool = False
    model_used: str = ""


class QuizSubmitRequest(BaseModel):
    attempt_id: str
    answers: dict[str, str]
    score: int
    total_questions: int


class VideoRequest(BaseModel):
    topic: str = Field(..., min_length=2)
    language: Literal["en", "ar"] = "en"


# ---------------------------------------------------------------------------
# Exception Handlers
# ---------------------------------------------------------------------------

@app.exception_handler(GeminiBusyError)
async def gemini_busy_handler(request: Request, exc: GeminiBusyError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"Internal server error: {exc}"})


# ---------------------------------------------------------------------------
# Health & Auth Endpoints (Public)
# ---------------------------------------------------------------------------

@app.get("/health")
async def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "Net.ai Cloud API",
        "fast_model": settings.gemini_fast_model,
        "strong_model": settings.gemini_strong_model,
        "supabase_configured": settings.supabase_configured,
        "knowledge_chunks": get_knowledge_chunk_count(),
    }


@app.post("/auth/signup")
async def auth_signup(payload: AuthCredentials) -> dict[str, Any]:
    return await signup_with_email(payload.email, payload.password, payload.full_name)


@app.post("/auth/login")
async def auth_login(payload: AuthCredentials) -> dict[str, Any]:
    return await login_with_email(payload.email, payload.password)


@app.post("/auth/refresh")
async def auth_refresh(payload: RefreshRequest) -> dict[str, Any]:
    return await refresh_session(payload.refresh_token)


@app.get("/auth/me")
async def auth_me(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
    return {"user_id": user.user_id, "email": user.email}


# ---------------------------------------------------------------------------
# Helpers for Per-User Persistence
# ---------------------------------------------------------------------------

def _save_chat_turn(
    user_id: str,
    user_msg: str,
    reply: dict[str, Any],
) -> None:
    if not settings.supabase_configured:
        return
    try:
        sb = get_supabase_admin()
        sb.table("chat_messages").insert(
            [
                {"user_id": user_id, "role": "user", "content": user_msg},
                {
                    "user_id": user_id,
                    "role": "assistant",
                    "content": reply.get("answer", ""),
                    "sources_json": reply.get("sources", []),
                    "image_urls_json": reply.get("image_urls", []),
                    "video_urls_json": reply.get("video_urls", []),
                },
            ]
        ).execute()
    except Exception as exc:
        logger.warning("Failed to persist chat messages: %s", exc)


# ---------------------------------------------------------------------------
# Protected Chat, Streaming & Transcription Endpoints
# ---------------------------------------------------------------------------

@app.get("/chat/history")
async def get_chat_history(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, list[dict[str, Any]]]:
    if not settings.supabase_configured:
        return {"messages": []}
    sb = get_supabase_admin()
    res = (
        sb.table("chat_messages")
        .select("id, role, content, sources_json, image_urls_json, video_urls_json, created_at")
        .eq("user_id", user.user_id)
        .order("created_at", desc=False)
        .limit(100)
        .execute()
    )
    return {"messages": res.data or []}


@app.delete("/chat/history")
async def clear_chat_history(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
    if settings.supabase_configured:
        sb = get_supabase_admin()
        sb.table("chat_messages").delete().eq("user_id", user.user_id).execute()
    return {"status": "cleared"}


@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(
    payload: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ChatResponse:
    enforce_rate_limit(user.user_id, endpoint="chat")
    result = await asyncio.to_thread(
        run_chat_agent,
        payload.message,
        [t.model_dump() for t in payload.history],
        payload.language,
    )
    await asyncio.to_thread(_save_chat_turn, user.user_id, payload.message, result)
    return ChatResponse(**result)


@app.post("/chat/stream")
async def chat_stream_endpoint(
    payload: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> StreamingResponse:
    enforce_rate_limit(user.user_id, endpoint="chat_stream")

    async def event_generator():
        final_payload: dict[str, Any] | None = None
        try:
            async for evt in stream_chat_agent(
                user_message=payload.message,
                history=[t.model_dump() for t in payload.history],
                language_hint=payload.language,
            ):
                if evt["event"] == "done":
                    final_payload = evt["data"]
                yield f"event: {evt['event']}\ndata: {json.dumps(evt['data'], ensure_ascii=False)}\n\n"
            if final_payload:
                await asyncio.to_thread(_save_chat_turn, user.user_id, payload.message, final_payload)
        except GeminiBusyError as exc:
            yield f"event: error\ndata: {json.dumps({'status': 503, 'detail': str(exc)})}\n\n"
        except Exception as exc:
            logger.exception("SSE stream error")
            yield f"event: error\ndata: {json.dumps({'status': 500, 'detail': str(exc)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str = Form(default="auto"),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, str]:
    enforce_rate_limit(user.user_id, endpoint="transcribe")
    if not settings.gemini_api_key:
        raise HTTPException(status_code=400, detail="GEMINI_API_KEY is not configured on the server.")

    suffix = Path(file.filename or "audio.wav").suffix or ".wav"
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    import google.generativeai as genai

    genai.configure(api_key=settings.gemini_api_key)
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
        tf.write(audio_bytes)
        tmp_path = Path(tf.name)

    try:
        def _do_transcribe() -> str:
            uploaded = genai.upload_file(path=str(tmp_path), mime_type=file.content_type or "audio/wav")
            model = genai.GenerativeModel(settings.gemini_fast_model)
            prompt = (
                "Transcribe the spoken audio accurately in its original language (English or Arabic). "
                "Return only the transcribed text without commentary."
            )
            if language in ("en", "ar"):
                prompt += f" Expected language code: {language}."
            resp = model.generate_content([prompt, uploaded])
            return (resp.text or "").strip()

        text = await asyncio.to_thread(call_with_backoff, _do_transcribe)
        return {"text": text}
    finally:
        tmp_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Protected Quiz Endpoints (Per-User Scores)
# ---------------------------------------------------------------------------

@app.post("/quiz", response_model=QuizResponse)
async def quiz_endpoint(
    payload: QuizRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> QuizResponse:
    enforce_rate_limit(user.user_id, endpoint="quiz")
    quiz = await asyncio.to_thread(generate_quiz_data, payload)

    if settings.supabase_configured:
        sb = get_supabase_admin()
        inserted = (
            sb.table("quiz_attempts")
            .insert(
                {
                    "user_id": user.user_id,
                    "topic": quiz.topic,
                    "difficulty": quiz.difficulty,
                    "language": quiz.language,
                    "total_questions": len(quiz.questions),
                    "questions_json": [q.model_dump() for q in quiz.questions],
                }
            )
            .execute()
        )
        if inserted.data:
            quiz.attempt_id = str(inserted.data[0]["id"])
    return quiz


@app.post("/quiz/submit")
async def quiz_submit_endpoint(
    payload: QuizSubmitRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not settings.supabase_configured:
        return {"status": "ok", "score": payload.score, "total_questions": payload.total_questions}
    sb = get_supabase_admin()
    sb.table("quiz_attempts").update(
        {
            "score": payload.score,
            "answers_json": payload.answers,
        }
    ).eq("id", payload.attempt_id).eq("user_id", user.user_id).execute()
    return {"status": "saved", "score": payload.score, "total_questions": payload.total_questions}


@app.get("/quiz/history")
async def quiz_history_endpoint(
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, list[dict[str, Any]]]:
    if not settings.supabase_configured:
        return {"attempts": []}
    sb = get_supabase_admin()
    res = (
        sb.table("quiz_attempts")
        .select("id, topic, difficulty, language, total_questions, score, created_at")
        .eq("user_id", user.user_id)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    return {"attempts": res.data or []}


# ---------------------------------------------------------------------------
# Protected Async Video Job Endpoints
# ---------------------------------------------------------------------------

@app.post("/video", status_code=202)
async def create_video_job_endpoint(
    payload: VideoRequest,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    enforce_rate_limit(user.user_id, endpoint="video")
    job = await asyncio.to_thread(enqueue_video_job, user.user_id, payload.topic, payload.language)
    background_tasks.add_task(
        process_video_job,
        job["id"],
        user.user_id,
        payload.topic,
        payload.language,
    )
    return {
        "job_id": job["id"],
        "status": job["status"],
        "progress": job["progress"],
        "topic": job["topic"],
    }


@app.get("/video/{job_id}")
async def get_video_job_status(
    job_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    return await asyncio.to_thread(get_video_job, job_id, user.user_id)


@app.get("/videos")
async def list_videos_endpoint(
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, list[dict[str, Any]]]:
    return {"videos": await asyncio.to_thread(list_user_videos, user.user_id)}


if __name__ == "__main__":
    import uvicorn

    configure_logging()
    uvicorn.run("main:app", host=settings.host, port=settings.port, reload=False)
