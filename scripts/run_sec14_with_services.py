"""Run SEC-14 hardening verification with ephemeral isolated frontend/backend services.

Starts the FastAPI backend (127.0.0.1:8000) and Vite frontend (127.0.0.1:5173) against
an isolated temporary SQLite database, waits for both /health and / endpoints to pass,
captures startup logs if either service fails, runs scripts/test_sec14_secret_hardening.py
--sqlite-isolated, and cleanly terminates both service process trees afterward.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_PORT = 8000
FRONTEND_PORT = 5173
STARTUP_TIMEOUT_SECONDS = 60.0


def _sanitize_text(text: str, runtime_secrets: List[str]) -> str:
    """Redact any credentials, URL passwords, bearer tokens, or ephemeral secrets."""
    cleaned = re.sub(r"://([^:@/\s]+):([^@/\s]+)@", r"://\1:***@", text)
    cleaned = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*", r"\1[REDACTED]", cleaned)
    for secret in runtime_secrets:
        if secret and len(secret) >= 8 and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _http_get_text(url: str, timeout: float = 2.0) -> tuple[int, str]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def _dump_log(label: str, log_path: Path, runtime_secrets: List[str], max_chars: int = 8000) -> None:
    if not log_path.exists():
        print(f"[CI-SEC14] {label} log not found: {log_path}", file=sys.stderr)
        return
    raw = log_path.read_text(encoding="utf-8", errors="replace")
    if len(raw) > max_chars:
        raw = f"... [truncated {len(raw) - max_chars} chars] ...\n" + raw[-max_chars:]
    sanitized = _sanitize_text(raw, runtime_secrets).strip()
    print(f"\n--- {label} STARTUP LOG ---", file=sys.stderr)
    print(sanitized or "(empty log)", file=sys.stderr)
    print(f"--- END {label} STARTUP LOG ---\n", file=sys.stderr)


def _stop_process_tree(proc: Optional[subprocess.Popen], label: str) -> None:
    if proc is None:
        return
    if proc.poll() is not None:
        return

    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            proc.wait(timeout=5)
        else:
            try:
                pgid = os.getpgid(proc.pid)
                os.killpg(pgid, signal.SIGTERM)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(pgid, signal.SIGKILL)
                    proc.wait(timeout=5)
            except ProcessLookupError:
                pass
    except Exception as exc:
        print(f"[CI-SEC14] Warning stopping {label}: {exc}", file=sys.stderr)


def _build_isolated_env(db_path: Path) -> tuple[Dict[str, str], List[str]]:
    env = os.environ.copy()
    for forbidden_key in (
        "DATABASE_URL",
        "MYSQL_URL",
        "MYSQL_DATABASE_URL",
        "TEST_DATABASE_URL",
        "ADMIN_API_KEY",
        "SECRET_KEY_PREVIOUS",
        "RATE_LIMIT_FAIL_OPEN",
        "SESSION_COOKIE_SECURE",
    ):
        env.pop(forbidden_key, None)

    secret_key = secrets.token_urlsafe(48)
    rate_limit_salt = secrets.token_urlsafe(48)
    while rate_limit_salt == secret_key:
        rate_limit_salt = secrets.token_urlsafe(48)

    env["BIZOPS_DISABLE_DOTENV"] = "1"
    env["ENVIRONMENT"] = "development"
    env["DB_BACKEND"] = "sqlite"
    env["USE_MYSQL"] = "false"
    env["DB_PATH"] = str(db_path)
    env["PYTHONUNBUFFERED"] = "1"
    env["SECRET_KEY"] = secret_key
    env["RATE_LIMIT_SALT"] = rate_limit_salt
    return env, [secret_key, rate_limit_salt]


def _wait_for_backend(
    backend_proc: subprocess.Popen,
    backend_log: Path,
    runtime_secrets: List[str],
    timeout_s: float = STARTUP_TIMEOUT_SECONDS,
) -> None:
    deadline = time.monotonic() + timeout_s
    last_err = "timed out waiting for /health"
    while time.monotonic() < deadline:
        rc = backend_proc.poll()
        if rc is not None:
            _dump_log("BACKEND", backend_log, runtime_secrets)
            raise RuntimeError(f"Backend exited prematurely with code {rc} before becoming healthy.")
        try:
            status, body = _http_get_text(f"http://127.0.0.1:{BACKEND_PORT}/health", timeout=2.0)
            data = json.loads(body)
            if status == 200 and data.get("status") == "healthy" and data.get("database") == "connected":
                return
            last_err = f"status={status}, body_status={data.get('status')}"
        except Exception as exc:
            last_err = _sanitize_text(str(exc), runtime_secrets)
        time.sleep(0.5)

    _dump_log("BACKEND", backend_log, runtime_secrets)
    raise RuntimeError(f"Backend failed health check within {timeout_s:.0f}s ({last_err}).")


def _wait_for_frontend(
    frontend_proc: subprocess.Popen,
    backend_proc: subprocess.Popen,
    frontend_log: Path,
    backend_log: Path,
    runtime_secrets: List[str],
    timeout_s: float = STARTUP_TIMEOUT_SECONDS,
) -> None:
    deadline = time.monotonic() + timeout_s
    last_err = "timed out waiting for frontend"
    while time.monotonic() < deadline:
        frc = frontend_proc.poll()
        if frc is not None:
            _dump_log("FRONTEND", frontend_log, runtime_secrets)
            _dump_log("BACKEND", backend_log, runtime_secrets)
            raise RuntimeError(f"Frontend exited prematurely with code {frc} before becoming healthy.")
        brc = backend_proc.poll()
        if brc is not None:
            _dump_log("BACKEND", backend_log, runtime_secrets)
            _dump_log("FRONTEND", frontend_log, runtime_secrets)
            raise RuntimeError(f"Backend exited prematurely with code {brc} while starting frontend.")
        try:
            root_status, root_body = _http_get_text(f"http://127.0.0.1:{FRONTEND_PORT}/", timeout=2.0)
            health_status, health_body = _http_get_text(f"http://127.0.0.1:{FRONTEND_PORT}/health", timeout=2.0)
            health_data = json.loads(health_body)
            if (
                root_status == 200
                and "<html" in root_body.lower()
                and health_status == 200
                and health_data.get("status") == "healthy"
            ):
                return
            last_err = (
                f"root_status={root_status}, health_status={health_status}, "
                f"health={health_data.get('status')}"
            )
        except Exception as exc:
            last_err = _sanitize_text(str(exc), runtime_secrets)
        time.sleep(0.5)

    _dump_log("FRONTEND", frontend_log, runtime_secrets)
    _dump_log("BACKEND", backend_log, runtime_secrets)
    raise RuntimeError(f"Frontend failed health check within {timeout_s:.0f}s ({last_err}).")


def run_sec14_with_services(
    backend_cmd: Optional[List[str]] = None,
    frontend_cmd: Optional[List[str]] = None,
    timeout_s: float = STARTUP_TIMEOUT_SECONDS,
) -> int:
    if _is_port_open("127.0.0.1", BACKEND_PORT) or _is_port_open("127.0.0.1", FRONTEND_PORT):
        raise RuntimeError(
            f"Port conflict: 127.0.0.1:{BACKEND_PORT} or 127.0.0.1:{FRONTEND_PORT} is already in use. "
            "Refusing to run isolated SEC-14 check against an unknown server."
        )

    vite_bin = ROOT_DIR / "node_modules" / "vite" / "bin" / "vite.js"
    node_bin = shutil.which("node")
    if frontend_cmd is None:
        if not node_bin:
            raise RuntimeError("Node.js executable ('node') not found on PATH.")
        if not vite_bin.exists():
            raise RuntimeError(f"Vite binary not found at {vite_bin}. Run npm ci first.")

    b_cmd = backend_cmd or [sys.executable, "-u", "main.py"]
    f_cmd = frontend_cmd or [node_bin, str(vite_bin), "--host", "127.0.0.1", "--port", str(FRONTEND_PORT), "--strictPort"]

    popen_kwargs: Dict[str, object] = {"cwd": str(ROOT_DIR)}
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    def _raise_on_signal(signum: int, _frame: object) -> None:
        raise KeyboardInterrupt(f"Interrupted by signal {signum}")

    prev_handlers: Dict[int, object] = {}
    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                prev_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _raise_on_signal)
            except (ValueError, OSError):
                pass

    runtime_secrets: List[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="bizops_sec14_ci_") as tmpdir:
            tmp_path = Path(tmpdir)
            db_path = tmp_path / "sec14_dev_ci.db"
            backend_log = tmp_path / "backend_startup.log"
            frontend_log = tmp_path / "frontend_startup.log"
            env, runtime_secrets = _build_isolated_env(db_path)

            backend_proc: Optional[subprocess.Popen] = None
            frontend_proc: Optional[subprocess.Popen] = None
            try:
                with backend_log.open("w", encoding="utf-8") as bf, frontend_log.open("w", encoding="utf-8") as ff:
                    print(f"[CI-SEC14] Starting isolated backend on 127.0.0.1:{BACKEND_PORT} (SQLite temp DB)...")
                    backend_proc = subprocess.Popen(b_cmd, env=env, stdout=bf, stderr=subprocess.STDOUT, **popen_kwargs)
                    _wait_for_backend(backend_proc, backend_log, runtime_secrets, timeout_s=timeout_s)
                    print(f"[CI-SEC14] Backend healthy on http://127.0.0.1:{BACKEND_PORT}/health")

                    print(f"[CI-SEC14] Starting Vite frontend on 127.0.0.1:{FRONTEND_PORT}...")
                    frontend_proc = subprocess.Popen(f_cmd, env=env, stdout=ff, stderr=subprocess.STDOUT, **popen_kwargs)
                    _wait_for_frontend(
                        frontend_proc,
                        backend_proc,
                        frontend_log,
                        backend_log,
                        runtime_secrets,
                        timeout_s=timeout_s,
                    )
                    print(f"[CI-SEC14] Frontend & proxied /health ready on http://127.0.0.1:{FRONTEND_PORT}/")

                    print("[CI-SEC14] Running scripts/test_sec14_secret_hardening.py --sqlite-isolated...")
                    test_proc = subprocess.run(
                        [sys.executable, "scripts/test_sec14_secret_hardening.py", "--sqlite-isolated"],
                        cwd=str(ROOT_DIR),
                        env=env,
                        check=False,
                    )
                    if test_proc.returncode != 0:
                        _dump_log("BACKEND", backend_log, runtime_secrets)
                        _dump_log("FRONTEND", frontend_log, runtime_secrets)
                    return test_proc.returncode
            finally:
                _stop_process_tree(frontend_proc, "frontend")
                _stop_process_tree(backend_proc, "backend")
                wait_deadline = time.monotonic() + 5.0
                while time.monotonic() < wait_deadline and (
                    _is_port_open("127.0.0.1", FRONTEND_PORT) or _is_port_open("127.0.0.1", BACKEND_PORT)
                ):
                    time.sleep(0.2)
                print("[CI-SEC14] Cleanly stopped background services.")
    except KeyboardInterrupt as exc:
        print(f"[CI-SEC14] Interrupted: {_sanitize_text(str(exc), runtime_secrets)}", file=sys.stderr)
        return 130
    finally:
        for sig, prev in prev_handlers.items():
            try:
                signal.signal(sig, prev)
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    try:
        sys.exit(run_sec14_with_services())
    except Exception as exc:
        print(f"[CI-SEC14] ERROR: {_sanitize_text(str(exc), [])}", file=sys.stderr)
        sys.exit(1)
