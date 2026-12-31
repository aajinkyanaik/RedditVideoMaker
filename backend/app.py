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
WHISPER_CACHE = CACHE_ROOT / "whisper"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    VOICE_CACHE.mkdir(parents=True, exist_ok=True)
    BACKGROUND_CACHE.mkdir(parents=True, exist_ok=True)
    CARD_CACHE.mkdir(parents=True, exist_ok=True)
    PREVIEW_CACHE.mkdir(parents=True, exist_ok=True)
    WHISPER_CACHE.mkdir(parents=True, exist_ok=True)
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
    subreddits: str = ""
    sort_by: str = ""
    submission_limit: int = Field(default=20, ge=1, le=100)
    use_multiple_subreddits: bool | None = None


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


class SubtitleOptions(BaseModel):
    enabled: bool = True
    text: str = ""
    model: str = "tiny.en"
    device: str = "cpu"
    compute_type: str = "float32"
    beam_size: int = 10
    grouping: str = "word"
    words_per_group: int = 3
    font: str = "Arial"
    font_size: int = 64
    foreground: str = "#ffffff"
    background: str = "#000000"
    transparent_background: bool = False
    stroke_color: str = "#000000"
    stroke_width: float = 2.0
    transparent_stroke: bool = False
    position: str = "center"
    animation: str = "none"
    animation_duration_ms: int = 150
    auto_color: bool = False
    cycle_colors: bool = False
    auto_palette: bool = False
    palette: list[str] = Field(default_factory=list)


class RenderStart(BaseModel):
    background_path: str
    audio_path: str
    orientation: str = "portrait"
    codec: str = "libx264"
    audio_codec: str = "aac"
    quality: str = "standard"
    subtitles: SubtitleOptions | None = None
    output_dir: str = ""
    filename_template: str = ""
    project_name: str = ""
    project_id: str = ""
    keep_ass_file: bool = True
    on_conflict: str = ""  # "", "overwrite", or "rename"


class CacheClear(BaseModel):
    kind: str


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
            target_width = 640
            if clip.w > target_width:
                x1 = (clip.w - target_width) / 2
                clip = clip.crop(x1=x1, y1=0, x2=x1 + target_width, y2=clip.h)
            elif clip.w < target_width:
                clip = clip.resize(width=target_width)
                y1 = max(0, (clip.h - 360) / 2)
                clip = clip.crop(x1=0, y1=y1, x2=clip.w, y2=y1 + 360)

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


def _ensure_av_open_compat() -> None:
    import av

    original_av_open = av.open
    if not getattr(original_av_open, "__rvm_compatible__", False):
        def rvm_av_open(file, *args, **kwargs):
            kwargs.pop("metadata_errors", None)
            return original_av_open(file, *args, **kwargs)

        rvm_av_open.__rvm_compatible__ = True
        av.open = rvm_av_open


def _hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    value = (hex_color or "#ffffff").strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        value = "ffffff"
    try:
        r = int(value[0:2], 16)
        g = int(value[2:4], 16)
        b = int(value[4:6], 16)
    except ValueError:
        r, g, b = 255, 255, 255
    a = max(0, min(255, int(alpha)))
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"


def _format_ass_timestamp(seconds: float) -> str:
    total_cs = max(0, round(seconds * 100))
    hours, rem = divmod(total_cs, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\r\n", r"\N")
        .replace("\n", r"\N")
        .replace("\r", r"\N")
        .strip()
    )


def _group_subtitle_words(
    all_words: list[tuple[float, float, str]],
    segment_groups: list[list[tuple[float, float, str]]],
    grouping: str,
    words_per_group: int,
) -> list[tuple[float, float, str]]:
    if grouping == "phrase":
        entries: list[tuple[float, float, str]] = []
        for group in segment_groups:
            if not group:
                continue
            entries.append((group[0][0], group[-1][1], " ".join(w[2] for w in group)))
        if entries:
            return entries
    elif grouping == "custom":
        size = max(1, int(words_per_group or 1))
        entries = []
        for idx in range(0, len(all_words), size):
            chunk = all_words[idx : idx + size]
            entries.append((chunk[0][0], chunk[-1][1], " ".join(w[2] for w in chunk)))
        return entries
    return all_words


WHISPER_MODEL_IDS = ("tiny.en", "base.en", "small.en", "medium.en", "large-v3")


def _hf_hub_cache_dir() -> Path:
    import os

    hub_cache = os.environ.get("HF_HUB_CACHE")
    if hub_cache:
        return Path(hub_cache)
    hf_home = os.environ.get("HF_HOME")
    if hf_home:
        return Path(hf_home) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def _is_whisper_model_installed(model_id: str) -> bool:
    cache_dir = _hf_hub_cache_dir()
    candidate = cache_dir / f"models--Systran--faster-whisper-{model_id}"
    return candidate.is_dir()


@app.get("/api/whisper/models")
def whisper_models() -> dict[str, Any]:
    return {
        "models": [
            {
                "id": model_id,
                "installed": _is_whisper_model_installed(model_id),
                "status": "(+)" if _is_whisper_model_installed(model_id) else "(-)",
            }
            for model_id in WHISPER_MODEL_IDS
        ]
    }


