from __future__ import annotations

import json
import sqlite3
import uuid
import shutil
import subprocess
import threading
import time
import re
import queue
import tempfile
from fastapi.responses import FileResponse, StreamingResponse
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .setup import (
    CONFIG_PATH,
    defaults_config,
    dependency_status,
    install_requirements,
    read_config,
    write_config,
)

ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = Path(__file__).resolve().parent
DATA_ROOT = BACKEND_ROOT / ".data"
DB_PATH = DATA_ROOT / "backend.sqlite3"
ARTIFACT_ROOT = DATA_ROOT / "artifacts"
CACHE_ROOT = DATA_ROOT / "cache"
VOICE_CACHE = CACHE_ROOT / "voice"
BACKGROUND_CACHE = CACHE_ROOT / "background"
CARD_CACHE = CACHE_ROOT / "reddit_card"
PREVIEW_CACHE = CACHE_ROOT / "preview"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    VOICE_CACHE.mkdir(parents=True, exist_ok=True)
    BACKGROUND_CACHE.mkdir(parents=True, exist_ok=True)
    CARD_CACHE.mkdir(parents=True, exist_ok=True)
    PREVIEW_CACHE.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                settings_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS stages (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'idle',
                config_json TEXT NOT NULL DEFAULT '{}',
                input_hash TEXT,
                selected_artifact_id TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS artifacts (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                kind TEXT NOT NULL,
                path TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                progress INTEGER NOT NULL DEFAULT 0,
                message TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_stages_project ON stages(project_id);
            CREATE INDEX IF NOT EXISTS idx_artifacts_project ON artifacts(project_id);
            CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id);
            """
        )


initialize_database()

app = FastAPI(
    title="RedditVideoMaker Local API",
    version="0.1.0",
    description="Local control API for the existing RedditVideoMaker Python pipeline.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["tauri://localhost", "http://tauri.localhost"],
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    description: str | None = None
    settings: dict[str, Any] | None = None


class ArtifactCreate(BaseModel):
    stage: str
    kind: str
    path: str
    version: int = Field(default=1, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class JobCreate(BaseModel):
    stage: str


class JobUpdate(BaseModel):
    status: str
    progress: int = Field(ge=0, le=100)
    message: str | None = None
    error: str | None = None


class ConfigUpdate(BaseModel):
    values: dict[str, dict[str, str]]


class SetupInstall(BaseModel):
    confirm: bool = True


class SourceLoad(BaseModel):
    url: str = ""
    subreddit: str = ""
    custom_text: str = ""
    mode: str = "body"
    comment_count: int = Field(default=5, ge=1, le=50)


class VoiceGenerate(BaseModel):
    text: str
    backend: str = "pyttsx3"
    voice: str = ""
    rate: int = 200
    online: bool = False
    speed: float = Field(default=1.0, ge=0.25, le=3.0)


class PiperDownload(BaseModel):
    voice: str


class VoiceCleanup(BaseModel):
    used_path: str = ""


class BackgroundGenerate(BaseModel):
    audio_path: str = ""
    source_path: str = ""


class BackgroundSave(BaseModel):
    selected_path: str


class RedditCardSave(BaseModel):
    subreddit: str = ""
    title: str = ""
    score: int = 0
    comment_count: int = 0
    include_subreddit: bool = True
    include_title: bool = True
    include_score: bool = True
    include_comments: bool = True
    icon_url: str = ""


class PreviewGenerate(BaseModel):
    background_path: str
    audio_path: str = ""
    orientation: str = "portrait"
    crop_x: float = 0.5


class RenderStart(BaseModel):
    background_path: str
    audio_path: str
    orientation: str = "portrait"
    codec: str = "h264"
    quality: str = "standard"


class TranscriptCompare(BaseModel):
    voice_path: str
    narration: str
    model: str = "tiny.en"
    device: str = "cpu"
    compute_type: str = "float32"
    beam_size: int = 10


render_jobs: dict[str, dict[str, Any]] = {}


@app.get("/api/voice/options")
def voice_options() -> dict[str, Any]:
    pyttsx3_voices = []
    try:
        import pyttsx3
        engine = pyttsx3.init()
        pyttsx3_voices = [
            {"id": voice.id, "name": getattr(voice, "name", voice.id)}
            for voice in engine.getProperty("voices")
        ]
    except Exception as exc:
        pyttsx3_error = str(exc)
    else:
        pyttsx3_error = None

    piper_voices = []
    try:
        from voices.piper import PiperTTS
        installed = {item["name"] for item in PiperTTS(" ").list_installed_voices()}
        english_catalog = [
            voice
            for voice in PiperTTS.list_available_voices()
            if voice.startswith("en_")
        ]
        piper_voices = [
            {
                "id": voice,
                "name": voice,
                "installed": voice in installed,
                "status": "(+)" if voice in installed else "(-)",
            }
            for voice in english_catalog
        ]
    except Exception:
        pass

    return {
        "offline": True,
        "voices": pyttsx3_voices,
        "backends": [
            "pyttsx3 (offline)",
            "piper (offline)",
            "kokoro (offline)",
            "gtts (online)",
            "tiktok (online)",
        ],
        "voices_by_backend": {
            "pyttsx3": pyttsx3_voices,
            "piper": piper_voices,
            "kokoro": (
                [
                    {"id": "af_bella", "name": "(+) Bella"},
                    {"id": "af_nicole", "name": "(+) Nicole"},
                    {"id": "af_sarah", "name": "(+) Sarah"},
                    {"id": "af_sky", "name": "(+) Sky"},
                    {"id": "am_adam", "name": "(+) Adam"},
                    {"id": "am_michael", "name": "(+) Michael"},
                ]
                if (Path.home() / ".cache" / "huggingface" / "hub" / "models--hexgrad--Kokoro-82M").exists()
                else [
                {"id": "af_bella", "name": "(-) Bella"},
                {"id": "af_nicole", "name": "(-) Nicole"},
                {"id": "af_sarah", "name": "(-) Sarah"},
                {"id": "af_sky", "name": "(-) Sky"},
                {"id": "am_adam", "name": "(-) Adam"},
                {"id": "am_michael", "name": "(-) Michael"},
                ]
            ),
            "gtts": [{"id": "default", "name": "Google TTS default"}],
            "tiktok": [
                {"id": "en_us_001", "name": "US Female 1"},
                {"id": "en_us_006", "name": "US Male 1"},
                {"id": "en_uk_003", "name": "UK Female"},
                {"id": "en_au_001", "name": "Australian Female"},
            ],
        },
        "error": pyttsx3_error,
    }


@app.post("/api/voice/generate")
def generate_voice(payload: VoiceGenerate) -> dict[str, Any]:
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="Narration text is required")
    try:
        from moviepy.editor import AudioFileClip

        key = sha256(
            f"{payload.text}|{payload.backend}|{payload.voice}|{payload.rate}|{payload.speed}".encode()
        ).hexdigest()[:16]
        if payload.backend == "pyttsx3":
            import pyttsx3
            output = VOICE_CACHE / f"{key}.wav"
            for old_recording in VOICE_CACHE.glob("*.wav"):
                if old_recording != output:
                    old_recording.unlink(missing_ok=True)
            engine = pyttsx3.init()
            if payload.voice:
                engine.setProperty("voice", payload.voice)
            engine.setProperty("rate", max(50, min(500, round(payload.rate * payload.speed))))
            engine.save_to_file(payload.text, str(output))
            engine.runAndWait()
        elif payload.backend == "gtts":
            from gtts import gTTS
            output = VOICE_CACHE / f"{key}.mp3"
            gTTS(payload.text).save(str(output))
        elif payload.backend == "tiktok":
            from voices import TTS
            generated = TTS(payload.text).TiktokTTS(
                Voice=payload.voice or "en_uk_003",
                File=f"{key}.mp3",
            )
            if isinstance(generated, tuple):
                raise RuntimeError("TikTok TTS generation failed")
            output = Path(generated)
        elif payload.backend == "piper":
            from voices.piper import PiperTTS
            installed = PiperTTS(payload.text).list_installed_voices()
            selected = next(
                (
                    item
                    for item in installed
                    if item["name"] == payload.voice or payload.voice in item["model"]
                ),
                None,
            )
            if selected is None:
                raise HTTPException(
                    status_code=400,
                    detail="No matching installed Piper model found. Select an installed local Piper voice.",
                )
            generated = PiperTTS(payload.text).synthesize(
                model_path=selected["model"],
                File=f"{key}.wav",
                speed=payload.speed,
            )
            output = Path(generated)
        elif payload.backend == "kokoro":
            from voices.kokoro import KokoroTTS
            generated = KokoroTTS(payload.text).synthesize(
                voice=payload.voice or "am_adam",
                File=f"{key}.wav",
                speed=payload.speed,
            )
            output = Path(generated)
        else:
            raise HTTPException(
                status_code=501,
                detail=f"Backend '{payload.backend}' is configured but generation adapter is not implemented yet.",
            )
        if not output.is_file():
            raise RuntimeError("Offline TTS did not create an audio file")
        source_output = str(output.resolve())
        if output.parent != VOICE_CACHE:
            shutil.copy2(output, VOICE_CACHE / output.name)
            output = VOICE_CACHE / output.name
        duration = AudioFileClip(str(output)).duration
        return {
            "path": str(output),
            "source_path": source_output,
            "url": f"/api/cache/file/voice/{output.name}",
            "duration": duration,
            "backend": payload.backend,
            "voice": payload.voice,
            "rate": payload.rate,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Voice generation failed: {exc}") from exc


@app.post("/api/background/generate")
def generate_background(payload: BackgroundGenerate) -> dict[str, Any]:
    source = Path(payload.source_path) if payload.source_path else (ROOT / "MinecraftVid.mp4")
    if not source.is_file():
        raise HTTPException(status_code=404, detail=f"Background source not found: {source}")

    duration = 8.0
    if payload.audio_path:
        try:
            from moviepy.editor import AudioFileClip
            duration = AudioFileClip(payload.audio_path).duration
        except Exception:
            pass

    try:
        import random
        from moviepy.editor import VideoFileClip

        clip = VideoFileClip(str(source))
        segment = min(duration, clip.duration)
        max_start = max(0.0, clip.duration - segment)
        start = random.uniform(0.0, max_start)
        output = BACKGROUND_CACHE / f"clip-{uuid.uuid4().hex}.mp4"
        clip.subclip(start, start + segment).write_videofile(
            str(output),
            audio=False,
            preset="ultrafast",
            threads=2,
            verbose=False,
            logger=None,
        )
        clip.close()
        return {
            "path": str(output),
            "url": f"/api/cache/file/background/{output.name}",
            "start": start,
            "duration": segment,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Background generation failed: {exc}") from exc


@app.post("/api/background/save")
def save_background(payload: BackgroundSave) -> dict[str, Any]:
    selected = Path(payload.selected_path)
    if not selected.is_file():
        raise HTTPException(status_code=404, detail="Selected background clip not found")
    selected_resolved = selected.resolve()
    selected_copy = selected_resolved
    for cached in BACKGROUND_CACHE.glob("*.mp4"):
        if cached.resolve() != selected_resolved:
            cached.unlink(missing_ok=True)
    if not selected_copy.is_file():
        raise HTTPException(status_code=500, detail="Selected background clip disappeared during save")
    return {"selected": str(selected_copy), "remaining": [p.name for p in BACKGROUND_CACHE.glob("*.mp4")]}


@app.post("/api/preview/generate")
def generate_preview(payload: PreviewGenerate) -> dict[str, Any]:
    background = Path(payload.background_path)
    if not background.is_file():
        raise HTTPException(status_code=404, detail="Background clip not found")
    try:
        from PIL import Image
        if not hasattr(Image, "ANTIALIAS"):
            Image.ANTIALIAS = Image.Resampling.LANCZOS
        from moviepy.editor import AudioFileClip, VideoFileClip

        clip = VideoFileClip(str(background))
        if payload.orientation == "portrait":
            clip = clip.resize(height=360)
            target_width = 203
            center_x = payload.crop_x * clip.w
            x1 = max(0, min(clip.w - target_width, center_x - target_width / 2))
            clip = clip.crop(
                x1=x1,
                y1=0,
                x2=x1 + target_width,
                y2=clip.h,
            )
        else:
            clip = clip.resize(height=360)

        audio = None
        if payload.audio_path:
            audio_file = Path(payload.audio_path)
            if audio_file.is_file():
                audio = AudioFileClip(str(audio_file))
                clip = clip.subclip(0, min(clip.duration, audio.duration))
                clip = clip.set_audio(audio)

        output = PREVIEW_CACHE / f"preview-{uuid.uuid4().hex}.mp4"
        clip.write_videofile(
            str(output),
            fps=24,
            preset="ultrafast",
            codec="libx264",
            audio_codec="aac" if audio else None,
            threads=2,
            verbose=False,
            logger=None,
        )
        clip.close()
        if audio:
            audio.close()
        return {"url": f"/api/cache/file/preview/{output.name}", "path": str(output)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Preview generation failed: {exc}") from exc


@app.post("/api/reddit-card/save")
def save_reddit_card(payload: RedditCardSave) -> dict[str, Any]:
    try:
        from io import BytesIO
        import requests
        from PIL import Image, ImageDraw, ImageFont

        width, height = 1080, 1920
        image = Image.new("RGB", (width, height), (24, 25, 31))
        draw = ImageDraw.Draw(image)
        try:
            title_font = ImageFont.truetype("arial.ttf", 72)
            subreddit_font = ImageFont.truetype("arial.ttf", 44)
            stats_font = ImageFont.truetype("arial.ttf", 38)
        except OSError:
            title_font = ImageFont.load_default()
            subreddit_font = ImageFont.load_default()
            stats_font = ImageFont.load_default()

        y = 250
        if payload.include_subreddit:
            icon = None
            if payload.icon_url:
                try:
                    response = requests.get(payload.icon_url, timeout=10)
                    response.raise_for_status()
                    icon = Image.open(BytesIO(response.content)).convert("RGBA")
                    icon.thumbnail((96, 96))
                except Exception:
                    icon = None
            if icon:
                image.paste(icon, (120, y - 8), icon)
                draw.text((235, y), f"r/{payload.subreddit}", fill=(240, 240, 245), font=subreddit_font)
            else:
                draw.text((120, y), f"r/{payload.subreddit}", fill=(240, 240, 245), font=subreddit_font)
            y += 120
        if payload.include_title:
            words = payload.title.split()
            lines = []
            line = ""
            for word in words:
                candidate = f"{line} {word}".strip()
                if draw.textbbox((0, 0), candidate, font=title_font)[2] > 820 and line:
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            if line:
                lines.append(line)
            for text_line in lines[:8]:
                draw.text((120, y), text_line, fill=(255, 255, 255), font=title_font)
                y += 90
            y += 50
        stats = []
        if payload.include_score:
            stats.append(f"▲ {payload.score} karma")
        if payload.include_comments:
            stats.append(f"{payload.comment_count} comments")
        draw.text((120, y), "  •  ".join(stats), fill=(180, 183, 193), font=stats_font)

        output = CARD_CACHE / f"reddit-card-{uuid.uuid4().hex}.png"
        image.save(output)
        return {"url": f"/api/cache/file/reddit_card/{output.name}", "path": str(output)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Reddit card generation failed: {exc}") from exc


def run_render(job_id: str, payload: RenderStart) -> None:
    import imageio_ffmpeg
    from moviepy.editor import AudioFileClip

    background = Path(payload.background_path)
    audio = Path(payload.audio_path)
    if not background.is_file():
        render_jobs[job_id].update(status="error", error="Background file not found")
        return
    if not audio.is_file():
        render_jobs[job_id].update(status="error", error="Voice file not found")
        return

    audio_clip = AudioFileClip(str(audio))
    duration = audio_clip.duration
    audio_clip.close()
    codec = {"h264": "libx264", "h265": "libx265", "vp9": "libvpx-vp9"}[payload.codec]
    crf = {"draft": "28", "standard": "23", "high": "18"}[payload.quality]
    width, height = ((1080, 1920) if payload.orientation == "portrait" else (1920, 1080))
    output = DATA_ROOT / "renders" / f"{job_id}.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-stream_loop", "-1", "-i", str(background),
        "-i", str(audio),
        "-t", str(duration),
        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}",
        "-c:v", codec,
        "-crf", crf,
        "-preset", "ultrafast" if payload.quality == "draft" else "medium",
        "-c:a", "aac",
        "-shortest",
        "-progress", "pipe:1",
        "-nostats",
        "-y", str(output),
    ]
    render_jobs[job_id].update(status="running", progress=0, log=["Starting FFmpeg render..."])
    stderr_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=stderr_file,
        text=True,
    )
    assert process.stdout
    for line in process.stdout:
        if line.startswith("out_time_us="):
            try:
                elapsed = int(line.strip().split("=", 1)[1]) / 1_000_000
                render_jobs[job_id]["progress"] = min(99, int(elapsed / duration * 100))
            except Exception:
                pass
    process.wait()
    stderr_file.seek(0)
    verbose_lines = [line.rstrip() for line in stderr_file.readlines()[-30:] if line.rstrip()]
    stderr_file.close()
    render_jobs[job_id]["log"] = (render_jobs[job_id].get("log") or [])[-10:] + verbose_lines[-20:]
    if process.returncode == 0:
        render_jobs[job_id].update(status="done", progress=100, output=str(output))
    else:
        render_jobs[job_id].update(status="error", error="\n".join(verbose_lines[-10:]) or "Render failed")


@app.post("/api/render/start")
def start_render(payload: RenderStart) -> dict[str, Any]:
    job_id = str(uuid.uuid4())
    render_jobs[job_id] = {"status": "queued", "progress": 0, "output": None, "error": None, "log": []}
    thread = threading.Thread(target=run_render, args=(job_id, payload), daemon=True)
    thread.start()
    return {"job_id": job_id}


@app.get("/api/render/{job_id}/events")
def render_events(job_id: str) -> StreamingResponse:
    def stream():
        while True:
            job = render_jobs.get(job_id)
            if not job:
                yield "data: {\"status\":\"error\",\"error\":\"Job not found\"}\n\n"
                break
            yield f"data: {json.dumps(job)}\n\n"
            if job["status"] in ("done", "error"):
                break
            time.sleep(0.5)
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/cache/file/{kind}/{filename}")
def cache_file(kind: str, filename: str) -> FileResponse:
    allowed = {
        "voice": VOICE_CACHE,
        "background": BACKGROUND_CACHE,
        "reddit_card": CARD_CACHE,
        "preview": PREVIEW_CACHE,
    }
    root = allowed.get(kind)
    if root is None:
        raise HTTPException(status_code=404, detail="Cache type not found")
    path = (root / filename).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Cached file not found")
    return FileResponse(path)


@app.get("/api/render/{job_id}/file")
def render_file(job_id: str) -> FileResponse:
    job = render_jobs.get(job_id)
    output = job.get("output") if job else None
    if not output or not Path(output).is_file():
        raise HTTPException(status_code=404, detail="Rendered file not found")
    return FileResponse(output)


@app.post("/api/voice/piper/download")
def download_piper_voice(payload: PiperDownload) -> dict[str, Any]:
    try:
        from piper_tts.download_voices import download_voice
        download_voice(payload.voice, ROOT / "voices" / "piper")
    except ImportError:
        raise HTTPException(status_code=501, detail="Piper voice download support is not installed")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Piper download failed: {exc}") from exc
    return voice_options()


@app.post("/api/voice/finalize")
def finalize_voice(payload: VoiceCleanup) -> dict[str, Any]:
    generated_root = ROOT / "GeneratedVoices"
    if not generated_root.exists():
        return {"deleted": [], "kept": payload.used_path}

    used = Path(payload.used_path).resolve() if payload.used_path else None
    kept_names = {used.name} if used and used.exists() else set()

    with connect() as connection:
        project_rows = connection.execute(
            "SELECT settings_json FROM projects"
        ).fetchall()
    for row in project_rows:
        try:
            settings = json.loads(row["settings_json"])
            project_voice = settings.get("voice_path") if isinstance(settings, dict) else None
            if project_voice:
                kept_names.add(Path(project_voice).name)
        except Exception:
            pass

    deleted = []
    for wav in generated_root.rglob("*.wav"):
        if wav.name not in kept_names:
            wav.unlink(missing_ok=True)
            deleted.append(str(wav))
    return {"deleted": deleted, "kept": sorted(kept_names)}


@app.post("/api/transcript/compare")
def compare_transcript(payload: TranscriptCompare) -> dict[str, Any]:
    voice = Path(payload.voice_path)
    if not voice.is_file():
        raise HTTPException(status_code=404, detail="Voice audio file not found")
    try:
        import av
        original_av_open = av.open
        if not getattr(original_av_open, "__rvm_compatible__", False):
            def rvm_av_open(file, *args, **kwargs):
                kwargs.pop("metadata_errors", None)
                return original_av_open(file, *args, **kwargs)
            rvm_av_open.__rvm_compatible__ = True
            av.open = rvm_av_open

        from faster_whisper import WhisperModel

        model = WhisperModel(
            payload.model,
            device=payload.device,
            compute_type=payload.compute_type,
        )
        segments, _ = model.transcribe(
            str(voice),
            beam_size=payload.beam_size,
            language="en",
            word_timestamps=True,
        )
        words = []
        for segment in segments:
            if segment.words:
                words.extend(word.word.strip() for word in segment.words if word.word.strip())
            else:
                words.extend(segment.text.strip().split())
        whisper_text = " ".join(words)

        import difflib
        import re

        narration_words = re.findall(r"\b[\w']+\b", payload.narration)
        whisper_words = re.findall(r"\b[\w']+\b", whisper_text)
        matcher = difflib.SequenceMatcher(a=[word.lower() for word in narration_words], b=[word.lower() for word in whisper_words])
        conflicts = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag != "equal":
                conflicts.append({
                    "type": tag,
                    "narration": " ".join(narration_words[i1:i2]),
                    "whisper": " ".join(whisper_words[j1:j2]),
                })
        return {
            "narration": payload.narration,
            "whisper": whisper_text,
            "same": not conflicts,
            "conflicts": conflicts,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Transcript comparison failed: {exc}") from exc


def row_to_project(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "settings": json.loads(row["settings_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def row_to_artifact(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "stage": row["stage"],
        "kind": row["kind"],
        "path": row["path"],
        "version": row["version"],
        "metadata": json.loads(row["metadata_json"]),
        "created_at": row["created_at"],
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "root": str(ROOT),
        "database": str(DB_PATH),
        "offline": True,
    }


@app.get("/api/capabilities")
def capabilities() -> dict[str, Any]:
    modules: dict[str, bool] = {}
    for module_name in ("Reddit", "Background", "Voices", "TextParser"):
        try:
            __import__(module_name)
            modules[module_name] = True
        except Exception:
            modules[module_name] = False

    return {
        "modes": ["cli-tui", "api"],
        "pipeline_modules": modules,
        "network_operations": ["reddit", "youtube", "hosted_tts"],
        "preview_quality_presets": ["draft", "standard"],
    }


@app.get("/api/subtitles/fonts")
def subtitle_fonts() -> dict[str, Any]:
    try:
        import moviepy.editor as moviepy_editor
        fonts = sorted(set(moviepy_editor.TextClip.list("font")))
    except Exception as exc:
        fonts = ["Arial", "Courier", "Times-New-Roman"]
        return {"fonts": fonts, "error": str(exc)}
    return {"fonts": fonts}


@app.get("/api/setup")
def get_setup() -> dict[str, Any]:
    return {
        "config_path": str(CONFIG_PATH),
        "config_exists": CONFIG_PATH.is_file(),
        "config": read_config(),
        "dependencies": dependency_status(),
    }


@app.put("/api/setup/config")
def save_setup_config(payload: ConfigUpdate) -> dict[str, Any]:
    config = write_config(payload.values)
    return {
        "config_path": str(CONFIG_PATH),
        "config_exists": CONFIG_PATH.is_file(),
        "config": config,
        "dependencies": dependency_status(),
    }


@app.post("/api/setup/config/defaults")
def save_default_setup_config() -> dict[str, Any]:
    config = write_config(defaults_config())
    return {
        "config_path": str(CONFIG_PATH),
        "config_exists": CONFIG_PATH.is_file(),
        "config": config,
        "dependencies": dependency_status(),
    }


@app.post("/api/setup/dependencies")
def setup_dependencies(payload: SetupInstall) -> dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Dependency installation was not confirmed")
    return install_requirements()


@app.post("/api/source/load")
def load_source(payload: SourceLoad) -> dict[str, Any]:
    if payload.custom_text.strip():
        text = payload.custom_text.strip()
        return {
            "source": "custom",
            "title": "",
            "body": "",
            "text": text,
            "url": "",
        }

    try:
        import Reddit
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not load Reddit module: {exc}") from exc

    try:
        reddit = Reddit.Reddit()
        if payload.url.strip():
            reddit.getSubmissionURL(payload.url.strip())
            source = "reddit_url"
        else:
            config = read_config()
            configured = [
                item.strip().replace("r/", "")
                for item in config["content"]["subreddits"].split("+")
                if item.strip()
            ]
            subreddit = payload.subreddit.strip().replace("r/", "") if payload.subreddit.strip() else ""
            if subreddit:
                reddit.getSubmissionSubreddit(
                    subreddit,
                    Sortby=config["content"]["sort_by"],
                    limit=int(config["content"]["submission_limit"] or 20),
                )
            else:
                if not configured:
                    raise HTTPException(
                        status_code=400,
                        detail="No subreddits are configured in backend.ini.",
                    )
                subreddit_object = reddit.getRandomSubreddit(
                    List=configured,
                    UseMulti=config["content"]["use_multiple_subreddits"].lower() == "true",
                )
                reddit.getSubmissionSubreddit(
                    subreddit_object,
                    Sortby=config["content"]["sort_by"],
                    limit=int(config["content"]["submission_limit"] or 20),
                )
            source = "reddit_subreddit"

        title = reddit.SubmissionTitle
        body = reddit.SubmissionBody or ""
        comments = []
        if payload.mode.lower() == "comments":
            try:
                reddit.Submission.comments.replace_more(limit=0)
                comments = [
                    {
                        "body": comment.body,
                        "score": comment.score,
                    }
                    for comment in sorted(
                        [comment for comment in reddit.Submission.comments.list() if getattr(comment, "body", None)],
                        key=lambda comment: getattr(comment, "score", 0),
                        reverse=True,
                    )[: payload.comment_count]
                ]
            except Exception:
                comments = []

        return {
            "source": source,
            "title": title,
            "body": body,
            "comments": comments,
            "text": (
                f"{title}\n\n" + "\n\n".join(comment["body"] for comment in comments)
                if payload.mode.lower() == "comments"
                else f"{title}\n\n{body}".strip()
            ),
            "url": reddit.SubmissionLink,
            "subreddit": payload.subreddit.strip() or None,
            "subreddit_name": getattr(reddit.Submission.subreddit, "display_name", ""),
            "subreddit_icon_url": getattr(reddit.Submission.subreddit, "icon_img", "")
            or getattr(reddit.Submission.subreddit, "community_icon", ""),
            "score": reddit.SubmissionScore,
            "comment_count": reddit.SubmissionCommentAmount,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Could not load Reddit post. Network or Reddit may be unavailable: {exc}",
        ) from exc


@app.post("/api/projects", status_code=201)
def create_project(payload: ProjectCreate) -> dict[str, Any]:
    project_id = str(uuid.uuid4())
    now = utc_now()
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO projects (id, name, description, settings_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (project_id, payload.name, payload.description, json.dumps(payload.settings), now, now),
        )
        row = connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return row_to_project(row)


@app.get("/api/projects")
def list_projects(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [row_to_project(row) for row in rows]


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict[str, Any]:
    with connect() as connection:
        row = connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return row_to_project(row)


@app.patch("/api/projects/{project_id}")
def update_project(project_id: str, payload: ProjectUpdate) -> dict[str, Any]:
    with connect() as connection:
        existing = connection.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Project not found")

        values = {
            "name": payload.name if payload.name is not None else existing["name"],
            "description": (
                payload.description
                if payload.description is not None
                else existing["description"]
            ),
            "settings": payload.settings if payload.settings is not None else json.loads(existing["settings_json"]),
        }
        connection.execute(
            """
            UPDATE projects
            SET name = ?, description = ?, settings_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                values["name"],
                values["description"],
                json.dumps(values["settings"]),
                utc_now(),
                project_id,
            ),
        )
        row = connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return row_to_project(row)


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: str) -> None:
    with connect() as connection:
        cursor = connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Project not found")


