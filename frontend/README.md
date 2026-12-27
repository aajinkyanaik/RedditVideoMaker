# RedditVideoMaker frontend

The modular Svelte + Vite interface for the local FastAPI backend.

The UI is intended to become the frontend embedded by Tauri. The existing
Python CLI/TUI remains separate and unchanged.

For the normal combined workflow, run `python start_gui.py` from the repository
root instead of starting both servers manually.

## Development

Start the backend from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

Then start Vite from this directory:

```powershell
npm.cmd run dev
```

Vite proxies `/api` to `http://127.0.0.1:8000`.

## Checks

```powershell
npm.cmd run check
npm.cmd run build
```
