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
import os
import secrets
import stat
import sys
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
FORBIDDEN_USERS = {"root", "bizops_app", "mysql.sys", "mysql.session"}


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


def _read_chars_masked(
    getwch_fn: Callable[[], str],
    out_stream: TextIO,
    has_extended_prefix: bool = True,
) -> str:
    """Read keystrokes via getwch_fn, echoing '*' per accepted char and supporting Backspace/Enter/Ctrl+C."""
    chars: List[str] = []
    while True:
        ch = getwch_fn()
        if not ch:
            raise EOFError("Unexpected end of input while reading password.")
        if ch in ("\x03",):  # Ctrl+C
            raise KeyboardInterrupt
        if ch in ("\x04", "\x1a"):  # Ctrl+D / Ctrl+Z
            raise EOFError("Password input cancelled via EOF.")
        if ch in ("\r", "\n"):
            out_stream.write("\n")
            out_stream.flush()
            return "".join(chars)
        if has_extended_prefix and ch in ("\x00", "\xe0"):
            # Consume extended scan code (arrows, F-keys, Home/End/Delete) so nothing leaks into password.
            getwch_fn()
            continue
        if ch in ("\x08", "\x7f"):  # Backspace / DEL
            if chars:
                chars.pop()
                out_stream.write("\b \b")
                out_stream.flush()
            continue
        if ord(ch) < 32:
            # Ignore other non-printable ASCII control characters cleanly.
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
) -> str:
    """
    Windows PowerShell & POSIX compatible masked password prompt displaying '*' per character.
    Never displays raw characters, never uses shell history, and handles special chars & Ctrl+C.
    """
    out = out_stream if out_stream is not None else sys.stdout
    inp = in_stream if in_stream is not None else sys.stdin

    out.write(prompt)
    out.flush()

    if getwch_fn is not None:
        return _read_chars_masked(getwch_fn, out, has_extended_prefix=True)

    if msvcrt is not None and inp is sys.stdin and hasattr(inp, "isatty") and inp.isatty():
        return _read_chars_masked(msvcrt.getwch, out, has_extended_prefix=True)

    if hasattr(inp, "isatty") and inp.isatty():
        try:
            import termios
            import tty
        except ImportError:
            pass
        else:  # pragma: no cover - POSIX interactive terminal fallback
            fd = inp.fileno()
            old_settings = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                return _read_chars_masked(lambda: inp.read(1), out, has_extended_prefix=False)
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

    # Non-interactive pipe fallback (no echo)
    line = inp.readline()
    out.write("\n")
    out.flush()
    if line == "":
        raise EOFError("No password provided on standard input.")
    return line.rstrip("\r\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure isolated MySQL test credentials in .env.test.local without displaying passwords.")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=3306)
    parser.add_argument("--database", default="bizops_test")
    parser.add_argument("--user", default="bizops_test_app")
    args = parser.parse_args()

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