def _whisper_cache_path(
    audio_path: Path,
    model_name: str,
    device: str,
    compute_type: str,
    beam_size: int,
) -> Path:
    WHISPER_CACHE.mkdir(parents=True, exist_ok=True)
    stat = audio_path.stat()
    raw = (
        f"{audio_path.name}|{stat.st_size}|{stat.st_mtime_ns}|"
        f"{model_name}|{device}|{compute_type}|{max(1, int(beam_size))}"
    )
    key = sha256(raw.encode("utf-8")).hexdigest()[:24]
    return WHISPER_CACHE / f"{key}.json"


def _get_or_transcribe_whisper(
    audio_path: Path,
    model_name: str,
    device: str,
    compute_type: str,
    beam_size: int,
) -> tuple[list[tuple[float, float, str]], list[list[tuple[float, float, str]]], str, bool]:
    cache_path = _whisper_cache_path(audio_path, model_name, device, compute_type, beam_size)
    if cache_path.is_file():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            all_words = [(float(w[0]), float(w[1]), str(w[2])) for w in data.get("words", [])]
            segment_groups = [
                [(float(w[0]), float(w[1]), str(w[2])) for w in grp]
                for grp in data.get("segments", [])
            ]
            whisper_text = str(data.get("text", " ".join(w[2] for w in all_words)))
            return all_words, segment_groups, whisper_text, True
        except Exception:
            pass

    _ensure_av_open_compat()
    from faster_whisper import WhisperModel

    model = WhisperModel(
        model_name or "tiny.en",
        device=device or "cpu",
        compute_type=compute_type or "float32",
    )
    segments, _ = model.transcribe(
        str(audio_path),
        beam_size=max(1, int(beam_size or 10)),
        language="en",
        word_timestamps=True,
    )
    all_words = []
    segment_groups = []
    for segment in segments:
        group: list[tuple[float, float, str]] = []
        if segment.words:
            for word in segment.words:
                token = word.word.strip()
                if not token:
                    continue
                start = float(word.start)
                end = max(start + 0.05, float(word.end))
                item = (start, end, token)
                all_words.append(item)
                group.append(item)
        else:
            tokens = segment.text.strip().split()
            if tokens:
                seg_start = float(segment.start)
                seg_end = max(seg_start + 0.05, float(segment.end))
                step = (seg_end - seg_start) / len(tokens)
                for idx, token in enumerate(tokens):
                    start = seg_start + idx * step
                    end = max(start + 0.05, seg_start + (idx + 1) * step)
                    item = (start, end, token)
                    all_words.append(item)
                    group.append(item)
        if group:
            segment_groups.append(group)

    whisper_text = " ".join(w[2] for w in all_words)
    try:
        cache_path.write_text(
            json.dumps(
                {
                    "text": whisper_text,
                    "words": [[w[0], w[1], w[2]] for w in all_words],
                    "segments": [
                        [[w[0], w[1], w[2]] for w in grp]
                        for grp in segment_groups
                    ],
                }
            ),
            encoding="utf-8",
        )
    except Exception:
        pass
    return all_words, segment_groups, whisper_text, False


def _align_text_to_whisper_words(
    custom_text: str,
    whisper_words: list[tuple[float, float, str]],
) -> list[tuple[float, float, str]]:
    tokens = custom_text.split()
    if not tokens or not whisper_words:
        return whisper_words
    if len(tokens) == len(whisper_words):
        return [(w[0], w[1], tok) for w, tok in zip(whisper_words, tokens)]

    import difflib

    def _norm(value: str) -> str:
        return re.sub(r"[^\w']+", "", value).lower()

    matcher = difflib.SequenceMatcher(
        a=[_norm(w[2]) for w in whisper_words],
        b=[_norm(tok) for tok in tokens],
    )
    aligned: list[tuple[float, float, str]] = []
    total_end = whisper_words[-1][1]
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for wi, ti in zip(range(i1, i2), range(j1, j2)):
                aligned.append((whisper_words[wi][0], whisper_words[wi][1], tokens[ti]))
        elif tag in ("replace", "insert") and j2 > j1:
            if i2 > i1:
                span_start = whisper_words[i1][0]
                span_end = whisper_words[i2 - 1][1]
            else:
                prev_end = whisper_words[i1 - 1][1] if i1 > 0 else 0.0
                next_start = whisper_words[i1][0] if i1 < len(whisper_words) else total_end
                span_start = prev_end
                span_end = max(span_start + 0.05 * (j2 - j1), next_start)
            count = j2 - j1
            step = max(0.05, (span_end - span_start) / count)
            for offset, ti in enumerate(range(j1, j2)):
                start = span_start + offset * step
                end = max(start + 0.05, span_start + (offset + 1) * step)
                aligned.append((start, end, tokens[ti]))
    return aligned


def _transcribe_word_timestamps(
    audio_path: Path,
    opts: SubtitleOptions,
) -> tuple[list[tuple[float, float, str]], list[list[tuple[float, float, str]]], bool]:
    all_words, segment_groups, _, cached = _get_or_transcribe_whisper(
        audio_path,
        opts.model or "tiny.en",
        opts.device or "cpu",
        opts.compute_type or "float32",
        opts.beam_size or 10,
    )
    return all_words, segment_groups, cached