@app.post("/api/projects/{project_id}/artifacts", status_code=201)
def register_artifact(project_id: str, payload: ArtifactCreate) -> dict[str, Any]:
    with connect() as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")

        supplied = Path(payload.path).expanduser()
        if supplied.is_absolute():
            path = supplied.resolve()
        else:
            path = (ROOT / supplied).resolve()
        if not path.exists():
            raise HTTPException(status_code=404, detail="Artifact file not found")

        artifact_id = str(uuid.uuid4())
        now = utc_now()
        connection.execute(
            """
            INSERT INTO artifacts (
                id, project_id, stage, kind, path, version, metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                artifact_id,
                project_id,
                payload.stage,
                payload.kind,
                str(path),
                payload.version,
                json.dumps(payload.metadata),
                now,
            ),
        )
        row = connection.execute(
            "SELECT * FROM artifacts WHERE id = ?", (artifact_id,)
        ).fetchone()
    return row_to_artifact(row)


@app.get("/api/projects/{project_id}/artifacts")
def list_artifacts(project_id: str) -> list[dict[str, Any]]:
    with connect() as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    return [row_to_artifact(row) for row in rows]


@app.get("/api/artifacts/{artifact_id}/file")
def get_artifact_file(artifact_id: str) -> FileResponse:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM artifacts WHERE id = ?", (artifact_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    path = Path(row["path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact file no longer exists")
    return FileResponse(path)


@app.post("/api/projects/{project_id}/jobs", status_code=202)
def create_job(project_id: str, payload: JobCreate) -> dict[str, Any]:
    with connect() as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        job_id = str(uuid.uuid4())
        now = utc_now()
        connection.execute(
            """
            INSERT INTO jobs (
                id, project_id, stage, status, progress, message, error, created_at, updated_at
            ) VALUES (?, ?, ?, 'queued', 0, 'Job queued', NULL, ?, ?)
            """,
            (job_id, project_id, payload.stage, now, now),
        )
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row)


@app.get("/api/projects/{project_id}/jobs")
def list_jobs(project_id: str) -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM jobs WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    with connect() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return dict(row)


@app.patch("/api/jobs/{job_id}")
def update_job(job_id: str, payload: JobUpdate) -> dict[str, Any]:
    with connect() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Job not found")
        connection.execute(
            """
            UPDATE jobs
            SET status = ?, progress = ?, message = ?, error = ?, updated_at = ?
            WHERE id = ?
            """,
            (payload.status, payload.progress, payload.message, payload.error, utc_now(), job_id),
        )
        updated = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(updated)
