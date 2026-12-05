"""
Shared Isolated MySQL Test Environment Guard & Fixture Helpers
AI Business Operations Copilot

Guarantees:
- Never loads application .env or targets bizops_staging for writes
- Loads ONLY .env.test.local when activating isolated MySQL test mode
- Enforces BIZOPS_DISABLE_DOTENV=1, USE_MYSQL=true, DB_BACKEND=mysql
- Refuses root or production credentials and verifies target database == bizops_test
- Fails closed & aborts immediately if bizops_staging access is not denied
- Never logs or returns passwords or cryptographic secrets
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple
from urllib.parse import urlparse

import pymysql
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEST_ENV_FILE = PROJECT_ROOT / ".env.test.local"
EXPECTED_TEST_DB = "bizops_test"
EXPECTED_TEST_USER = "bizops_test_app"
FORBIDDEN_USERS = {"root", "bizops_app", "mysql.sys", "mysql.session"}
FORBIDDEN_STAGING_URLS_PORTS = {5173, 8000}

# Ordered child -> parent so DELETE cleanly respects all foreign keys while keeping alembic_version
CLEANUP_TABLE_ORDER: Tuple[str, ...] = (
    "user_sessions",
    "business_activities",
    "notifications",
    "invoice_items",
    "invoices",
    "invoice_sequences",
    "customers",
    "products",
    "employees",
    "profit_products",
    "expenses",
    "rate_limits",
    "concurrency_leases",
    "legacy_orphans_archive",
    "users",
)


def _validate_test_url(raw_url: str) -> Tuple[str, str, str, int]:
    url = (raw_url or "").strip()
    if not url or not url.startswith("mysql"):
        raise RuntimeError("ISOLATION ABORT: Missing or non-MySQL DATABASE_URL in .env.test.local.")

    parsed = urlparse(url)
    user = (parsed.username or "").strip()
    host = (parsed.hostname or "").strip().lower()
    port = int(parsed.port or 3306)
    db_name = parsed.path.lstrip("/").strip()

    if not user or user.lower() in FORBIDDEN_USERS or user != EXPECTED_TEST_USER:
        raise RuntimeError(f"ISOLATION ABORT: Refusing non-test DB account '{user or '<empty>'}'.")
    if host not in {"localhost", "127.0.0.1"}:
        raise RuntimeError(f"ISOLATION ABORT: Unexpected test MySQL host '{host}'.")
    if db_name.lower() != EXPECTED_TEST_DB:
        raise RuntimeError(f"ISOLATION ABORT: Database must be '{EXPECTED_TEST_DB}', got '{db_name or '<empty>'}'.")
    if "bizops_staging" in url.lower():
        raise RuntimeError("ISOLATION ABORT: Forbidden staging identifier found in test DATABASE_URL.")

    return url, user, db_name, port


def verify_mysql_isolation_live(database_url: str) -> Dict[str, object]:
    """Connects directly with test credentials to verify active DB and bizops_staging denial."""
    url, user, db_name, port = _validate_test_url(database_url)
    parsed = urlparse(url)
    from urllib.parse import unquote

    password = unquote(parsed.password or "")
    host = parsed.hostname or "localhost"

    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=db_name,
        charset="utf8mb4",
        connect_timeout=10,
        read_timeout=15,
        write_timeout=15,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT DATABASE(), CURRENT_USER()")
            actual_db, actual_user = cur.fetchone()
            if str(actual_db or "").lower() != EXPECTED_TEST_DB:
                raise RuntimeError(f"ISOLATION ABORT: Connected DB '{actual_db}' != '{EXPECTED_TEST_DB}'.")

            # Confirm bizops_staging is unreachable from test account
            for probe in ("SHOW TABLES FROM bizops_staging", "SELECT 1 FROM bizops_staging.users LIMIT 1"):
                try:
                    cur.execute(probe)
                    cur.fetchall()
                    raise RuntimeError(f"ISOLATION ABORT: Test user unexpectedly accessed bizops_staging ({probe}).")
                except pymysql.MySQLError as exc:
                    code = exc.args[0] if exc.args else None
                    if code not in (1044, 1142):
                        raise RuntimeError(f"ISOLATION ABORT: Unexpected MySQL error checking isolation ({code}).") from exc

            cur.execute("SHOW GRANTS FOR CURRENT_USER()")
            grants = [str(r[0]) for r in cur.fetchall()]
            for g in grants:
                if "BIZOPS_STAGING" in g.upper():
                    raise RuntimeError(f"ISOLATION ABORT: Grant references bizops_staging: {g}")
                if " ON *.*" in g.upper() and "USAGE ON *.*" not in g.upper():
                    raise RuntimeError(f"ISOLATION ABORT: Global *.* grant detected: {g}")

        return {
            "isolated": True,
            "database": actual_db,
            "account": actual_user,
            "host": host,
            "port": port,
            "staging_denied": True,
            "grants": grants,
        }
    finally:
        conn.close()


def activate_isolated_mysql_env(
    env_file: Path = DEFAULT_TEST_ENV_FILE,
    verify_live: bool = True,
    verbose: bool = True,
) -> Dict[str, object]:
    """
    Configures os.environ strictly from .env.test.local before backend modules are imported.
    Never loads application .env and always aborts on any isolation uncertainty.
    """
    if not env_file.exists():
        raise RuntimeError(
            f"ISOLATION ABORT: Missing {env_file}. Run '.venv\\Scripts\\python.exe scripts\\configure_test_mysql.py' first."
        )

    vals = dotenv_values(env_file)
    db_url = str(vals.get("DATABASE_URL") or "").strip()
    url, user, db_name, port = _validate_test_url(db_url)

    # Clear alternate URL vars to eliminate stale override vectors
    for k in ("MYSQL_URL", "MYSQL_DATABASE_URL", "DB_PATH"):
        os.environ.pop(k, None)

    os.environ["BIZOPS_DISABLE_DOTENV"] = "1"
    os.environ["ENVIRONMENT"] = str(vals.get("ENVIRONMENT") or "development")
    os.environ["USE_MYSQL"] = "true"
    os.environ["DB_BACKEND"] = "mysql"
    os.environ["BIZOPS_ALLOWED_TEST_DB"] = EXPECTED_TEST_DB
    os.environ["DATABASE_URL"] = url

    for key in ("SECRET_KEY", "RATE_LIMIT_SALT", "ADMIN_API_KEY", "ALLOWED_ORIGINS", "CORS_ALLOWED_ORIGINS", "SESSION_COOKIE_SECURE"):
        v = vals.get(key)
        if v is not None and str(v).strip():
            os.environ[key] = str(v).strip()

    info: Dict[str, object] = {
        "isolated": True,
        "database": db_name,
        "user": user,
        "port": port,
        "env_file": env_file.name,
    }
    if verify_live:
        info = verify_mysql_isolation_live(url)

    if verbose:
        print(
            f"[isolation] Isolated MySQL verified: db={info.get('database')} "
            f"user={user} staging_access=DENIED (env={env_file.name})"
        )
    return info


def assert_isolated_engine(engine: Engine) -> str:
    """Runtime guard ensuring SQLAlchemy engine points strictly to bizops_test."""
    if engine.dialect.name != "mysql":
        raise RuntimeError(f"ISOLATION ABORT: Expected mysql dialect, got {engine.dialect.name}")
    with engine.connect() as conn:
        actual = conn.execute(text("SELECT DATABASE()")).scalar()
    if str(actual or "").lower() != EXPECTED_TEST_DB:
        raise RuntimeError(f"ISOLATION ABORT: Active SQLAlchemy engine points to '{actual}', expected '{EXPECTED_TEST_DB}'.")
    return str(actual)


def reset_test_mysql_tables(engine: Engine, tables: Iterable[str] = CLEANUP_TABLE_ORDER) -> None:
    """Safely wipes disposable test rows inside bizops_test while preserving schema & alembic_version."""
    assert_isolated_engine(engine)
    with engine.begin() as conn:
        existing = {str(r[0]).lower() for r in conn.execute(text("SHOW TABLES")).fetchall()}
        for tbl in tables:
            if tbl.lower() in existing:
                conn.execute(text(f"DELETE FROM `{tbl}`"))


def sanitize_test_base_url(raw_url: str) -> str:
    """Validates an isolated frontend/proxy URL, strictly refusing staging ports 5173/8000."""
    url = (raw_url or "").strip().rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.port in FORBIDDEN_STAGING_URLS_PORTS:
        raise RuntimeError(f"ISOLATION ABORT: Refusing to run test traffic against active port {parsed.port} ({url}).")
    if parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise RuntimeError(f"ISOLATION ABORT: Test frontend URL must be local (got {parsed.hostname}).")
    return url


def read_staging_baseline_readonly() -> Optional[dict]:
    """
    Captures read-only parity baseline from bizops_staging (.env) in an isolated one-off engine
    that executes ZERO writes and is disposed immediately.
    """
    prod_env = PROJECT_ROOT / ".env"
    if not prod_env.exists():
        return None
    vals = dotenv_values(prod_env)
    raw = str(vals.get("DATABASE_URL") or vals.get("MYSQL_URL") or "").strip()
    if not raw.startswith("mysql"):
        return None
    from backend.database import normalize_database_url
    from scripts.db_baseline import capture_db_baseline

    ro_engine = create_engine(normalize_database_url(raw))
    try:
        return capture_db_baseline(ro_engine)
    finally:
        ro_engine.dispose()


def find_chromium_executable() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    raise FileNotFoundError("No Chromium-based executable found on host system.")


def create_isolated_fixture_user(client, tag: str) -> Dict[str, object]:
    """Registers and logs in a disposable user strictly inside bizops_test."""
    email = f"{tag}_{os.getpid()}_{secrets.token_hex(5)}@disposable.local"
    password = f"IsoMySQL#{secrets.token_urlsafe(12)}!9"
    csrf1 = client.get("/api/auth/csrf").json()["csrf_token"]
    reg = client.post(
        "/api/auth/register",
        json={
            "name": f"Isolated {tag}",
            "company": f"Isolated {tag} Corp",
            "biz_type": "SaaS",
            "email": email,
            "password": password,
        },
        headers={"X-CSRF-Token": csrf1},
    )
    if reg.status_code != 200:
        raise RuntimeError(f"Failed creating disposable test user: {reg.status_code} {reg.text}")
    user_id = int(reg.json()["user"]["id"])
    csrf2 = client.get("/api/auth/csrf").json()["csrf_token"]
    log = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"X-CSRF-Token": csrf2},
    )
    if log.status_code != 200:
        raise RuntimeError(f"Failed logging in disposable test user: {log.status_code} {log.text}")
    session_token = log.cookies.get("session_token") or client.cookies.get("session_token") or ""
    csrf_token = log.cookies.get("csrf_token") or log.json().get("csrf_token") or csrf2
    return {
        "user_id": user_id,
        "email": email,
        "password": password,
        "session_token": session_token,
        "csrf_token": csrf_token,
    }


def cleanup_isolated_users(engine: Engine, user_ids: Iterable[int]) -> None:
    """Deletes disposable tenant trees from bizops_test cleanly in FK order."""
    assert_isolated_engine(engine)
    ids = [int(uid) for uid in user_ids if uid is not None]
    if not ids:
        return
    with engine.begin() as conn:
        for uid in ids:
            for tbl in (
                "user_sessions",
                "business_activities",
                "notifications",
                "invoice_items",
                "invoices",
                "invoice_sequences",
                "customers",
                "products",
                "employees",
                "profit_products",
                "expenses",
                "concurrency_leases",
            ):
                conn.execute(text(f"DELETE FROM `{tbl}` WHERE user_id = :uid"), {"uid": uid})
            conn.execute(text("DELETE FROM `users` WHERE id = :uid"), {"uid": uid})


def snapshot_rate_limit_keys(engine: Engine) -> set[str]:
    """Snapshots existing rate_limits keys inside bizops_test prior to running a suite."""
    assert_isolated_engine(engine)
    with engine.connect() as conn:
        return {str(r[0]) for r in conn.execute(text("SELECT rate_key FROM rate_limits")).fetchall()}


def cleanup_new_rate_limit_keys(engine: Engine, pre_keys: Iterable[str]) -> None:
    """Removes only newly created disposable rate_limits keys added during an isolated test run."""
    assert_isolated_engine(engine)
    keep = set(pre_keys)
    with engine.begin() as conn:
        current = [str(r[0]) for r in conn.execute(text("SELECT rate_key FROM rate_limits")).fetchall()]
        for rk in current:
            if rk not in keep:
                conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :k"), {"k": rk})


@contextmanager
def isolated_frontend_server(frontend_port: int = 5182, backend_port: int = 8104):
    """
    Yields an isolated Vite + FastAPI URL targeting bizops_test (never 5173/8000/bizops_staging).
    Reuses BIZOPS_TEST_BASE_URL if set externally (after validating non-staging port), else launches
    tests/e2e/test-server.mjs in PLAYWRIGHT_DB_MODE=mysql cleanly for the block duration.
    """
    ext_url = sanitize_test_base_url(os.environ.get("BIZOPS_TEST_BASE_URL", ""))
    if ext_url:
        yield ext_url
        return

    if frontend_port in FORBIDDEN_STAGING_URLS_PORTS or backend_port in FORBIDDEN_STAGING_URLS_PORTS:
        raise RuntimeError("ISOLATION ABORT: Refusing staging ports 5173/8000.")

    node_bin = shutil.which("node") or "node"
    env = os.environ.copy()
    env.update({
        "PLAYWRIGHT_DB_MODE": "mysql",
        "PLAYWRIGHT_FRONTEND_PORT": str(frontend_port),
        "PLAYWRIGHT_BACKEND_PORT": str(backend_port),
        "PLAYWRIGHT_FRESH_DB": "0",
        "PLAYWRIGHT_CLEANUP_ON_EXIT": "0",
        "BIZOPS_DISABLE_DOTENV": "1",
    })
    proc = subprocess.Popen(
        [node_bin, str(PROJECT_ROOT / "tests" / "e2e" / "test-server.mjs")],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    target = f"http://127.0.0.1:{frontend_port}"
    try:
        ready = False
        deadline = time.time() + 60.0
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Isolated test server exited prematurely with code {proc.returncode}")
            try:
                with urllib.request.urlopen(f"{target}/health", timeout=1.5) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.4)
        if not ready:
            raise RuntimeError(f"Timed out waiting for isolated MySQL frontend proxy at {target}/health")
        yield target
    finally:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            else:
                proc.terminate()
                proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
