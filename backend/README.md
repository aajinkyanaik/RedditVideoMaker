# RedditVideoMaker Backend

This directory contains the local FastAPI API for RedditVideoMaker. The existing
Python CLI/TUI code remains in the project root and is not rewritten.

Run from the project root:

```powershell
uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

To start the backend and frontend together:

```powershell
python start_gui.py
```

Stop it with Ctrl+C; the launcher shuts down both servers.

The API is intentionally bound to loopback for local use. Runtime project data
is stored in `backend/.data/` and is gitignored.

The frontend has a first-run setup page which writes `backend/.data/backend.ini`
without modifying the standalone root `configure.py`, `premain.py`, or
`config.ini` workflow. The backend setup endpoints check and optionally install
the Python requirements used by the API and existing pipeline.