def _build_ass_animation_tag(
    opts: SubtitleOptions,
    width: int,
    height: int,
    start: float,
    end: float,
) -> str:
    anim = (opts.animation or "none").lower()
    if anim == "none":
        return ""
    dur_ms = max(40, min(1500, int(opts.animation_duration_ms or 150)))
    cue_ms = max(60, round((end - start) * 1000))
    eff_ms = min(dur_ms, max(40, cue_ms // 2))

    if anim == "fade":
        return f"{{\\fad({eff_ms},{eff_ms})}}"
    if anim == "pop":
        half_ms = max(20, eff_ms // 2)
        return (
            f"{{\\fscx75\\fscy75"
            f"\\t(0,{half_ms},\\fscx110\\fscy110)"
            f"\\t({half_ms},{eff_ms},\\fscx100\\fscy100)}}"
        )
    if anim == "slide_up":
        position = (opts.position or "center").lower()
        margin_v = 20 if position == "center" else (140 if height > width else 80)
        x = width // 2
        if position == "top":
            y = margin_v
        elif position == "bottom":
            y = height - margin_v
        else:
            y = height // 2
        offset = max(24, round(height * 0.03))
        return f"{{\\fad({eff_ms},0)\\move({x},{y + offset},{x},{y},0,{eff_ms})}}"
    if anim == "zoom":
        return f"{{\\fscx85\\fscy85\\t(0,{cue_ms},\\fscx108\\fscy108)}}"
    return ""


def _pick_contrast_colors(rgb: tuple[float, float, float]) -> tuple[str, str]:
    import colorsys

    r, g, b = (max(0.0, min(255.0, float(c))) / 255.0 for c in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    stroke_hex = "#FFFFFF" if l >= 0.55 else "#000000"

    if s < 0.12:
        fg_hex = "#111111" if l >= 0.55 else "#FFFFFF"
        return fg_hex, stroke_hex

    comp_h = (h + 0.5) % 1.0
    comp_s = max(0.82, min(1.0, s))
    comp_l = 0.28 if l >= 0.55 else 0.72
    cr, cg, cb = colorsys.hls_to_rgb(comp_h, comp_l, comp_s)
    fg_hex = f"#{round(cr * 255):02X}{round(cg * 255):02X}{round(cb * 255):02X}"
    return fg_hex, stroke_hex


def _adjust_palette_color_for_bg(
    palette_hex: str,
    bg_rgb: tuple[float, float, float],
) -> tuple[str, str]:
    import colorsys

    br, bg, bb = (max(0.0, min(255.0, float(c))) / 255.0 for c in bg_rgb)
    _, bg_l, _ = colorsys.rgb_to_hls(br, bg, bb)
    stroke_hex = "#FFFFFF" if bg_l >= 0.55 else "#000000"

    value = (palette_hex or "#ffffff").strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        value = "ffffff"
    try:
        pr = int(value[0:2], 16) / 255.0
        pg = int(value[2:4], 16) / 255.0
        pb = int(value[4:6], 16) / 255.0
    except ValueError:
        pr, pg, pb = 1.0, 1.0, 1.0

    ph, pl, ps = colorsys.rgb_to_hls(pr, pg, pb)
    if ps < 0.08:
        # Neutral palette color (white/black/gray): snap to strong light/dark contrast.
        fg_hex = "#111111" if bg_l >= 0.55 else "#FFFFFF"
        return fg_hex, stroke_hex

    target_l = min(pl, 0.30) if bg_l >= 0.55 else max(pl, 0.70)
    target_s = max(0.78, min(1.0, ps))
    cr, cg, cb = colorsys.hls_to_rgb(ph, target_l, target_s)
    fg_hex = f"#{round(cr * 255):02X}{round(cg * 255):02X}{round(cb * 255):02X}"
    return fg_hex, stroke_hex


def _generate_auto_palette(cue_colors: list[tuple[float, float, float]]) -> list[str]:
    import colorsys

    if not cue_colors:
        return ["#FFFFFF", "#FFE600", "#00F0FF"]
    avg_r = sum(c[0] for c in cue_colors) / len(cue_colors)
    avg_g = sum(c[1] for c in cue_colors) / len(cue_colors)
    avg_b = sum(c[2] for c in cue_colors) / len(cue_colors)
    h, l, s = colorsys.rgb_to_hls(avg_r / 255.0, avg_g / 255.0, avg_b / 255.0)

    if s < 0.12:
        if l >= 0.55:
            return ["#111111", "#D90429", "#0057D9"]
        return ["#FFFFFF", "#FFE600", "#00F0FF"]

    comp_h = (h + 0.5) % 1.0
    target_l = 0.28 if l >= 0.55 else 0.72
    target_s = max(0.85, min(1.0, s))
    palette: list[str] = []
    # Split-complementary triad centered on the complementary hue.
    for offset in (0.0, 0.10, -0.10):
        cr, cg, cb = colorsys.hls_to_rgb((comp_h + offset) % 1.0, target_l, target_s)
        palette.append(f"#{round(cr * 255):02X}{round(cg * 255):02X}{round(cb * 255):02X}")
    return palette


def _sample_average_colors_for_cues(
    background_path: Path,
    entries: list[tuple[float, float, str]],
    position: str,
) -> list[tuple[float, float, float]]:
    if not entries or not background_path.is_file():
        return [(128.0, 128.0, 128.0) for _ in entries]
    try:
        import math
        from moviepy.editor import VideoFileClip

        clip = VideoFileClip(str(background_path), audio=False)
        duration = max(0.001, float(clip.duration or 0.001))
        pos = (position or "center").lower()
        colors: list[tuple[float, float, float]] = []
        for start, end, _ in entries:
            span = max(0.0, float(end) - float(start))
            sample_count = max(1, min(6, math.ceil(span * 4)))
            if sample_count == 1:
                times = [float(start) + span * 0.5]
            else:
                step = span / sample_count
                times = [float(start) + (i + 0.5) * step for i in range(sample_count)]

            r_sum = g_sum = b_sum = 0.0
            for raw_t in times:
                t = raw_t % duration
                frame = clip.get_frame(t)
                h = frame.shape[0]
                if pos == "top":
                    band = frame[: max(1, h // 3), ::16, :3]
                elif pos == "bottom":
                    band = frame[max(0, (2 * h) // 3) :, ::16, :3]
                else:
                    band = frame[h // 3 : max(h // 3 + 1, (2 * h) // 3), ::16, :3]
                avg = band[::16].mean(axis=(0, 1))
                r_sum += float(avg[0])
                g_sum += float(avg[1])
                b_sum += float(avg[2])

            n = float(len(times))
            colors.append((r_sum / n, g_sum / n, b_sum / n))
        clip.close()
        return colors
    except Exception:
        return [(0.0, 0.0, 0.0) for _ in entries]


def _build_ass_color_override(fg_hex: str, stroke_hex: str | None = None) -> str:
    fg_ass = _hex_to_ass_color(fg_hex, alpha=0).replace("&H00", "&H")
    if stroke_hex:
        stroke_ass = _hex_to_ass_color(stroke_hex, alpha=0).replace("&H00", "&H")
        return f"{{\\1c{fg_ass}&\\3c{stroke_ass}&}}"
    return f"{{\\1c{fg_ass}&}}"


def _normalize_subtitle_timings(
    entries: list[tuple[float, float, str]],
    max_duration: float | None = None,
    min_dur: float = 0.12,
) -> list[tuple[float, float, str]]:
    if not entries:
        return []

    items = [[max(0.0, float(s)), max(0.0, float(e)), text] for s, e, text in entries]
    if max_duration is not None and max_duration > 0:
        for item in items:
            item[0] = min(item[0], max(0.0, max_duration - 0.05))
            item[1] = min(item[1], max_duration)

    # First pass: ensure every entry has start <= end and zero overlap with next.
    for i in range(len(items) - 1):
        curr_s, curr_e, _ = items[i]
        next_s, next_e, _ = items[i + 1]
        if curr_e > next_s:
            # Overlap: try to give both cues readable durations without colliding.
            curr_dur = curr_e - curr_s
            next_dur = next_e - next_s
            if curr_dur < min_dur and next_dur > min_dur:
                # Borrow just enough from the start of the next cue.
                needed = min(min_dur - curr_dur, next_dur - min_dur)
                items[i][1] = curr_s + curr_dur + needed
                items[i + 1][0] = items[i][1]
            else:
                items[i][1] = next_s
                if items[i][1] < items[i][0]:
                    items[i][1] = items[i][0]
        elif next_s - curr_s < min_dur and curr_e - curr_s < min_dur and next_e - next_s > min_dur * 2:
            # Zero-length word touching the next word: borrow a small slice.
            target_end = min(curr_s + min_dur, next_e - min_dur)
            if target_end > items[i][1]:
                items[i][1] = target_end
                items[i + 1][0] = max(items[i + 1][0], target_end)

    # Second pass: handle any remaining zero-duration cues by borrowing from the previous cue.
    for i in range(1, len(items)):
        curr_s, curr_e, _ = items[i]
        prev_s, prev_e, _ = items[i - 1]
        if curr_e - curr_s < min_dur and prev_e - prev_s > min_dur * 2:
            needed = min(min_dur - (curr_e - curr_s), (prev_e - prev_s) - min_dur)
            new_start = curr_s - needed
            items[i - 1][1] = min(prev_e, new_start)
            items[i][0] = new_start

    # Final strict non-overlap clamp & rounding safety (centisecond precision for ASS).
    result: list[tuple[float, float, str]] = []
    for i, (s, e, text) in enumerate(items):
        s_cs = round(s * 100) / 100.0
        e_cs = round(e * 100) / 100.0
        if i > 0 and s_cs < result[-1][1]:
            s_cs = result[-1][1]
        if e_cs <= s_cs:
            e_cs = s_cs + 0.05
        if max_duration is not None and max_duration > 0:
            e_cs = min(e_cs, round(max_duration * 100) / 100.0)
        result.append((s_cs, e_cs, text))

    # Ensure rounding didn't re-introduce an overlap with the next cue.
    for i in range(len(result) - 1):
        s, e, text = result[i]
        next_s = result[i + 1][0]
        if e > next_s:
            result[i] = (s, next_s, text)

    return result


def _build_ass_file(
    entries: list[tuple[float, float, str]],
    width: int,
    height: int,
    opts: SubtitleOptions,
    output_path: Path,
    background_path: Path | None = None,
    max_duration: float | None = None,
) -> None:
    entries = _normalize_subtitle_timings(entries, max_duration=max_duration)
    font_name = (opts.font or "Arial").replace(",", " ").strip() or "Arial"
    font_size = max(12, min(200, int(opts.font_size or 64)))
    position = (opts.position or "center").lower()
    alignment = {"top": 8, "center": 5, "bottom": 2}.get(position, 5)
    margin_v = 20 if position == "center" else (140 if height > width else 80)
    margin_lr = 60

    transparent_bg = bool(opts.transparent_background or opts.auto_color)
    primary_color = _hex_to_ass_color(opts.foreground, alpha=0)
    if transparent_bg:
        border_style = 1
        if opts.transparent_stroke and not opts.auto_color:
            outline_width = 0.0
            outline_color = _hex_to_ass_color(opts.stroke_color, alpha=255)
        else:
            outline_width = max(2.0 if opts.auto_color else 0.0, float(opts.stroke_width or 0))
            outline_color = _hex_to_ass_color(opts.stroke_color, alpha=0)
        back_color = _hex_to_ass_color("#000000", alpha=255)
    else:
        border_style = 3
        outline_width = max(6.0, float(opts.stroke_width or 0))
        outline_color = _hex_to_ass_color(opts.background, alpha=0)
        back_color = _hex_to_ass_color(opts.background, alpha=0)

    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{font_name},{font_size},{primary_color},{primary_color},{outline_color},{back_color},1,0,0,0,100,100,0,0,{border_style},{outline_width:.1f},0,{alignment},{margin_lr},{margin_lr},{margin_v},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    cue_colors: list[tuple[float, float, float]] = []
    need_bg_sample = (opts.auto_color or opts.auto_palette) and background_path is not None
    if need_bg_sample and background_path is not None:
        cue_colors = _sample_average_colors_for_cues(background_path, entries, position)

    if opts.auto_palette:
        palette = _generate_auto_palette(cue_colors)
    else:
        palette = [c.strip() for c in (opts.palette or []) if c and c.strip()]

    lines = [header]
    for idx, (start, end, text) in enumerate(entries):
        cleaned = _escape_ass_text(text)
        if not cleaned:
            continue
        color_tag = ""
        has_bg = idx < len(cue_colors)
        if opts.cycle_colors and palette:
            base_hex = palette[idx % len(palette)]
            if opts.auto_color and has_bg:
                fg_hex, stroke_hex = _adjust_palette_color_for_bg(base_hex, cue_colors[idx])
                color_tag = _build_ass_color_override(fg_hex, stroke_hex)
            else:
                color_tag = _build_ass_color_override(base_hex)
        elif opts.auto_color and has_bg:
            fg_hex, stroke_hex = _pick_contrast_colors(cue_colors[idx])
            color_tag = _build_ass_color_override(fg_hex, stroke_hex)
        elif opts.auto_palette and palette:
            color_tag = _build_ass_color_override(palette[idx % len(palette)])
        anim_tag = _build_ass_animation_tag(opts, width, height, start, end)
        lines.append(
            f"Dialogue: 0,{_format_ass_timestamp(start)},{_format_ass_timestamp(end)},Default,,0,0,0,,{anim_tag}{color_tag}{cleaned}"
        )

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


PREFERRED_VIDEO_CODECS: list[tuple[str, str]] = [
    ("libx264", "H.264 (libx264) — recommended"),
    ("libx265", "H.265 / HEVC (libx265)"),
    ("libvpx-vp9", "VP9 (libvpx-vp9)"),
    ("libaom-av1", "AV1 (libaom-av1)"),
    ("h264_nvenc", "H.264 NVENC (hardware)"),
    ("hevc_nvenc", "H.265 NVENC (hardware)"),
    ("av1_nvenc", "AV1 NVENC (hardware)"),
    ("h264_qsv", "H.264 QuickSync (hardware)"),
    ("hevc_qsv", "H.265 QuickSync (hardware)"),
    ("h264_amf", "H.264 AMF (hardware)"),
    ("hevc_amf", "H.265 AMF (hardware)"),
    ("mpeg4", "MPEG-4 (mpeg4)"),
]

PREFERRED_AUDIO_CODECS: list[tuple[str, str]] = [
    ("aac", "AAC (aac) — recommended"),
    ("libopus", "Opus (libopus)"),
    ("libmp3lame", "MP3 (libmp3lame)"),
    ("flac", "FLAC (flac)"),
    ("ac3", "AC-3 (ac3)"),
    ("eac3", "E-AC-3 (eac3)"),
    ("libvorbis", "Vorbis (libvorbis)"),
    ("pcm_s16le", "PCM 16-bit (pcm_s16le)"),
]

LEGACY_CODEC_ALIASES = {
    "h264": "libx264",
    "h265": "libx265",
    "vp9": "libvpx-vp9",
    "av1": "libaom-av1",
}


def _list_ffmpeg_encoders() -> tuple[set[str], set[str]]:
    import imageio_ffmpeg

    result = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    video: set[str] = set()
    audio: set[str] = set()
    for line in result.stdout.splitlines():
        s = line.strip()
        if len(s) > 8 and s[0] in ("V", "A"):
            parts = s.split()
            if len(parts) >= 2:
                if s[0] == "V":
                    video.add(parts[1])
                else:
                    audio.add(parts[1])
    return video, audio


@app.get("/api/render/codecs")
def render_codecs() -> dict[str, Any]:
    try:
        avail_video, avail_audio = _list_ffmpeg_encoders()
    except Exception as exc:
        return {
            "video_codecs": [
                {"id": "libx264", "label": "H.264 (libx264) — recommended"},
                {"id": "libx265", "label": "H.265 / HEVC (libx265)"},
                {"id": "libvpx-vp9", "label": "VP9 (libvpx-vp9)"},
            ],
            "audio_codecs": [
                {"id": "aac", "label": "AAC (aac) — recommended"},
                {"id": "libmp3lame", "label": "MP3 (libmp3lame)"},
                {"id": "libopus", "label": "Opus (libopus)"},
            ],
            "recommended": {
                "video": "libx264",
                "audio": "aac",
                "note": "Recommended: libx264 + aac for best compatibility across browsers, phones, TikTok/Reels/Shorts, and YouTube.",
            },
            "error": str(exc),
        }

    video_list = [
        {"id": cid, "label": label}
        for cid, label in PREFERRED_VIDEO_CODECS
        if cid in avail_video
    ]
    audio_list = [
        {"id": cid, "label": label}
        for cid, label in PREFERRED_AUDIO_CODECS
        if cid in avail_audio
    ]
    return {
        "video_codecs": video_list,
        "audio_codecs": audio_list,
        "recommended": {
            "video": "libx264" if "libx264" in avail_video else (video_list[0]["id"] if video_list else "libx264"),
            "audio": "aac" if "aac" in avail_audio else (audio_list[0]["id"] if audio_list else "aac"),
            "note": "Recommended: libx264 + aac for best compatibility across browsers, phones, TikTok/Reels/Shorts, and YouTube.",
        },
    }


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    return cleaned or "video"


def _resolve_render_output_path(payload: RenderStart, job_id: str) -> Path:
    base_dir = (
        Path(payload.output_dir).expanduser()
        if payload.output_dir and payload.output_dir.strip()
        else (DATA_ROOT / "renders")
    )
    if not base_dir.is_absolute():
        base_dir = (ROOT / base_dir).resolve()
    else:
        base_dir = base_dir.resolve()
    template = (payload.filename_template or "").strip()
    if not template:
        return base_dir / f"{job_id}.mp4"
    now = datetime.now()
    safe_project = _sanitize_filename(payload.project_name or "project")
    stem = (
        template
        .replace("{project}", safe_project)
        .replace("{date}", now.strftime("%Y-%m-%d"))
        .replace("{time}", now.strftime("%H-%M-%S"))
        .replace("{job_id}", job_id[:8])
        .replace("{orientation}", payload.orientation or "portrait")
    )
    if stem.lower().endswith(".mp4"):
        stem = stem[:-4]
    return base_dir / f"{_sanitize_filename(stem)}.mp4"


def _unique_output_path(path: Path) -> Path:
    if not path.exists():
        return path
    idx = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{idx}{path.suffix}")
        if not candidate.exists():
            return candidate
        idx += 1


def run_render(job_id: str, payload: RenderStart, output_override: Path | None = None) -> None:
    try:
        import imageio_ffmpeg
        from moviepy.editor import AudioFileClip

        background = Path(payload.background_path).resolve()
        audio = Path(payload.audio_path).resolve()
        if not background.is_file():
            render_jobs[job_id].update(status="error", error="Background file not found")
            return
        if not audio.is_file():
            render_jobs[job_id].update(status="error", error="Voice file not found")
            return

        audio_clip = AudioFileClip(str(audio))
        duration = audio_clip.duration
        audio_clip.close()
        codec = LEGACY_CODEC_ALIASES.get(payload.codec, payload.codec) or "libx264"
        audio_codec = payload.audio_codec or "aac"
        crf = {"draft": "28", "standard": "23", "high": "18"}[payload.quality]
        width, height = ((1080, 1920) if payload.orientation == "portrait" else (1920, 1080))
        output = (output_override or _resolve_render_output_path(payload, job_id)).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)

        vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
        log: list[str] = []
        ass_path: Path | None = None

        if payload.subtitles and payload.subtitles.enabled:
            log.append("Loading Whisper subtitle timestamps...")
            render_jobs[job_id].update(status="running", progress=0, log=list(log))
            all_words, segment_groups, cached = _transcribe_word_timestamps(audio, payload.subtitles)
            log.append(
                "Using cached Whisper timestamps."
                if cached
                else "Transcribed and cached Whisper timestamps."
            )
            subtitle_words = all_words
            subtitle_segments = segment_groups
            if payload.subtitles.text and payload.subtitles.text.strip():
                aligned = _align_text_to_whisper_words(payload.subtitles.text.strip(), all_words)
                if aligned:
                    subtitle_words = aligned
                    if len(aligned) == len(all_words):
                        idx = 0
                        rebuilt_segments = []
                        for grp in segment_groups:
                            rebuilt_segments.append(aligned[idx : idx + len(grp)])
                            idx += len(grp)
                        subtitle_segments = rebuilt_segments
                    else:
                        subtitle_segments = []
            entries = _group_subtitle_words(
                subtitle_words,
                subtitle_segments,
                payload.subtitles.grouping,
                payload.subtitles.words_per_group,
            )
            if entries:
                ass_path = output.with_suffix(".ass")
                _build_ass_file(
                    entries,
                    width,
                    height,
                    payload.subtitles,
                    ass_path,
                    background_path=background,
                    max_duration=duration,
                )
                vf = f"{vf},ass={ass_path.name}"
                log.append(f"Generated {len(entries)} subtitle cues.")
            else:
                log.append("No speech detected for subtitles; continuing without subtitles.")

        log.append("Starting FFmpeg render...")
        render_jobs[job_id].update(status="running", progress=0, log=list(log))
        command = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-stream_loop", "-1", "-i", str(background),
            "-i", str(audio),
            "-t", str(duration),
            "-vf", vf,
            "-c:v", codec,
        ]
        if codec in ("libx264", "libx265", "libvpx-vp9", "libaom-av1"):
            command.extend(["-crf", crf])
        if codec in ("libx264", "libx265"):
            command.extend(["-preset", "ultrafast" if payload.quality == "draft" else "medium"])
        command.extend([
            "-c:a", audio_codec,
            "-shortest",
            "-progress", "pipe:1",
            "-nostats",
            "-y", str(output),
        ])
        stderr_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            text=True,
            cwd=str(output.parent),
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
        if ass_path is not None and not payload.keep_ass_file:
            ass_path.unlink(missing_ok=True)
        stderr_file.seek(0)
        verbose_lines = [line.rstrip() for line in stderr_file.readlines()[-30:] if line.rstrip()]
        stderr_file.close()
        render_jobs[job_id]["log"] = (render_jobs[job_id].get("log") or [])[-10:] + verbose_lines[-20:]
        if process.returncode == 0:
            render_jobs[job_id].update(status="done", progress=100, output=str(output))
            if payload.project_id:
                try:
                    with connect() as connection:
                        exists = connection.execute(
                            "SELECT id FROM projects WHERE id = ?",
                            (payload.project_id,),
                        ).fetchone()
                        if exists is not None:
                            row = connection.execute(
                                "SELECT COALESCE(MAX(version), 0) + 1 AS next_ver FROM artifacts WHERE project_id = ? AND stage = 'render'",
                                (payload.project_id,),
                            ).fetchone()
                            next_ver = int(row["next_ver"]) if row else 1
                            connection.execute(
                                """
                                INSERT INTO artifacts (
                                    id, project_id, stage, kind, path, version, metadata_json, created_at
                                ) VALUES (?, ?, 'render', 'video', ?, ?, ?, ?)
                                """,
                                (
                                    str(uuid.uuid4()),
                                    payload.project_id,
                                    str(output),
                                    next_ver,
                                    json.dumps({
                                        "codec": codec,
                                        "audio_codec": audio_codec,
                                        "quality": payload.quality,
                                        "orientation": payload.orientation,
                                        "filename": output.name,
                                    }),
                                    utc_now(),
                                ),
                            )
                except Exception:
                    pass
        else:
            render_jobs[job_id].update(status="error", error="\n".join(verbose_lines[-10:]) or "Render failed")
    except Exception as exc:
        log = list(render_jobs[job_id].get("log") or [])
        log.append(f"Render error: {exc}")
        render_jobs[job_id].update(status="error", error=str(exc), log=log)


@app.post("/api/render/start")
def start_render(payload: RenderStart) -> dict[str, Any]:
    job_id = str(uuid.uuid4())
    target_path = _resolve_render_output_path(payload, job_id)
    if target_path.exists() and payload.filename_template.strip():
        if payload.on_conflict == "rename":
            target_path = _unique_output_path(target_path)
        elif payload.on_conflict != "overwrite":
            return {
                "conflict": True,
                "existing_path": str(target_path),
                "suggested_path": str(_unique_output_path(target_path)),
            }
    render_jobs[job_id] = {
        "status": "queued",
        "progress": 0,
        "output": None,
        "target_path": str(target_path),
        "error": None,
        "log": [],
    }
    thread = threading.Thread(target=run_render, args=(job_id, payload, target_path), daemon=True)
    thread.start()
    return {"job_id": job_id, "output_path": str(target_path)}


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
        all_words, _, whisper_text, cached = _get_or_transcribe_whisper(
            voice,
            payload.model,
            payload.device,
            payload.compute_type,
            payload.beam_size,
        )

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
            "cached": cached,
            "word_count": len(all_words),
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


CACHE_DIRS: dict[str, Path] = {
    "voice": VOICE_CACHE,
    "background": BACKGROUND_CACHE,
    "preview": PREVIEW_CACHE,
    "reddit_card": CARD_CACHE,
    "whisper": WHISPER_CACHE,
    "renders": DATA_ROOT / "renders",
}


@app.get("/api/cache/stats")
def cache_stats() -> dict[str, Any]:
    stats = []
    total_bytes = 0
    for kind, directory in CACHE_DIRS.items():
        directory.mkdir(parents=True, exist_ok=True)
        files = [p for p in directory.iterdir() if p.is_file()]
        size_bytes = sum(p.stat().st_size for p in files)
        total_bytes += size_bytes
        stats.append({
            "kind": kind,
            "path": str(directory),
            "files": len(files),
            "bytes": size_bytes,
        })
    return {"caches": stats, "total_bytes": total_bytes}


@app.post("/api/cache/clear")
def cache_clear(payload: CacheClear) -> dict[str, Any]:
    directory = CACHE_DIRS.get(payload.kind)
    if directory is None:
        raise HTTPException(status_code=404, detail="Unknown cache category")
    deleted = 0
    freed = 0
    if directory.is_dir():
        for path in directory.iterdir():
            if path.is_file():
                try:
                    size = path.stat().st_size
                    path.unlink(missing_ok=True)
                    deleted += 1
                    freed += size
                except OSError:
                    pass
    return {"kind": payload.kind, "deleted": deleted, "freed_bytes": freed}


@app.get("/api/health/details")
def health_details() -> dict[str, Any]:
    ffmpeg_path = None
    ffmpeg_ok = False
    try:
        import imageio_ffmpeg

        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        ffmpeg_ok = bool(ffmpeg_path and Path(ffmpeg_path).is_file())
    except Exception:
        pass

    piper_installed: list[str] = []
    try:
        from voices.piper import PiperTTS

        piper_installed = [item["name"] for item in PiperTTS(" ").list_installed_voices()]
    except Exception:
        pass

    kokoro_installed = (
        Path.home() / ".cache" / "huggingface" / "hub" / "models--hexgrad--Kokoro-82M"
    ).exists()

    return {
        "ffmpeg": {"ok": ffmpeg_ok, "path": ffmpeg_path},
        "whisper_models": whisper_models()["models"],
        "piper_installed": piper_installed,
        "kokoro_installed": kokoro_installed,
        "default_background": str(ROOT / "MinecraftVid.mp4"),
        "default_background_exists": (ROOT / "MinecraftVid.mp4").is_file(),
        "default_output_dir": str(DATA_ROOT / "renders"),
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
    import sys

    fonts: set[str] = set()
    if sys.platform == "win32":
        try:
            import winreg

            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(
                        root,
                        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts",
                    ) as key:
                        for i in range(winreg.QueryInfoKey(key)[1]):
                            raw_name = winreg.EnumValue(key, i)[0]
                            cleaned = re.sub(
                                r"\s*\((?:TrueType|OpenType|All res)\)\s*$",
                                "",
                                raw_name,
                                flags=re.I,
                            )
                            cleaned = re.sub(
                                r"\s+(?:Bold Italic|Bold|Italic|Regular|Light|Medium|Semibold|SemiBold|Black|Thin|Extrabold|ExtraBold|Condensed)\s*$",
                                "",
                                cleaned,
                                flags=re.I,
                            )
                            for part in cleaned.split("&"):
                                part = part.strip()
                                if part and not part.startswith("@"):
                                    fonts.add(part)
                except OSError:
                    pass
        except Exception:
            pass

    if not fonts:
        try:
            result = subprocess.run(
                ["fc-list", ":", "family"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    for part in line.split(","):
                        part = part.strip()
                        if part:
                            fonts.add(part)
        except Exception:
            pass

    if not fonts:
        try:
            import moviepy.editor as moviepy_editor

            fonts.update(moviepy_editor.TextClip.list("font"))
        except Exception as exc:
            return {"fonts": ["Arial", "Courier New", "Georgia", "Impact", "Verdana"], "error": str(exc)}

    return {"fonts": sorted(fonts, key=str.lower)}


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
            raw_subreddits = payload.subreddits.strip() or config["content"]["subreddits"]
            configured = [
                item.strip().replace("r/", "")
                for item in raw_subreddits.split("+")
                if item.strip()
            ]
            sort_by = payload.sort_by.strip() or config["content"]["sort_by"]
            sub_limit = int(payload.submission_limit or config["content"]["submission_limit"] or 20)
            use_multi = (
                payload.use_multiple_subreddits
                if payload.use_multiple_subreddits is not None
                else config["content"]["use_multiple_subreddits"].lower() == "true"
            )
            subreddit = payload.subreddit.strip().replace("r/", "") if payload.subreddit.strip() else ""
            if subreddit:
                reddit.getSubmissionSubreddit(
                    subreddit,
                    Sortby=sort_by,
                    limit=sub_limit,
                )
            else:
                if not configured:
                    raise HTTPException(
                        status_code=400,
                        detail="No subreddits are configured.",
                    )
                subreddit_object = reddit.getRandomSubreddit(
                    List=configured,
                    UseMulti=use_multi,
                )
                reddit.getSubmissionSubreddit(
                    subreddit_object,
                    Sortby=sort_by,
                    limit=sub_limit,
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


@app.get("/api/projects/{project_id}/renders")
def list_project_renders(project_id: str) -> dict[str, Any]:
    with connect() as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        rows = connection.execute(
            """
            SELECT * FROM artifacts
            WHERE project_id = ? AND stage = 'render' AND kind = 'video'
            ORDER BY created_at DESC
            """,
            (project_id,),
        ).fetchall()
    renders = []
    for row in rows:
        item = row_to_artifact(row)
        p = Path(item["path"])
        item["exists"] = p.is_file()
        item["size_bytes"] = p.stat().st_size if p.is_file() else 0
        item["filename"] = item["metadata"].get("filename") or p.name
        renders.append(item)
    return {"renders": renders}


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
