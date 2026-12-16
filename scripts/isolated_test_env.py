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
from urllib.parse import quote, unquote, urlparse

import pymysql
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
DEFAULT_TEST_ENV_FILE = PROJECT_ROOT / ".env.test.local"
EXPECTED_TEST_DB = "bizops_test"
EXPECTED_TEST_USER = "bizops_test_app"
AUTHORIZED_TEST_ROLE_PAIRS: Dict[str, Tuple[str, str]] = {
    "migration_test": ("bizops_test_app", "bizops_test"),
    "restricted_runtime": ("bizops_test_runtime", "bizops_test"),
    "restore_verify": ("bizops_restore_app", "bizops_restore_test"),
}
FORBIDDEN_USERS = {"root", "bizops_app", "bizops_migrator", "mysql.sys", "mysql.session"}
FORBIDDEN_STAGING_URLS_PORTS = {5173, 8000}
_PLACEHOLDER_PW_MARKERS = (
    "TEST_RUNTIME_PASSWORD",
    "RESTORE_VERIFY_PASSWORD",
    "PLACEHOLDER",
    "CHANGE_ME",
    "YOUR_",
)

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
    "user_settings",
    "users",
)


def _normalize_url_password(raw_url: str) -> str:
    """Safely normalize URL username & password encoding for ALL special chars (@ # : / ? % & +)."""
    url = (raw_url or "").strip()
    if url.startswith("mysql://"):
        url = "mysql+pymysql://" + url[len("mysql://"):]
    if "://" in url and "@" in url:
        scheme_and_rest, host_part = url.rsplit("@", 1)
        scheme, creds = scheme_and_rest.split("://", 1)
        if ":" in creds:
            user, pw = creds.split(":", 1)
            encoded_user = quote(unquote(user), safe="")
            encoded_pw = quote(unquote(pw), safe="")
            url = f"{scheme}://{encoded_user}:{encoded_pw}@{host_part}"
    return url


def _validate_test_url(raw_url: str, role: str = "migration_test") -> Tuple[str, str, str, int]:
    if role not in AUTHORIZED_TEST_ROLE_PAIRS:
        raise RuntimeError(f"ISOLATION ABORT: Unsupported test role '{role}'.")
    expected_user, expected_db = AUTHORIZED_TEST_ROLE_PAIRS[role]

    url = _normalize_url_password(raw_url)
    if not url or not url.startswith("mysql"):
        raise RuntimeError("ISOLATION ABORT: Missing or non-MySQL DATABASE_URL in .env.test.local.")

    parsed = urlparse(url)
    user = unquote(parsed.username or "").strip()
    pw = unquote(parsed.password or "")
    host = (parsed.hostname or "").strip().lower()
    port = int(parsed.port or 3306)
    db_name = parsed.path.lstrip("/").strip()

    if not user or user.lower() in FORBIDDEN_USERS or user != expected_user:
        raise RuntimeError(
            f"ISOLATION ABORT: Refusing non-test DB account '{user or '<empty>'}' for role '{role}' (expected '{expected_user}')."
        )
    if not pw or pw.startswith("<") or pw.endswith(">") or any(m in pw.upper() for m in _PLACEHOLDER_PW_MARKERS):
        raise RuntimeError(f"ISOLATION ABORT: Placeholder or empty password rejected for role '{role}'.")
    if host not in {"localhost", "127.0.0.1"}:
        raise RuntimeError(f"ISOLATION ABORT: Unexpected test MySQL host '{host}'.")
    if db_name.lower() != expected_db:
        raise RuntimeError(
            f"ISOLATION ABORT: Database for role '{role}' must be '{expected_db}', got '{db_name or '<empty>'}'."
        )
    if "bizops_staging" in url.lower():
        raise RuntimeError("ISOLATION ABORT: Forbidden staging identifier found in test DATABASE_URL.")

    return url, user, db_name, port


