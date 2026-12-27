# RedditVideoMaker

## Combined GUI launcher

From the project root, run:

```powershell
python start_gui.py
```

This starts the local FastAPI backend and Svelte frontend together. Press Ctrl+C
or close the launcher to stop both servers.

The GUI runs at `http://127.0.0.1:5173/` and uses the backend at
`http://127.0.0.1:8000/`. The launcher requires the project `.venv`, Node.js,
and frontend dependencies (`frontend/node_modules`). If frontend dependencies
are not installed yet:

```powershell
cd frontend
npm.cmd install
cd ..
python start_gui.py
```

The GUI and CLI/TUI remain separate entry points: `start_gui.py`/the GUI uses
the existing Python pipeline where possible, while `main.py`, `premain.py`,
and `configure.py` remain available for their standalone workflows.

RedditVideoMaker is an interactive Windows desktop application that turns Reddit posts into narrated, subtitled short-form videos. It combines Reddit post retrieval, text editing, speech synthesis, background footage, Whisper transcription, and MoviePy rendering in a single Python pipeline.

## GUI and backend layout

- `frontend/` — Svelte + Vite modular project/stage interface.
- `backend/` — local FastAPI API, SQLite/project state, setup, and media job endpoints.
- `backend/.data/` — local runtime configuration, database, and cached artifacts (gitignored).
- `GeneratedVoices/` — generated voice output grouped by backend (gitignored).
- `start_gui.py` — starts and shuts down FastAPI and Vite together.

## Features

### Reddit content selection

- Authenticate with Reddit through PRAW 8 using a Reddit script application.
- Select a subreddit by name or use a random subreddit.
- Combine multiple subreddits into a subreddit multi-query.
- Use posts from hot, controversial, new, rising, top, or random listings.
- Load a specific post directly by Reddit URL.
- Retrieve post metadata including title, score, comment count, author, NSFW status, body, permalink, and moderation/sticky status.
- Skip sticky/moderation posts and submissions that do not have the requested text.
- Preview and reroll submissions from the terminal.
- Support title-only or title-and-body narration modes.
- Normalize common AITA abbreviations and curly apostrophes for narration.

### Narration and text editing

- Open narration text in VS Code for manual review and editing.
- Generate narration with:
  - TikTok TTS voices (including supported English US, UK, and Australian voices);
  - Google Translate TTS; or
  - local pyttsx3 text-to-speech;
  - Piper neural TTS with an explicitly selected local voice model.
- Discover the downloadable Piper voice catalog or locally installed Piper voice/model pairs.
- Generate multiple copies/repeats of TTS output.
- Choose a local TTS voice and speaking rate.
- Generate all configured TikTok voices and select one afterward.
- Retry failed TikTok TTS requests.
- Select a generated voice track at runtime.

### Background video

- Download a Minecraft parkour background with yt-dlp.
- Replace PyTube's previously unstable YouTube workflow.
- Reuse an existing background file instead of downloading it again.
- Choose an output resolution and requested MP4 height.
- Use Node.js for yt-dlp YouTube JavaScript extraction when available.
- Select a random source segment long enough for the generated narration.

### Speech transcription and subtitles

- Export the selected narration track as a temporary MP3.
- Transcribe it with faster-whisper and word timestamps.
- Use Whisper's `large-v3` model on CPU.
- Create a subtitle reference file for manual review.
- Parse timestamped words into timed subtitle entries.
- Render word clips with configurable text color and outline.

### Video rendering

- Crop the background to a tall, vertical 9:16-style frame.
- Resize the rendered video to 1080-pixel height.
- Overlay timed word subtitles.
- Attach the selected TTS audio track.
- Export MP4 files with AAC audio and H.264 video.
- Write outputs to `GeneratedVideos/`.
- Report render and total script execution times.

### Reliability and setup

- Run a standard-library network preflight before the main flow and network-backed components.
- Report clear missing-configuration errors for Reddit credentials.
- Load Reddit credentials from `RedditClient.env`.
- Use the FFmpeg bundled with imageio-ffmpeg/MoviePy instead of requiring a separate system FFmpeg installation.
- Include setup and dependency manifests for Windows/Python environments.

## Requirements

- Windows is the primary supported platform.
- Python 3.10-3.12 is recommended. Python 3.13/3.14 may not have compatible wheels for every dependency.
- The FFmpeg copy bundled with imageio-ffmpeg/MoviePy.
- Node.js for yt-dlp YouTube JavaScript extraction when YouTube requires it.
- VS Code's `code` command available on `PATH` for the interactive text-editing steps.
- A Reddit script application and valid PRAW credentials.
- Network access for Reddit, YouTube/yt-dlp, hosted TikTok/Google TTS, and Whisper model downloads.
- A capable CPU/GPU and sufficient disk/RAM for faster-whisper's `large-v3` model.

## Setup

For a Python 3.12 environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item RedditClient.env.example RedditClient.env
```

Fill in `RedditClient.env`, then run:

```powershell
python main.py
```

The Reddit credentials file is local and should not be committed.

## Reddit configuration

`Reddit.py` loads `RedditClient.env` from the repository directory. The required variables are:

- `REDDIT_SCRIPT_CLIENTID`
- `REDDIT_SCRIPT_SECRET`
- `REDDIT_SCRIPT_USERNAME`

Create these values in [RedditClient.env.example](RedditClient.env.example), then copy that file to `RedditClient.env`.

## FFmpeg

The application configures MoviePy to use imageio-ffmpeg's bundled executable. A separate system FFmpeg download is not required for the normal MoviePy and yt-dlp paths.

## External limitations

- TikTok TTS depends on a third-party hosted API and may stop working independently of this repository.
- YouTube downloading uses yt-dlp and may be blocked or fail when YouTube behavior changes.
- faster-whisper's default `large-v3` model is downloaded on first use and requires substantial resources.
- Hosted TTS availability and quality can vary.
- TikTok TTS uses a third-party unofficial API. It was probed successfully for
  all seven configured voices at the time of this README update, but the API
  may become unavailable or reject requests without notice. Expect intermittent
  failures and do not depend on it for unattended use.
- MoviePy 1.x and Pillow compatibility is sensitive to package versions; the pinned setup is intentional.
- The main script is interactive and has some hard-coded defaults and experimental flow choices.

## Approximate disk usage

These are Windows 10/11 estimates. Actual sizes vary with Python, optional
packages, selected models, Hugging Face cache location, and generated videos.

- A source checkout without a virtual environment: roughly 150 MB with the
  two currently installed local Piper voices, or less if those models are not
  present.
- The measured current project folder, including `.venv` and 133 MB of local
  Piper voice files: about **2.45 GB**.
- The `.venv` in the measured environment: about **1.88 GB**.
- Hugging Face model cache measured outside the project folder: about
  **1.24 GB**.
- After setup/premain with the default `tiny.en` Whisper model and normal
  dependencies, expect roughly **2.5-3.5 GB** across the project folder and
  Hugging Face cache.
- Kokoro's base model is about 312 MiB and `am_adam` is about 511 KiB.
- Piper voice models are typically around 60-75 MB each.
- Whisper models can range from roughly 75 MB (`tiny.en`) to several gigabytes
  (`large-v3`).

A broad "all optional backends and every selectable model" installation could
exceed **15-18 GB**, with the Piper catalog alone potentially 11-14 GB if
every voice were downloaded. Kokoro dependencies and a large Whisper model add
more. This should be treated as a realistic upper-tier estimate rather than a
default installation size.
