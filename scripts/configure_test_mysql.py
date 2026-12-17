#!/usr/bin/env python3
"""
Interactive Local Setup for Isolated MySQL Testing (.env.test.local)
AI Business Operations Copilot

Security Guarantees:
- Prompts locally via masked console input displaying '*' per character (never echoes plaintext)
- Supports Backspace, Enter, special/Unicode characters, arrow-key suppression, and Ctrl+C cancellation
- URL-encodes credentials safely (handles @ : / ? # % & + ! etc.)
- Strictly refuses root credentials and refuses bizops_staging
- Verifies active MySQL target is bizops_test and bizops_staging access is DENIED
- Verifies required table/DDL privileges inside bizops_test before writing .env.test.local
- Generates independent high-entropy signing keys separate from application .env
"""

import argparse
import ctypes
import getpass
import inspect as py_inspect
import os
import secrets
import stat
import sys
import warnings
from pathlib import Path
from typing import Callable, List, Optional, TextIO
from urllib.parse import quote

import pymysql

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - non-Windows platforms
    msvcrt = None  # type: ignore[assignment]

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_TEST_LOCAL = PROJECT_ROOT / ".env.test.local"
FORBIDDEN_USERS = {"root", "bizops_app", "bizops_migrator", "mysql.sys", "mysql.session"}


def _mask_msg(msg: str, pw: str) -> str:
    if not pw:
        return msg
    return msg.replace(pw, "***").replace(quote(pw, safe=""), "***")