def assert_no_unsafe_env_overrides(expected_mode: str = "mysql", role: str = "migration_test") -> None:
    """
    Fail closed BEFORE loading config files or backend modules if process environment
    carries unsafe staging, root, bizops_app, bizops_migrator, or mismatched DB overrides.
    """
    if os.environ.get("BIZOPS_ALLOW_ACTIVE_DB", "").strip().lower() in ("1", "true", "yes"):
        raise RuntimeError("ISOLATION ABORT: Active database override forbidden for mutation tests.")

    mode = (expected_mode or "mysql").strip().lower()
    active_sqlite = (PROJECT_ROOT / "backend" / "ai_bizops.db").resolve()
    raw_db_path = (os.environ.get("DB_PATH") or "").strip()
    if raw_db_path:
        resolved_path = Path(raw_db_path).resolve()
        if resolved_path == active_sqlite or "bizops_staging" in str(resolved_path).lower():
            raise RuntimeError(f"ISOLATION ABORT: Unsafe DB_PATH override detected ({resolved_path.name}).")

    for var_name in ("DATABASE_URL", "MYSQL_URL", "MYSQL_DATABASE_URL"):
        raw_val = (os.environ.get(var_name) or "").strip()
        if not raw_val:
            continue
        lowered = raw_val.lower()
        if "bizops_staging" in lowered:
            raise RuntimeError(f"ISOLATION ABORT: Unsafe staging override in {var_name}.")
        if mode == "sqlite":
            if lowered.startswith("mysql") or lowered.startswith("postgres"):
                raise RuntimeError(f"ISOLATION ABORT: Unsafe non-SQLite {var_name} override in SQLite test mode.")
            if raw_val.startswith("sqlite:///"):
                sq_target = Path(raw_val[len("sqlite:///"):]).resolve()
                if sq_target == active_sqlite:
                    raise RuntimeError("ISOLATION ABORT: Refusing active backend/ai_bizops.db override.")
        else:
            try:
                _validate_test_url(raw_val, role=role)
            except RuntimeError as exc:
                raise RuntimeError(f"ISOLATION ABORT: Unsafe environment override in {var_name}: {exc}") from exc


