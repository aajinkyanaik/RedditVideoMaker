from __future__ import annotations

import configparser
import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = Path(__file__).resolve().parent
DATA_ROOT = BACKEND_ROOT / ".data"
CONFIG_PATH = DATA_ROOT / "backend.ini"


DEFAULTS: dict[str, dict[str, str]] = {
    "general": {
        "output_name": "RedditVideo",
        "output_directory": "GeneratedVideos",
    },
    "content": {
        "subreddits": (
            "AskReddit+nosleep+tifu+relationship_advice+AmItheAsshole"
            "+UnresolvedMysteries+humansoflatecapitalism"
        ),
        "post_url": "",
        "use_multiple_subreddits": "true",
        "title_only": "false",
        "sort_by": "hot",
        "submission_limit": "20",
    },
    "tts": {
        "voice_backend": "pyttsx3",
        "voice_model": "",
        "tiktok_voice": "en_uk_003",
        "tts_repeats": "1",
        "pyttsx3_rate": "200",
        "pyttsx3_voice_id": "",
    },
    "background": {
        "youtube_url": "https://www.youtube.com/watch?v=n_Dv4JMiwK8",
        "background_file": "MinecraftVid.mp4",
        "resolution": "720p",
    },
    "whisper": {
        "model": "tiny.en",
        "device": "cpu",
        "compute_type": "float32",
        "beam_size": "10",
    },
    "subtitles": {
        "font": "Source-Sans-Pro-Black",
        "color": "cyan",
        "stroke_color": "black",
        "stroke_width": "1.5",
    },
    "render": {
        "height": "1080",
        "fps": "30",
        "threads": "0",
        "audio_codec": "aac",
        "video_codec": "libx264",
    },
}


REQUIRED_MODULES = {
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "praw": "praw",
    "dotenv": "python-dotenv",
    "moviepy": "moviepy",
    "faster_whisper": "faster-whisper",
    "imageio_ffmpeg": "imageio-ffmpeg",
    "yt_dlp": "yt-dlp",
    "requests": "requests",
}


def ensure_data_directory() -> None:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)


def read_config() -> dict[str, dict[str, str]]:
    ensure_data_directory()
    parser = configparser.ConfigParser()
    if CONFIG_PATH.is_file():
        parser.read(CONFIG_PATH, encoding="utf-8")

    result: dict[str, dict[str, str]] = {}
    for section, values in DEFAULTS.items():
        result[section] = {}
        for key, default in values.items():
            result[section][key] = parser.get(section, key, fallback=default)
    return result


def defaults_config() -> dict[str, dict[str, str]]:
    return {section: dict(values) for section, values in DEFAULTS.items()}


def write_config(values: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    ensure_data_directory()
    parser = configparser.ConfigParser()
    for section, defaults in DEFAULTS.items():
        parser[section] = {
            key: values.get(section, {}).get(key, default)
            for key, default in defaults.items()
        }
    with CONFIG_PATH.open("w", encoding="utf-8") as config_file:
        parser.write(config_file)
    return read_config()


def dependency_status() -> dict[str, Any]:
    modules = {}
    missing = []
    for import_name, package_name in REQUIRED_MODULES.items():
        available = importlib.util.find_spec(import_name) is not None
        modules[package_name] = available
        if not available:
            missing.append(package_name)

    offline_tts = any(
        importlib.util.find_spec(name) is not None
        for name in ("pyttsx3", "piper_tts", "kokoro")
    )
    return {
        "python": sys.version,
        "modules": modules,
        "missing": sorted(set(missing)),
        "offline_tts_available": offline_tts,
        "requirements_file": str(ROOT / "requirements.txt"),
        "backend_requirements_file": str(BACKEND_ROOT / "requirements.txt"),
    }


def install_requirements() -> dict[str, Any]:
    pip_probe = subprocess.run(
        [sys.executable, "-m", "pip", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if pip_probe.returncode != 0:
        ensurepip = subprocess.run(
            [sys.executable, "-m", "ensurepip", "--upgrade"],
            capture_output=True,
            text=True,
            check=False,
        )
        if ensurepip.returncode != 0:
            return {
                "ok": False,
                "status": dependency_status(),
                "output": ensurepip.stdout + ensurepip.stderr,
            }

    commands = [
        [sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
        [sys.executable, "-m", "pip", "install", "-r", str(BACKEND_ROOT / "requirements.txt")],
    ]
    output = []
    for command in commands:
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        output.append(completed.stdout + completed.stderr)
        if completed.returncode != 0:
            return {
                "ok": False,
                "status": dependency_status(),
                "output": "\n".join(output),
            }
    return {"ok": True, "status": dependency_status(), "output": "\n".join(output)}


if __name__ == "__main__":
    ensure_data_directory()
    write_config(read_config())
    print(dependency_status())
