"""Stateless background-job educational video generator for Net.ai.

Workflow:
- POST /video creates a `video_jobs` row in Supabase (queued) and returns job_id immediately.
- A concurrency-bounded background worker generates the script (Gemini strong model + backoff),
  synthesizes TTS (edge-tts / gTTS / optional ElevenLabs), renders animated Pillow frames +
  FFmpeg MP4 in /tmp, uploads the MP4 to Supabase Storage (`netai-media`), and updates `video_jobs`.
- Clients poll GET /video/{job_id} until status == 'completed' and stream the MP4 URL.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

import httpx
from fastapi import HTTPException, status
from PIL import Image, ImageDraw, ImageFont
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from config import settings
from rag import retrieve_context
from services.quota import call_with_backoff
from services.supabase_client import get_supabase_admin, upload_file_to_storage

logger = logging.getLogger("net_ai.video")

# Bound concurrent video renders per container instance to protect RAM/CPU
_video_semaphore: asyncio.Semaphore | None = None


def _get_semaphore() -> asyncio.Semaphore:
    global _video_semaphore
    if _video_semaphore is None:
        _video_semaphore = asyncio.Semaphore(max(1, settings.max_concurrent_video_jobs))
    return _video_semaphore


class VideoScene(BaseModel):
    scene_index: int
    title: str
    narration: str = Field(..., description="Concise spoken narration for this scene (1-3 sentences).")
    visual_type: Literal["title_card", "packet_flow", "sliding_window", "routing_table", "summary"]
    visual_caption: str = Field(..., description="Short key equation or label shown on the slide.")
    bullet_points: list[str] = Field(default_factory=list)
    start_time_hint: str = "00:00"


class VideoScript(BaseModel):
    topic: str
    video_title: str
    language: Literal["en", "ar"] = "en"
    scenes: list[VideoScene]


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _wrap_text(text: str, max_chars: int = 58) -> list[str]:
    words = text.split()
    lines: list[str] = []
    curr = ""
    for w in words:
        if len(curr) + len(w) + 1 <= max_chars:
            curr = f"{curr} {w}".strip()
        else:
            if curr:
                lines.append(curr)
            curr = w
    if curr:
        lines.append(curr)
    return lines


def _ffmpeg_bin() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _ffprobe_bin() -> Optional[str]:
    return shutil.which("ffprobe")


def _synthesize_tts_sync(text: str, out_mp3: Path, language: str = "en") -> None:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)

    if settings.elevenlabs_api_key:
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}"
            headers = {"xi-api-key": settings.elevenlabs_api_key, "Content-Type": "application/json"}
            payload = {"text": text, "model_id": "eleven_multilingual_v2"}
            resp = httpx.post(url, headers=headers, json=payload, timeout=30.0)
            resp.raise_for_status()
            out_mp3.write_bytes(resp.content)
            return
        except Exception as exc:
            logger.warning("ElevenLabs failed, falling back to edge-tts: %s", exc)

    try:
        import edge_tts

        voice = "ar-SA-ZariyahNeural" if language == "ar" else "en-US-AndrewNeural"

        async def _run_edge() -> None:
            communicate = edge_tts.Communicate(text, voice=voice)
            await communicate.save(str(out_mp3))

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(lambda: asyncio.run(_run_edge())).result(timeout=45)
        else:
            asyncio.run(_run_edge())

        if out_mp3.exists() and out_mp3.stat().st_size > 0:
            return
    except Exception as exc:
        logger.warning("edge-tts failed, falling back to gTTS: %s", exc)

    try:
        from gtts import gTTS

        tts = gTTS(text=text, lang="ar" if language == "ar" else "en")
        tts.save(str(out_mp3))
        if out_mp3.exists() and out_mp3.stat().st_size > 0:
            return
    except Exception as exc:
        logger.warning("gTTS failed, generating silent fallback audio: %s", exc)

    approx_sec = max(3.0, len(text.split()) / 2.4)
    subprocess.run(
        [
            _ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            f"{approx_sec:.2f}",
            "-c:a",
            "libmp3lame",
            str(out_mp3),
        ],
        capture_output=True,
        check=True,
    )


def _get_audio_duration(audio_path: Path) -> float:
    ffprobe = _ffprobe_bin()
    if ffprobe:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            return max(2.5, float(proc.stdout.strip()))
        except ValueError:
            pass
    try:
        from moviepy import AudioFileClip

        with AudioFileClip(str(audio_path)) as clip:
            return max(2.5, float(clip.duration))
    except Exception:
        return 4.0


def _draw_scene_frame(
    scene: VideoScene,
    video_title: str,
    progress: float,
    width: int = 1280,
    height: int = 720,
) -> Image.Image:
    img = Image.new("RGB", (width, height), "#0F172A")
    draw = ImageDraw.Draw(img)
    font_h1 = _load_font(36, bold=True)
    font_h2 = _load_font(26, bold=True)
    font_body = _load_font(22, bold=False)
    font_small = _load_font(18, bold=False)

    draw.rectangle([0, 0, width, 86], fill="#1E293B")
    draw.text((40, 24), f"Net.ai  |  {video_title}", fill="#38BDF8", font=font_h2)
    draw.text((width - 210, 28), f"Scene {scene.scene_index}", fill="#94A3B8", font=font_small)
    draw.text((50, 112), scene.title, fill="#F8FAFC", font=font_h1)

    draw.rounded_rectangle([50, 175, width - 50, 520], radius=16, fill="#1E293B", outline="#334155", width=2)

    vtype = scene.visual_type
    if vtype == "packet_flow":
        nodes = [("Sender", 190), ("Router", 640), ("Receiver", 1090)]
        draw.line([(190, 320), (1090, 320)], fill="#475569", width=6)
        for name, nx in nodes:
            draw.ellipse([nx - 48, 272, nx + 48, 368], fill="#0284C7", outline="#E0F2FE", width=3)
            bbox = draw.textbbox((0, 0), name, font=font_small)
            draw.text((nx - (bbox[2] - bbox[0]) // 2, 385), name, fill="#E2E8F0", font=font_small)
        px = int(190 + progress * (1090 - 190))
        draw.rounded_rectangle([px - 32, 240, px + 32, 278], radius=6, fill="#F59E0B", outline="#FEF3C7", width=2)
        draw.text((px - 22, 249), "PKT", fill="#0F172A", font=font_small)
        draw.text((80, 445), scene.visual_caption, fill="#38BDF8", font=font_body)

    elif vtype == "sliding_window":
        start_x, box_w, gap = 120, 88, 14
        win_start = min(6, int(progress * 6))
        win_size = 4
        for idx in range(10):
            x0 = start_x + idx * (box_w + gap)
            in_win = win_start <= idx < win_start + win_size
            acked = idx < win_start
            fill = "#10B981" if acked else ("#3B82F6" if in_win else "#334155")
            draw.rounded_rectangle([x0, 270, x0 + box_w, 355], radius=8, fill=fill, outline="#94A3B8", width=2)
            draw.text((x0 + 26, 298), f"F{idx}", fill="#FFFFFF", font=font_body)
        wx0 = start_x + win_start * (box_w + gap) - 8
        wx1 = start_x + (win_start + win_size) * (box_w + gap) - gap + 8
        draw.rounded_rectangle([wx0, 255, wx1, 370], radius=12, outline="#FBBF24", width=4)
        draw.text((120, 210), f"Sliding Window (W={win_size}) — Base = {win_start}", fill="#FBBF24", font=font_body)
        draw.text((120, 425), scene.visual_caption, fill="#38BDF8", font=font_body)

    elif vtype == "routing_table":
        headers = ["Destination", "Next Hop", "Cost", "Status"]
        rows = [
            ["10.0.1.0/24", "Direct", "0", "Active"],
            ["10.0.2.0/24", "R2", "2", "Converged"],
            ["10.0.3.0/24", "R3", "5", "Updated" if progress > 0.4 else "Checking"],
        ]
        for c, h in enumerate(headers):
            x0 = 120 + c * 260
            draw.rectangle([x0, 215, x0 + 250, 265], fill="#0369A1", outline="#38BDF8")
            draw.text((x0 + 16, 228), h, fill="#FFFFFF", font=font_small)
        for r_idx, row in enumerate(rows):
            y0 = 265 + r_idx * 52
            highlight = int(progress * 3) == r_idx
            bg = "#1D4ED8" if highlight else "#0F172A"
            for c, cell in enumerate(row):
                x0 = 120 + c * 260
                draw.rectangle([x0, y0, x0 + 250, y0 + 50], fill=bg, outline="#475569")
                draw.text((x0 + 16, y0 + 14), cell, fill="#F8FAFC", font=font_small)
        draw.text((120, 445), scene.visual_caption, fill="#38BDF8", font=font_body)

    else:
        y_curr = 210
        draw.text((85, y_curr), scene.visual_caption, fill="#38BDF8", font=font_h2)
        y_curr += 56
        for pt in scene.bullet_points[:4]:
            for ln in _wrap_text(f"• {pt}", 68):
                draw.text((95, y_curr), ln, fill="#E2E8F0", font=font_body)
                y_curr += 34

    draw.rectangle([50, 545, width - 50, 680], fill="#020617", outline="#1E293B", width=2)
    sub_lines = _wrap_text(scene.narration, 82)[:3]
    for idx, ln in enumerate(sub_lines):
        draw.text((75, 565 + idx * 32), ln, fill="#F1F5F9", font=font_small)

    return img


def render_video_from_script(script: VideoScript, out_mp4: Path) -> tuple[float, list[dict[str, Any]]]:
    """Render animated scenes + TTS audio into an MP4 at `out_mp4` inside ephemeral /tmp."""
    fps = 12
    total_duration = 0.0
    timeline: list[dict[str, Any]] = []
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="netai_vid_") as tmpdir:
        tmp = Path(tmpdir)
        segment_files: list[Path] = []

        for scene in script.scenes:
            audio_file = tmp / f"scene_{scene.scene_index}.mp3"
            _synthesize_tts_sync(scene.narration, audio_file, language=script.language)
            dur = _get_audio_duration(audio_file)

            frames_dir = tmp / f"frames_{scene.scene_index}"
            frames_dir.mkdir(parents=True, exist_ok=True)
            num_frames = max(12, int(round(dur * fps)))
            for f_idx in range(num_frames):
                prog = f_idx / max(1, num_frames - 1)
                frame_img = _draw_scene_frame(scene, script.video_title, prog)
                frame_img.save(frames_dir / f"frame_{f_idx:05d}.png")

            seg_mp4 = tmp / f"seg_{scene.scene_index}.mp4"
            subprocess.run(
                [
                    _ffmpeg_bin(),
                    "-y",
                    "-framerate",
                    str(fps),
                    "-i",
                    str(frames_dir / "frame_%05d.png"),
                    "-i",
                    str(audio_file),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-shortest",
                    str(seg_mp4),
                ],
                capture_output=True,
                check=True,
            )
            segment_files.append(seg_mp4)
            timeline.append(
                {
                    "scene_index": scene.scene_index,
                    "title": scene.title,
                    "start_sec": round(total_duration, 2),
                    "duration_sec": round(dur, 2),
                    "narration": scene.narration,
                }
            )
            total_duration += dur

        concat_txt = tmp / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in segment_files), encoding="utf-8")

        subprocess.run(
            [
                _ffmpeg_bin(),
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c",
                "copy",
                str(out_mp4),
            ],
            capture_output=True,
            check=True,
        )

    return round(total_duration, 2), timeline


def _generate_script_sync(topic: str, language: Literal["en", "ar"]) -> VideoScript:
    rag_docs = retrieve_context(topic, k=3)
    context_text = "\n\n".join(f"[{d['source']} p.{d['page']}] {d['content']}" for d in rag_docs)
    lang_note = (
        "Write narration and scene titles in Arabic (keeping technical terms like TCP/IP/BDP clear)."
        if language == "ar"
        else "Write narration and scene titles in clear English."
    )
    prompt = (
        f"Create a concise 4-scene educational micro-video script for NES 312 (Computer Networks).\n"
        f"Topic: {topic}\n"
        f"{lang_note}\n"
        f"Each scene must have 1-2 crisp spoken sentences, a short visual_caption, "
        f"and visual_type from: title_card, packet_flow, sliding_window, routing_table, summary.\n\n"
        f"Course Context:\n{context_text}"
    )
    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_strong_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.3,
    )
    script = call_with_backoff(lambda: llm.with_structured_output(VideoScript).invoke(prompt))
    if isinstance(script, dict):
        script = VideoScript(**script)
    script.language = language
    return script


def enqueue_video_job(user_id: str, topic: str, language: Literal["en", "ar"] = "en") -> dict[str, Any]:
    """Validate daily & concurrent quotas, insert queued job into Supabase, and return job record."""
    if not settings.gemini_api_key:
        raise HTTPException(status_code=400, detail="GEMINI_API_KEY is not configured on the server.")
    if not settings.supabase_configured:
        raise HTTPException(status_code=500, detail="Supabase must be configured for background video jobs.")

    sb = get_supabase_admin()
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()

    # Check per-user daily video quota
    daily_res = (
        sb.table("video_jobs")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .gte("created_at", today_start)
        .execute()
    )
    if (daily_res.count or 0) >= settings.max_videos_per_user_per_day:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily video limit reached ({settings.max_videos_per_user_per_day} videos/day). Please try again tomorrow.",
        )

    # Check global active jobs across cluster
    active_res = (
        sb.table("video_jobs")
        .select("id", count="exact")
        .in_("status", ["queued", "processing"])
        .execute()
    )
    if (active_res.count or 0) >= settings.max_concurrent_video_jobs * 2:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Video queue is busy right now. Please try again in a minute.",
        )

    job_id = str(uuid.uuid4())
    row = {
        "id": job_id,
        "user_id": user_id,
        "topic": topic.strip(),
        "title": f"Net.ai: {topic.strip()}",
        "language": language,
        "status": "queued",
        "progress": 5,
    }
    sb.table("video_jobs").insert(row).execute()
    return row


async def process_video_job(job_id: str, user_id: str, topic: str, language: Literal["en", "ar"]) -> None:
    """Background worker: generate script, TTS, MP4 in /tmp, upload to Supabase Storage."""
    sb = get_supabase_admin()
    sem = _get_semaphore()

    def _update(fields: dict[str, Any]) -> None:
        fields["updated_at"] = datetime.now(timezone.utc).isoformat()
        sb.table("video_jobs").update(fields).eq("id", job_id).execute()

    async with sem:
        try:
            _update({"status": "processing", "progress": 15})
            script = await asyncio.to_thread(_generate_script_sync, topic, language)
            _update({"title": script.video_title, "progress": 45})

            with tempfile.TemporaryDirectory(prefix="netai_job_") as tmpdir:
                out_mp4 = Path(tmpdir) / f"{job_id}.mp4"
                duration_sec, timeline = await asyncio.to_thread(render_video_from_script, script, out_mp4)
                _update({"progress": 85})

                storage_path = f"videos/{user_id}/{job_id}.mp4"
                video_url = await asyncio.to_thread(
                    upload_file_to_storage, out_mp4, storage_path, "video/mp4"
                )

            _update(
                {
                    "status": "completed",
                    "progress": 100,
                    "title": script.video_title,
                    "video_url": video_url,
                    "storage_path": storage_path,
                    "duration_seconds": duration_sec,
                    "timeline_json": timeline,
                }
            )
        except Exception as exc:
            logger.exception("Background video job %s failed", job_id)
            _update({"status": "failed", "error_message": str(exc)})


def get_video_job(job_id: str, user_id: str) -> dict[str, Any]:
    sb = get_supabase_admin()
    res = (
        sb.table("video_jobs")
        .select("*")
        .eq("id", job_id)
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    if not rows:
        raise HTTPException(status_code=404, detail="Video job not found.")
    return rows[0]


def list_user_videos(user_id: str) -> list[dict[str, Any]]:
    if not settings.supabase_configured:
        return []
    sb = get_supabase_admin()
    res = (
        sb.table("video_jobs")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(30)
        .execute()
    )
    return res.data or []


@tool
def generate_educational_video(topic: str, language: str = "en") -> str:
    """Inform the student that educational video generation runs as a background cloud job via the Videos tab / POST /video."""
    lang: Literal["en", "ar"] = "ar" if language.lower().startswith("ar") else "en"
    return json.dumps(
        {
            "action": "open_videos_tab",
            "topic": topic,
            "language": lang,
            "message": f"Video generation for '{topic}' runs asynchronously in the cloud. Open the Videos tab to start and track the job!",
        }
    )


VIDEO_TOOLS = [generate_educational_video]