def verify_mysql_isolation_live(database_url: str, role: str = "migration_test") -> Dict[str, object]:
    """Connects directly with role credentials to verify active DB, effective grants, and bizops_staging denial."""
    url, user, db_name, port = _validate_test_url(database_url, role=role)
    expected_user, expected_db = AUTHORIZED_TEST_ROLE_PAIRS[role]
    parsed = urlparse(url)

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
            if str(actual_db or "").lower() != expected_db:
                raise RuntimeError(f"ISOLATION ABORT: Connected DB '{actual_db}' != '{expected_db}'.")
            acct_name = str(actual_user or "").split("@", 1)[0]
            if acct_name != expected_user:
                raise RuntimeError(f"ISOLATION ABORT: Authenticated account '{actual_user}' != '{expected_user}'.")

            # Confirm bizops_staging is unreachable from test/restore account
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
                up = g.upper()
                if "BIZOPS_STAGING" in up:
                    raise RuntimeError(f"ISOLATION ABORT: Grant references bizops_staging: {g}")
                if " ON *.*" in up and "USAGE ON *.*" not in up:
                    raise RuntimeError(f"ISOLATION ABORT: Global *.* grant detected: {g}")
                if role == "restricted_runtime":
                    for forbidden in ("ALL PRIVILEGES", "CREATE ", "ALTER ", "DROP ", "INDEX ", "GRANT OPTION"):
                        if forbidden in up:
                            raise RuntimeError(f"ISOLATION ABORT: Restricted runtime grant has excessive privilege ({forbidden.strip()}): {g}")
                elif role == "restore_verify" and "USAGE ON *.*" not in up:
                    if "BIZOPS_RESTORE_TEST" not in up and "BIZOPS\\_RESTORE\\_TEST" not in up:
                        raise RuntimeError(f"ISOLATION ABORT: Restore account grant escapes bizops_restore_test: {g}")

        return {
            "isolated": True,
            "role": role,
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
    env_file: Optional[Path] = None,
    verify_live: bool = True,
    verbose: bool = True,
    role: str = "migration_test",
) -> Dict[str, object]:
    """
    Configures os.environ strictly from .env.test.local before backend modules are imported.
    Never loads application .env and always aborts on any isolation uncertainty.
    """
    assert_no_unsafe_env_overrides("mysql", role=role)

    env_override = os.environ.get("BIZOPS_TEST_ENV_FILE", "").strip()
    target_env = Path(env_override).resolve() if (env_file is None and env_override) else (env_file or DEFAULT_TEST_ENV_FILE)
    if target_env.name == ".env":
        raise RuntimeError("ISOLATION ABORT: Refusing application .env for destructive tests.")
    if not target_env.exists():
        raise RuntimeError(
            f"ISOLATION ABORT: Missing {target_env}. Run '.venv\\Scripts\\python.exe scripts\\configure_test_mysql.py' first."
        )

    vals = dotenv_values(target_env)
    db_url = str(vals.get("DATABASE_URL") or "").strip()
    url, user, db_name, port = _validate_test_url(db_url, role=role)

    # Clear alternate URL vars to eliminate stale override vectors
    for k in ("MYSQL_URL", "MYSQL_DATABASE_URL", "DB_PATH"):
        os.environ.pop(k, None)

    os.environ["BIZOPS_DISABLE_DOTENV"] = "1"
    os.environ["ENVIRONMENT"] = str(vals.get("ENVIRONMENT") or "development")
    os.environ["USE_MYSQL"] = "true"
    os.environ["DB_BACKEND"] = "mysql"
    os.environ["BIZOPS_ALLOWED_TEST_DB"] = db_name
    os.environ["DATABASE_URL"] = url

    for key in ("SECRET_KEY", "RATE_LIMIT_SALT", "ADMIN_API_KEY", "ALLOWED_ORIGINS", "CORS_ALLOWED_ORIGINS", "SESSION_COOKIE_SECURE"):
        v = vals.get(key)
        if v is not None and str(v).strip():
            os.environ[key] = str(v).strip()

    info: Dict[str, object] = {
        "isolated": True,
        "role": role,
        "database": db_name,
        "user": user,
        "port": port,
        "env_file": target_env.name,
    }
    if verify_live:
        info = verify_mysql_isolation_live(url, role=role)

    if verbose:
        print(
            f"[isolation] Isolated MySQL verified: db={info.get('database')} "
            f"user={user} staging_access=DENIED (env={target_env.name})"
        )
    return info


def activate_isolated_sqlite_env(sqlite_path: Path, verbose: bool = False) -> Path:
    """
    Configures os.environ for an ephemeral isolated SQLite DB before backend modules are imported.
    Refuses active backend/ai_bizops.db, staging URLs, and .env fallback.
    """
    assert_no_unsafe_env_overrides("sqlite")
    resolved = Path(sqlite_path).resolve()
    active_sqlite = (PROJECT_ROOT / "backend" / "ai_bizops.db").resolve()
    if resolved == active_sqlite or "bizops_staging" in str(resolved).lower():
        raise RuntimeError(f"ISOLATION ABORT: Refusing non-isolated SQLite target {resolved}")

    for k in ("MYSQL_URL", "MYSQL_DATABASE_URL"):
        os.environ.pop(k, None)

    os.environ["BIZOPS_DISABLE_DOTENV"] = "1"
    os.environ["ENVIRONMENT"] = "development"
    os.environ["USE_MYSQL"] = "false"
    os.environ["DB_BACKEND"] = "sqlite"
    os.environ["DB_PATH"] = str(resolved)
    os.environ["DATABASE_URL"] = f"sqlite:///{resolved.as_posix()}"
    if not os.environ.get("SECRET_KEY"):
        os.environ["SECRET_KEY"] = secrets.token_urlsafe(48)
    if not os.environ.get("RATE_LIMIT_SALT"):
        os.environ["RATE_LIMIT_SALT"] = secrets.token_urlsafe(48)
    if not os.environ.get("ADMIN_API_KEY"):
        os.environ["ADMIN_API_KEY"] = secrets.token_urlsafe(48)

    if verbose:
        print(f"[isolation] Isolated SQLite verified: path={resolved}")
    return resolved