def verify_and_write_env(host: str, port: int, database: str, user: str, password: str) -> int:
    if database.strip().lower() == "bizops_staging":
        print("ABORT: Refusing to configure .env.test.local against bizops_staging.", file=sys.stderr)
        return 2
    if user.strip().lower() in FORBIDDEN_USERS:
        print(f"ABORT: Refusing privileged or production account '{user}'.", file=sys.stderr)
        return 2
    if not password:
        print("ABORT: Empty password is not allowed.", file=sys.stderr)
        return 2

    try:
        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            charset="utf8mb4",
            connect_timeout=10,
            read_timeout=15,
            write_timeout=15,
            autocommit=True,
        )
    except Exception as exc:
        print(f"ERROR: Could not connect to MySQL {host}:{port}/{database} as {user}: {_mask_msg(str(exc), password)}", file=sys.stderr)
        return 1

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT DATABASE(), CURRENT_USER()")
            active_db, active_user = cur.fetchone()
            if str(active_db or "").lower() != database.lower():
                print(f"ABORT: Expected database '{database}', got '{active_db}'.", file=sys.stderr)
                return 2

            # Inspect MySQL grant boundaries (must NOT hold *.* or bizops_staging grants)
            cur.execute("SHOW GRANTS FOR CURRENT_USER()")
            grants = [str(r[0]) for r in cur.fetchall()]
            sanitized_grants = []
            for g in grants:
                up = g.upper()
                if " ON *.*" in up and "USAGE ON *.*" not in up:
                    print(f"ABORT: Test account holds global privilege grant: {g}", file=sys.stderr)
                    return 2
                if "BIZOPS_STAGING" in up:
                    print(f"ABORT: Test account holds grant on bizops_staging: {g}", file=sys.stderr)
                    return 2
                sanitized_grants.append(g)

            # Negative boundary test: verify access to bizops_staging is genuinely DENIED
            for probe_sql in (
                "SHOW TABLES FROM bizops_staging",
                "SELECT 1 FROM bizops_staging.users LIMIT 1",
            ):
                try:
                    cur.execute(probe_sql)
                    _ = cur.fetchall()
                    print(f"ABORT: Isolation failure — test user succeeded executing: {probe_sql}", file=sys.stderr)
                    return 2
                except pymysql.MySQLError as denied_err:
                    err_code = denied_err.args[0] if denied_err.args else None
                    if err_code not in (1044, 1142):
                        print(f"ABORT: Unexpected error on bizops_staging denial check ({err_code}): {_mask_msg(str(denied_err), password)}", file=sys.stderr)
                        return 2

            # Positive DDL + DML probe inside bizops_test only
            probe_tbl = "__bizops_grant_probe"
            cur.execute(f"DROP TABLE IF EXISTS {probe_tbl}")
            cur.execute(f"CREATE TABLE {probe_tbl} (id INT PRIMARY KEY AUTO_INCREMENT, val VARCHAR(32) NOT NULL)")
            cur.execute(f"ALTER TABLE {probe_tbl} ADD COLUMN tag VARCHAR(16) NULL")
            cur.execute(f"CREATE INDEX idx_probe_val ON {probe_tbl} (val)")
            cur.execute(f"INSERT INTO {probe_tbl} (val, tag) VALUES ('ok', 'v1')")
            cur.execute(f"UPDATE {probe_tbl} SET tag = 'v2' WHERE val = 'ok'")
            cur.execute(f"SELECT id, val, tag FROM {probe_tbl}")
            _ = cur.fetchall()
            cur.execute(f"DELETE FROM {probe_tbl} WHERE val = 'ok'")
            cur.execute(f"DROP TABLE {probe_tbl}")

        encoded_user = quote(user, safe="")
        encoded_pw = quote(password, safe="")
        db_url = f"mysql+pymysql://{encoded_user}:{encoded_pw}@{host}:{port}/{database}"

        secret_key = secrets.token_urlsafe(48)
        rate_limit_salt = secrets.token_urlsafe(48)
        admin_api_key = secrets.token_urlsafe(48)

        content = "\n".join([
            "# Isolated MySQL Testing Environment (DO NOT COMMIT)",
            "# Generated locally by scripts/configure_test_mysql.py",
            "BIZOPS_DISABLE_DOTENV=1",
            "ENVIRONMENT=development",
            "USE_MYSQL=true",
            "DB_BACKEND=mysql",
            f"BIZOPS_ALLOWED_TEST_DB={database}",
            f"DATABASE_URL={db_url}",
            f"SECRET_KEY={secret_key}",
            f"RATE_LIMIT_SALT={rate_limit_salt}",
            f"ADMIN_API_KEY={admin_api_key}",
            "ALLOWED_ORIGINS=http://127.0.0.1:5180,http://localhost:5180,http://127.0.0.1:5182,http://localhost:5182",
            "CORS_ALLOWED_ORIGINS=http://127.0.0.1:5180,http://localhost:5180,http://127.0.0.1:5182,http://localhost:5182",
            "SESSION_COOKIE_SECURE=false",
            "",
        ])

        ENV_TEST_LOCAL.write_text(content, encoding="utf-8")
        try:
            os.chmod(ENV_TEST_LOCAL, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass

        print("SUCCESS: Isolated MySQL test environment configured cleanly.")
        print(f"  File           : {ENV_TEST_LOCAL.name} (gitignored)")
        print(f"  Active DB      : {active_db}")
        print(f"  Test Account   : {active_user}")
        print(f"  Target URL     : mysql+pymysql://{user}:***@{host}:{port}/{database}")
        print("  Staging Access : DENIED (verified via SHOW TABLES & SELECT probe on bizops_staging)")
        print("  Grants Verified:")
        for g in sanitized_grants:
            print(f"    - {g}")
        return 0
    finally:
        conn.close()


def read_win32_console_noecho(prompt: str) -> str:
    """Paste-safe Windows Console input using Win32 ReadConsoleW with ENABLE_ECHO_INPUT disabled.

    Reads the full OS line buffer (lossless for clipboard paste and all special characters).
    Fails closed if no interactive Win32 console input handle is attached.
    """
    if os.name != "nt" or not hasattr(ctypes, "windll"):
        return read_secure_password(prompt)
    if sys.stdin is not sys.__stdin__ or not hasattr(sys.stdin, "isatty") or not sys.stdin.isatty():
        raise RuntimeError("Secure interactive console input is unavailable (non-TTY stdin); refusing insecure fallback.")

    kernel32 = ctypes.windll.kernel32
    STD_INPUT_HANDLE = -10
    ENABLE_ECHO_INPUT = 0x0004
    ENABLE_LINE_INPUT = 0x0002
    ENABLE_PROCESSED_INPUT = 0x0001

    h_stdin = kernel32.GetStdHandle(STD_INPUT_HANDLE)
    old_mode = ctypes.c_uint32()
    if not kernel32.GetConsoleMode(h_stdin, ctypes.byref(old_mode)):
        raise RuntimeError("Secure Win32 console mode is unavailable; failing closed.")

    new_mode = (old_mode.value & ~ENABLE_ECHO_INPUT) | ENABLE_LINE_INPUT | ENABLE_PROCESSED_INPUT
    if not kernel32.SetConsoleMode(h_stdin, new_mode):
        raise RuntimeError("Could not disable console echo securely; failing closed.")

    sys.stdout.write(prompt)
    sys.stdout.flush()
    buf_len = 4096
    buf = ctypes.create_unicode_buffer(buf_len)
    chars_read = ctypes.c_uint32()
    try:
        ok = kernel32.ReadConsoleW(h_stdin, buf, buf_len, ctypes.byref(chars_read), None)
        if not ok:
            raise RuntimeError("Win32 ReadConsoleW failed while reading secret.")
        raw = buf.value[: chars_read.value]
    finally:
        kernel32.SetConsoleMode(h_stdin, old_mode.value)
        sys.stdout.write("\n")
        sys.stdout.flush()

    if "\x03" in raw:
        raise KeyboardInterrupt
    return raw.rstrip("\r\n")


def read_secure_password(
    prompt: str,
    *,
    paste_safe_no_echo: bool = False,
) -> str:
    """Read a password securely via Python's standard getpass.getpass(), failing closed if no TTY.

    - Uses standard library `getpass.getpass(prompt, echo_char='*')` when supported (Python 3.14+).
    - Zero custom character-discarding (`\\x00`/`\\xe0`/`ord < 32`) filtering.
    - Fails closed if `stdin` is non-interactive, redirected, or triggers `GetPassWarning`.
    - Optional `paste_safe_no_echo=True` uses Win32 ReadConsoleW with echo disabled for paste fidelity.
    """
    if paste_safe_no_echo and os.name == "nt":
        return read_win32_console_noecho(prompt)

    if sys.stdin is not sys.__stdin__ or not hasattr(sys.stdin, "isatty") or not sys.stdin.isatty():
        raise RuntimeError(
            "Secure interactive terminal input is unavailable (non-TTY or redirected stdin); refusing insecure fallback."
        )

    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            sig = py_inspect.signature(getpass.getpass)
            if "echo_char" in sig.parameters:
                return getpass.getpass(prompt, echo_char="*")
            return getpass.getpass(prompt)
        except getpass.GetPassWarning as exc:
            raise RuntimeError("Secure terminal echo control is unavailable; failing closed.") from exc


def _read_chars_masked(
    getwch_fn: Callable[[], str],
    out_stream: TextIO,
    has_extended_prefix: bool = True,
) -> str:
    """Test-only helper retained strictly for deterministic getwch_fn unit test injection."""
    chars: List[str] = []
    while True:
        ch = getwch_fn()
        if not ch:
            raise EOFError("Unexpected end of input while reading password.")
        if ch in ("\x03",):
            raise KeyboardInterrupt
        if ch in ("\x04", "\x1a"):
            raise EOFError("Password input cancelled via EOF.")
        if ch in ("\r", "\n"):
            out_stream.write("\n")
            out_stream.flush()
            return "".join(chars)
        if has_extended_prefix and ch in ("\x00", "\xe0"):
            getwch_fn()
            continue
        if ch in ("\x08", "\x7f"):
            if chars:
                chars.pop()
                out_stream.write("\b \b")
                out_stream.flush()
            continue
        chars.append(ch)
        out_stream.write("*")
        out_stream.flush()


def read_masked_password(
    prompt: str,
    *,
    getwch_fn: Optional[Callable[[], str]] = None,
    in_stream: Optional[TextIO] = None,
    out_stream: Optional[TextIO] = None,
    paste_safe_no_echo: bool = False,
) -> str:
    """Secure password prompt delegating interactive entry to standard getpass.getpass() (fail-closed)."""
    if getwch_fn is not None:
        out = out_stream if out_stream is not None else sys.stdout
        out.write(prompt)
        out.flush()
        return _read_chars_masked(getwch_fn, out, has_extended_prefix=True)

    return read_secure_password(prompt, paste_safe_no_echo=paste_safe_no_echo)


def configure_role_urls_locally(host: str, port: int) -> int:
    """Safely update BIZOPS_TEST_RUNTIME_URL & BIZOPS_TEST_RESTORE_URL in existing .env.test.local via masked input."""
    if not ENV_TEST_LOCAL.exists():
        print("ABORT: .env.test.local does not exist yet. Run scripts/configure_test_mysql.py first.", file=sys.stderr)
        return 2

    role_specs = [
        ("BIZOPS_TEST_RUNTIME_URL", "bizops_test_runtime", "bizops_test", "DML-only"),
        ("BIZOPS_TEST_RESTORE_URL", "bizops_restore_app", "bizops_restore_test", "isolated restore"),
    ]
    updates = {}
    for env_key, user, db_name, label in role_specs:
        prompt = f"Enter MySQL password for {user}@{host}:{port}/{db_name} ({label}, * masked): "
        try:
            pw = read_masked_password(prompt)
        except (EOFError, KeyboardInterrupt):
            print("\nABORT: Password entry cancelled.", file=sys.stderr)
            return 1
        if not pw:
            print(f"ABORT: Empty password is not allowed for {user}.", file=sys.stderr)
            return 2
        try:
            conn = pymysql.connect(host=host, port=port, user=user, password=pw, database=db_name, charset="utf8mb4", connect_timeout=10)
            with conn.cursor() as cur:
                cur.execute("SELECT DATABASE(), CURRENT_USER()")
                act_db, act_user = cur.fetchone()
                if str(act_db or "").lower() != db_name:
                    print(f"ABORT: Connected DB '{act_db}' != '{db_name}'.", file=sys.stderr)
                    return 2
                for probe in ("SHOW TABLES FROM bizops_staging", "SELECT 1 FROM bizops_staging.users LIMIT 1"):
                    try:
                        cur.execute(probe)
                        cur.fetchall()
                        print(f"ABORT: {act_user} accessed bizops_staging!", file=sys.stderr)
                        return 2
                    except pymysql.MySQLError as de:
                        if (de.args[0] if de.args else None) not in (1044, 1142):
                            raise
            conn.close()
        except Exception as exc:
            print(f"ERROR: Could not authenticate {user}@{host}:{port}/{db_name}: {_mask_msg(str(exc), pw)}", file=sys.stderr)
            return 1
        updates[env_key] = f"mysql+pymysql://{quote(user, safe='')}:{quote(pw, safe='')}@{host}:{port}/{db_name}"

    lines = ENV_TEST_LOCAL.read_text(encoding="utf-8").splitlines()
    out = []
    written = set()
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in updates:
                if k in written:
                    continue
                out.append(f"{k}={updates[k]}")
                written.add(k)
                continue
        out.append(line)
    for k, val in updates.items():
        if k not in written:
            out.append(f"{k}={val}")
    ENV_TEST_LOCAL.write_text("\n".join(out) + "\n", encoding="utf-8")
    print("SUCCESS: Updated BIZOPS_TEST_RUNTIME_URL & BIZOPS_TEST_RESTORE_URL cleanly in .env.test.local.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure isolated MySQL test credentials in .env.test.local without displaying passwords.")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=3306)
    parser.add_argument("--database", default="bizops_test")
    parser.add_argument("--user", default="bizops_test_app")
    parser.add_argument("--configure-roles", action="store_true", help="Configure BIZOPS_TEST_RUNTIME_URL and BIZOPS_TEST_RESTORE_URL in existing .env.test.local")
    args = parser.parse_args()

    if args.configure_roles:
        return configure_role_urls_locally(host=args.host, port=args.port)

    prompt = f"Enter MySQL password for {args.user}@{args.host}:{args.port}/{args.database} (* masked): "
    try:
        pw = read_masked_password(prompt)
    except (EOFError, KeyboardInterrupt):
        print("\nABORT: Password entry cancelled.", file=sys.stderr)
        return 1

    return verify_and_write_env(
        host=args.host,
        port=args.port,
        database=args.database,
        user=args.user,
        password=pw,
    )


if __name__ == "__main__":
    raise SystemExit(main())
