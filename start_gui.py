from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
PYTHON = VENV_PYTHON if VENV_PYTHON.is_file() else Path(sys.executable)
NPM = shutil.which("npm.cmd") or shutil.which("npm")


def start_backend() -> subprocess.Popen:
    return subprocess.Popen(
        [
            str(PYTHON),
            "-m",
            "uvicorn",
            "backend.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=ROOT,
    )


def start_frontend() -> subprocess.Popen:
    if not NPM:
        raise RuntimeError("npm was not found on PATH.")
    return subprocess.Popen(
        [NPM, "run", "dev", "--", "--host", "127.0.0.1"],
        cwd=ROOT / "frontend",
        shell=False,
    )


def stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    if sys.platform == "win32":
        process.terminate()
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def main() -> int:
    backend = None
    frontend = None
    try:
        print("Starting backend at http://127.0.0.1:8000")
        backend = start_backend()
        time.sleep(1)
        print("Starting frontend at http://127.0.0.1:5173")
        frontend = start_frontend()
        print("RedditVideoMaker GUI is running. Press Ctrl+C to stop both servers.")

        while True:
            if backend.poll() is not None:
                print(f"Backend exited with code {backend.returncode}.")
                return backend.returncode or 1
            if frontend.poll() is not None:
                print(f"Frontend exited with code {frontend.returncode}.")
                return frontend.returncode or 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping RedditVideoMaker GUI...")
        return 0
    except Exception as exc:
        print(f"Unable to start GUI: {exc}", file=sys.stderr)
        return 1
    finally:
        stop_process(frontend)
        stop_process(backend)


if __name__ == "__main__":
    raise SystemExit(main())