def assert_isolated_sqlite_engine(engine: Engine, expected_path: Path) -> Path:
    """Runtime guard ensuring SQLAlchemy engine points strictly to expected temporary SQLite file."""
    if engine.dialect.name != "sqlite":
        raise RuntimeError(f"ISOLATION ABORT: Expected sqlite dialect, got {engine.dialect.name}")
    expected = Path(expected_path).resolve()
    active_sqlite = (PROJECT_ROOT / "backend" / "ai_bizops.db").resolve()
    if expected == active_sqlite:
        raise RuntimeError("ISOLATION ABORT: Refusing live backend/ai_bizops.db engine.")
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA database_list;")).fetchall()
        main_file = next((str(r[2]) for r in rows if str(r[1]) == "main"), "")
    if Path(main_file).resolve() != expected:
        raise RuntimeError(f"ISOLATION ABORT: Connected SQLite '{main_file}' != '{expected}'.")
    return expected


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
                "user_settings",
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


def reset_test_rate_limit_bucket(db_mode: str = "mysql", sqlite_path: Optional[str] = None) -> None:
    """Clears ONLY the dedicated test rate_limits table (never active bizops_staging or backend/ai_bizops.db)."""
    mode = (db_mode or "mysql").strip().lower()
    if mode == "sqlite":
        import sqlite3
        default_sqlite = PROJECT_ROOT / "test-results" / ".isolated-db" / "playwright_e2e_test.db"
        target = Path(sqlite_path or os.environ.get("PLAYWRIGHT_DB_PATH") or default_sqlite).resolve()
        isolated_root = (PROJECT_ROOT / "test-results").resolve()
        forbidden_active = (PROJECT_ROOT / "backend" / "ai_bizops.db").resolve()
        if target == forbidden_active or "bizops_staging" in str(target).lower():
            raise RuntimeError(f"ISOLATION ABORT: Refusing non-isolated SQLite target {target}")
        if not str(target).lower().startswith(str(isolated_root).lower() + os.sep):
            raise RuntimeError(f"ISOLATION ABORT: SQLite target must live under test-results/: {target}")
        if not target.exists():
            return
        conn = sqlite3.connect(str(target), timeout=15.0)
        try:
            tbl = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='rate_limits'").fetchone()
            if tbl:
                conn.execute("DELETE FROM rate_limits")
                conn.commit()
        finally:
            conn.close()
        return

    activate_isolated_mysql_env(verify_live=True, verbose=False)
    import backend.database as db
    if db.mysql_engine is None:
        raise RuntimeError("ISOLATION ABORT: mysql_engine unavailable in isolated MySQL mode.")
    assert_isolated_engine(db.mysql_engine)
    reset_test_mysql_tables(db.mysql_engine, tables=("rate_limits",))


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Isolated test environment guard and bucket reset")
    parser.add_argument("--verify", action="store_true", help="Verify isolated MySQL DB and bizops_staging access denial")
    parser.add_argument("--reset-test-rate-limits", action="store_true", help="Clear test rate_limits table inside isolated test DB only")
    parser.add_argument("--mode", default="mysql", choices=["mysql", "sqlite"], help="Target isolated DB backend")
    parser.add_argument("--db-path", default=None, help="Isolated SQLite path inside test-results/")
    args = parser.parse_args()

    if args.verify:
        info = activate_isolated_mysql_env(verify_live=True, verbose=False)
        print(json.dumps({"verified": True, "database": info.get("database"), "staging_denied": info.get("staging_denied")}))
    if args.reset_test_rate_limits:
        reset_test_rate_limit_bucket(db_mode=args.mode, sqlite_path=args.db_path)
        print(json.dumps({"reset_rate_limits": True, "mode": args.mode}))
    if not args.verify and not args.reset_test_rate_limits:
        parser.print_help()
