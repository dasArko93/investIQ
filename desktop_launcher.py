"""
InvestIQ Native Windows Desktop Launcher
========================================
Lightweight, zero-console Windows launcher for InvestIQ.
- Reuses an already-running local InvestIQ server if port 8501 is active.
- Otherwise starts Streamlit headlessly using .venv (or system Python) with no CMD window.
- Opens InvestIQ in a clean native app-mode window (Edge/Chrome --app) or default browser.
- Automatically shuts down the background Streamlit server when the app window closes.
"""

import os
import sys
import time
import shutil
import socket
import subprocess
import webbrowser
from pathlib import Path
from urllib.request import urlopen


PORT = 8501
URL = f"http://localhost:{PORT}"
HEALTH_URL = f"{URL}/_stcore/health"


def resolve_project_root() -> Path:
    """Finds the InvestIQ project directory containing app.py."""
    candidates = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([exe_dir, exe_dir.parent])
    else:
        script_dir = Path(__file__).resolve().parent
        candidates.extend([script_dir, script_dir.parent])
    candidates.append(Path.cwd())

    for cand in candidates:
        if (cand / "app.py").is_file():
            return cand
    return candidates[0]


def resolve_python(project_root: Path) -> str:
    """Prefers project .venv Python, falling back to system python."""
    venv_py = project_root / ".venv" / "Scripts" / "python.exe"
    if venv_py.is_file():
        return str(venv_py)
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found:
            return found
    return sys.executable


def is_server_healthy() -> bool:
    try:
        with urlopen(HEALTH_URL, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def find_app_browser() -> str | None:
    """Finds Edge or Chrome for clean frameless --app desktop window mode."""
    browser_paths = [
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LocalAppData", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for p in browser_paths:
        if p.is_file():
            return str(p)
    return None


def main():
    project_root = resolve_project_root()
    app_py = project_root / "app.py"
    if not app_py.is_file():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0,
                f"Could not locate app.py in:\n{project_root}\n\nKeep InvestIQ.exe inside the InvestIQ folder (or create a desktop shortcut to it).",
                "InvestIQ Launcher",
                0x10,
            )
        except Exception:
            pass
        sys.exit(1)

    server_proc = None
    started_here = False

    if not is_server_healthy() and not is_port_open(PORT):
        python_exe = resolve_python(project_root)
        creationflags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        cmd = [
            python_exe,
            "-m",
            "streamlit",
            "run",
            str(app_py),
            f"--server.port={PORT}",
            "--server.headless=true",
            "--browser.gatherUsageStats=false",
        ]
        server_proc = subprocess.Popen(
            cmd,
            cwd=str(project_root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        started_here = True

        # Wait up to 30 seconds for Streamlit to become healthy
        deadline = time.time() + 30.0
        while time.time() < deadline:
            if is_server_healthy():
                break
            if server_proc.poll() is not None:
                break
            time.sleep(0.4)

    # Launch in clean native desktop app-mode window (isolated profile so Edge/Chrome
    # stays as its own dedicated process instead of exiting immediately into an existing window)
    browser_exe = find_app_browser()
    if browser_exe:
        profile_dir = Path(os.environ.get("LOCALAPPDATA", str(project_root))) / "InvestIQ" / "app_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        app_proc = subprocess.Popen(
            [
                browser_exe,
                f"--app={URL}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1440,900",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            cwd=str(project_root),
        )
        if started_here and server_proc is not None:
            try:
                app_proc.wait()
            finally:
                if server_proc.poll() is None:
                    server_proc.terminate()
                    try:
                        server_proc.wait(timeout=5)
                    except Exception:
                        server_proc.kill()
    else:
        webbrowser.open(URL)


if __name__ == "__main__":
    main()
