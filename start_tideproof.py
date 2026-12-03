"""One-command offline launcher for TideProof (FastAPI backend + Vite frontend)."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
if not VENV_PYTHON.exists():
    VENV_PYTHON = Path(sys.executable)


def _port_in_use(port: int) -> bool:
    for host in ("127.0.0.1", "::1"):
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.25)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def _pick_port(preferred: int, fallbacks: list[int]) -> int:
    for candidate in [preferred, *fallbacks]:
        if not _port_in_use(candidate):
            return candidate
    return preferred


def main() -> None:
    backend_port = _pick_port(8000, [8011, 8012, 8013])
    frontend_port = _pick_port(5173, [5175, 5176, 5177])

    env = os.environ.copy()
    env["VITE_API_BASE_URL"] = f"http://127.0.0.1:{backend_port}"

    print(f"[TideProof] Starting FastAPI backend on http://127.0.0.1:{backend_port} ...")
    backend_proc = subprocess.Popen(
        [
            str(VENV_PYTHON),
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(backend_port),
        ],
        cwd=str(ROOT_DIR),
        env=env,
    )

    time.sleep(2.0)

    print(f"[TideProof] Starting Vite frontend on http://localhost:{frontend_port} ...")
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    frontend_proc = subprocess.Popen(
        [npm_cmd, "run", "dev", "--", "--port", str(frontend_port), "--strictPort"],
        cwd=str(ROOT_DIR / "frontend"),
        env=env,
    )

    print(f"\nTideProof is running offline at http://localhost:{frontend_port}/")
    print("Press Ctrl+C to stop both servers.\n")

    def _shutdown(*_: object) -> None:
        frontend_proc.terminate()
        backend_proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        backend_proc.wait()
        frontend_proc.wait()
    except KeyboardInterrupt:
        _shutdown()


if __name__ == "__main__":
    main()
