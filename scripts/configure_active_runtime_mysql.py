"""Phase 4 Active Runtime Permission & Masked .env Credential Updater.

Safely updates active `.env` DATABASE_URL for `bizops_app@localhost` -> `bizops_staging` using
Windows-compatible masked password entry (`*` per char), URL-encodes special characters cleanly,
verifies least-privilege DML grants (`SELECT, INSERT, UPDATE, DELETE` on escaped `bizops\\_staging`),
and verifies DDL/cross-DB denial plus schema-aware baseline parity without mutating records.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from dotenv import dotenv_values
import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.configure_test_mysql import read_secure_password
from scripts.mysql_backup_restore import _restrict_windows_acl
from scripts.run_active_migration_008_to_011 import (
    _build_safe_mysql_target,
    _redact_credentials,
    verify_post_migration_readonly,
)

ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_BASELINE = Path(
    r"C:\Users\karth\.gemini\antigravity\brain\78c18178-caf0-4b2e-a0e6-33c7ff6da829\scratch\maintenance_phase1_staging_baseline.json"
)
DEFAULT_RECOVERY_BACKUP = PROJECT_ROOT / "backups" / "bizops_staging_premig011_20261216_153002_8572.sql.enc"
DEFAULT_RECOVERY_SHA256 = "a71cd560807ed7b82344cd5313efdb5deae4a5127684b61579a90ab04ab96b40"

_FORBIDDEN_GRANT_TOKENS = (
    "ALL PRIVILEGES",
    "CREATE",
    "ALTER",
    "DROP",
    "INDEX",
    "REFERENCES",
    "GRANT OPTION",
    "SUPER",
    "FILE",
    "PROCESS",
    "RELOAD",
    "SHUTDOWN",
    "SHOW DATABASES",
    "LOCK TABLES",
    "TRIGGER",
    "EVENT",
    "CREATE ROUTINE",
    "ALTER ROUTINE",
    "EXECUTE",
    "CREATE VIEW",
    "CREATE TEMPORARY TABLES",
)


def _validate_dml_only_grants(
    grants: List[str],
    *,
    expected_db: str = "bizops_staging",
    expected_user: str = "bizops_app",
) -> Dict[str, Any]:
    escaped_db = expected_db.replace("_", "\\_")
    found_escaped_dml = False

    for g in grants:
        up = g.upper()
        if "GRANT USAGE ON *.*" in up:
            continue
        if " ON *.* " in up:
            raise RuntimeError(f"PERMISSION ABORT: Unexpected global *.* grant for {expected_user}: {g}")
        for tok in _FORBIDDEN_GRANT_TOKENS:
            if tok in up:
                raise RuntimeError(f"PERMISSION ABORT: Excessive privilege '{tok}' remains on {expected_user}: {g}")
        if f"ON `{expected_db}`.*" in g:
            raise RuntimeError(
                f"PERMISSION ABORT: Unescaped underscore wildcard detected on `{expected_db}`.* — expected escaped `{escaped_db}`.*"
            )
        if f"ON `{escaped_db}`.*" in g:
            # Verify exact required DML set is present
            for req in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                if req not in up:
                    raise RuntimeError(f"PERMISSION ABORT: Missing required DML privilege '{req}' in grant: {g}")
            found_escaped_dml = True

    if not found_escaped_dml:
        raise RuntimeError(f"PERMISSION ABORT: Missing escaped DML grant on `{escaped_db}`.* for {expected_user}")

    return {
        "escaped_scope_verified": True,
        "dml_only_verified": True,
        "grants": grants,
    }


def _verify_effective_privileges_and_cross_db_readonly(
    sa_url: URL,
    *,
    expected_db: str = "bizops_staging",
    expected_user: str = "bizops_app",
    forbidden_dbs: tuple[str, ...] = ("bizops_test", "bizops_restore_test", "mysql"),
) -> Dict[str, Any]:
    """Verify effective MySQL privileges and cross-DB isolation strictly read-only (zero DDL against business DB)."""
    eng = create_engine(sa_url)
    escaped_db = expected_db.replace("_", "\\_")
    cross_db_results: Dict[str, bool] = {}
    try:
        with eng.connect() as conn:
            # 1. Inspect effective schema privileges via information_schema.SCHEMA_PRIVILEGES (read-only)
            schema_priv_rows = conn.execute(
                text(
                    "SELECT TABLE_SCHEMA, PRIVILEGE_TYPE FROM information_schema.SCHEMA_PRIVILEGES "
                    "WHERE GRANTEE LIKE :grantee_pat"
                ),
                {"grantee_pat": f"'{expected_user}'@%"},
            ).fetchall()
            granted_schemas = {str(r[0]) for r in schema_priv_rows}
            effective_privs = sorted({str(r[1]).upper() for r in schema_priv_rows if str(r[0]) in (expected_db, escaped_db)})

            # 2. Inspect effective global privileges via information_schema.USER_PRIVILEGES (read-only)
            global_priv_rows = conn.execute(
                text(
                    "SELECT PRIVILEGE_TYPE FROM information_schema.USER_PRIVILEGES "
                    "WHERE GRANTEE LIKE :grantee_pat"
                ),
                {"grantee_pat": f"'{expected_user}'@%"},
            ).fetchall()
            global_privs = sorted({str(r[0]).upper() for r in global_priv_rows})

            if global_privs != ["USAGE"]:
                raise RuntimeError(f"PERMISSION ABORT: Unexpected global USER_PRIVILEGES on {expected_user}: {global_privs}")
            if granted_schemas != {escaped_db}:
                raise RuntimeError(
                    f"PERMISSION ABORT: Expected schema privilege strictly on '{escaped_db}', got {sorted(granted_schemas)}"
                )
            if effective_privs != ["DELETE", "INSERT", "SELECT", "UPDATE"]:
                raise RuntimeError(
                    f"PERMISSION ABORT: Expected effective DML privileges ['DELETE', 'INSERT', 'SELECT', 'UPDATE'], got {effective_privs}"
                )

            # 3. Read-only cross-database isolation checks (no DDL or writes anywhere)
            for fdb in forbidden_dbs:
                denied = False
                try:
                    conn.execute(text(f"SHOW TABLES FROM `{fdb}`"))
                except Exception:
                    denied = True
                if not denied:
                    raise RuntimeError(f"ISOLATION ABORT: SHOW TABLES FROM `{fdb}` succeeded unexpectedly!")
                cross_db_results[f"{fdb}_show_denied"] = True

                if fdb in ("bizops_test", "bizops_restore_test"):
                    sel_denied = False
                    try:
                        conn.execute(text(f"SELECT 1 FROM `{fdb}`.users LIMIT 1"))
                    except Exception:
                        sel_denied = True
                    if not sel_denied:
                        raise RuntimeError(f"ISOLATION ABORT: SELECT FROM `{fdb}`.users succeeded unexpectedly!")
                    cross_db_results[f"{fdb}_select_denied"] = True
    finally:
        eng.dispose()

    return {
        "verification_mode": "non_mutating_effective_grant_inspection",
        "effective_schema_targets": sorted(granted_schemas),
        "effective_schema_privileges": effective_privs,
        "effective_global_privileges": global_privs,
        "cross_db_denials": cross_db_results,
    }


def probe_ddl_denial_isolated_only(sa_url: URL, *, target_db: str) -> Dict[str, bool]:
    """Isolated-DB-only disposable DDL denial test. Refuses bizops_staging and never touches business tables."""
    if target_db.strip().lower() == "bizops_staging":
        raise RuntimeError("SAFETY ABORT: Destructive/DDL permission probes are forbidden against active bizops_staging.")

    eng = create_engine(sa_url)
    disposable_tbl = f"_isolated_ddl_probe_{os.getpid()}"
    ddl_probes = {
        "ddl_create_denied": f"CREATE TABLE `{disposable_tbl}` (id INT)",
        "ddl_alter_denied": f"ALTER TABLE `{disposable_tbl}` COMMENT 'isolated_probe'",
        "ddl_drop_denied": f"DROP TABLE IF EXISTS `{disposable_tbl}`",
        "ddl_index_denied": f"CREATE INDEX `_idx_{disposable_tbl}` ON `{disposable_tbl}` (id)",
    }
    ddl_results: Dict[str, bool] = {}
    try:
        with eng.connect() as conn:
            for key, sql in ddl_probes.items():
                denied = False
                try:
                    conn.execute(text(sql))
                    conn.rollback()
                except Exception:
                    denied = True
                if not denied:
                    raise RuntimeError(f"SECURITY ABORT: {key} was NOT denied in isolated '{target_db}'!")
                ddl_results[key] = True
    finally:
        eng.dispose()
    return ddl_results


def _atomic_write_restricted_env(env_path: Path, content: str) -> None:
    """Atomically write updated `.env` via restricted temp sibling + fsync + os.replace."""
    tmp_path = env_path.with_name(f".{env_path.name}.tmp.{os.getpid()}")
    try:
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        _restrict_windows_acl(tmp_path)
        os.replace(tmp_path, env_path)
        _restrict_windows_acl(env_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _update_env_database_url_text(env_text: str, new_database_url: str) -> str:
    """Update only DATABASE_URL line cleanly, preserving all other keys, comments, and line endings."""
    line_sep = "\r\n" if "\r\n" in env_text else "\n"
    lines = env_text.splitlines()
    updated = False
    out_lines: List[str] = []
    for line in lines:
        if re.match(r"^\s*DATABASE_URL\s*=", line):
            out_lines.append(f"DATABASE_URL={new_database_url}")
            updated = True
        else:
            out_lines.append(line)
    if not updated:
        out_lines.append(f"DATABASE_URL={new_database_url}")
    trailing = line_sep if env_text.endswith(("\n", "\r")) or not env_text else ""
    return line_sep.join(out_lines) + trailing


def verify_active_runtime_state(
    *,
    baseline_path: Path = DEFAULT_BASELINE,
    backup_path: Path = DEFAULT_RECOVERY_BACKUP,
    expected_sha256: str = DEFAULT_RECOVERY_SHA256,
    env_path: Path = ENV_PATH,
    expected_db: str = "bizops_staging",
    expected_user: str = "bizops_app",
    forbidden_dbs: tuple[str, ...] = ("bizops_test", "bizops_restore_test", "mysql"),
    skip_baseline_integrity: bool = False,
) -> Dict[str, Any]:
    """Verify `.env` runtime account identity, DML-only escaped grants, DDL/cross-DB denial, and staging baseline."""
    if not env_path.exists():
        raise FileNotFoundError(f"Environment file not found: {env_path}")
    env_map = dotenv_values(env_path)
    raw_url = (env_map.get("DATABASE_URL") or "").strip()
    sa_url, parsed_user, host, port, db_name = _build_safe_mysql_target(raw_url)

    if db_name != expected_db:
        raise RuntimeError(f"Expected DATABASE_URL database '{expected_db}', got '{db_name}'")
    if parsed_user != expected_user:
        raise RuntimeError(f"Expected DATABASE_URL user '{expected_user}', got '{parsed_user}'")

    eng = create_engine(sa_url)
    try:
        with eng.connect() as conn:
            actual_db, actual_user_host = conn.execute(text("SELECT DATABASE(), CURRENT_USER()")).fetchone()
            actual_user = str(actual_user_host or "").split("@", 1)[0]
            if str(actual_db or "") != expected_db or actual_user != expected_user:
                raise RuntimeError(f"Connected identity mismatch: {actual_user_host} / {actual_db}")
            grants = [str(r[0]) for r in conn.execute(text("SHOW GRANTS FOR CURRENT_USER()")).fetchall()]
    except Exception as exc:
        if isinstance(exc, RuntimeError) and exc.args and "PERMISSION ABORT" in str(exc):
            raise
        raise RuntimeError(
            f"Runtime connection verification failed ({type(exc).__name__}) on {host}:{port}/{db_name}: {_redact_credentials(str(exc))}"
        ) from None
    finally:
        eng.dispose()

    grant_info = _validate_dml_only_grants(grants, expected_db=expected_db, expected_user=expected_user)
    effective_and_isolation_info = _verify_effective_privileges_and_cross_db_readonly(
        sa_url,
        expected_db=expected_db,
        expected_user=expected_user,
        forbidden_dbs=forbidden_dbs,
    )

    integrity_res: Optional[Dict[str, Any]] = None
    if not skip_baseline_integrity:
        integrity_res = verify_post_migration_readonly(
            baseline_path=baseline_path,
            backup_path=backup_path,
            expected_backup_sha256=expected_sha256,
            target_db=expected_db,
        )

    backups_dir = PROJECT_ROOT / "backups"
    backups_count = len(list(backups_dir.iterdir())) if backups_dir.exists() else 0
    git_ignored = (
        subprocess.run(["git", "check-ignore", "-q", str(env_path)], cwd=str(PROJECT_ROOT), capture_output=True).returncode
        == 0
    )

    return {
        "status": "PASS",
        "phase": "phase4_active_runtime_verification",
        "account": f"{expected_user}@{host}",
        "database": db_name,
        "grant_verification": grant_info,
        "effective_privilege_inspection": effective_and_isolation_info,
        "integrity_verification": integrity_res,
        "backups_preserved_count": backups_count,
        "env_git_ignored": git_ignored,
    }


def read_gui_password_dialog(
    account_label: str,
    *,
    min_length: int = 12,
    tk_mod: Any = None,
) -> str:
    """Secure local Tkinter password & confirmation dialog (never uses msvcrt or ReadConsoleW).

    Masks characters with '*', supports Ctrl+V / Shift+Insert / Right-click paste, preserves every
    character verbatim, wipes widgets on exit, and fails closed if GUI initialization fails.
    """
    try:
        tk = tk_mod if tk_mod is not None else __import__("tkinter")
        root = tk.Tk()
    except Exception as exc:
        raise RuntimeError(
            f"Tkinter GUI initialization failed ({type(exc).__name__}); failing closed without modifying .env."
        ) from None

    result: Dict[str, Optional[str]] = {"password": None, "cancelled": "1"}
    try:
        root.title("MySQL Runtime Credential Update")
        root.resizable(False, False)
        root.attributes("-topmost", True)

        frame = tk.Frame(root, padx=16, pady=14)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text=f"Enter rotated MySQL password for:\n{account_label}",
            justify="left",
            font=("Segoe UI", 10, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        tk.Label(frame, text="Password:").grid(row=1, column=0, sticky="w", pady=4)
        entry1 = tk.Entry(frame, show="*", width=36)
        entry1.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=4)

        tk.Label(frame, text="Confirm password:").grid(row=2, column=0, sticky="w", pady=4)
        entry2 = tk.Entry(frame, show="*", width=36)
        entry2.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=4)

        len_var = tk.StringVar(value="Entered length: 0 characters")
        status_var = tk.StringVar(value="")
        tk.Label(frame, textvariable=len_var, fg="#475569", font=("Segoe UI", 9)).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )
        tk.Label(frame, textvariable=status_var, fg="#b91c1c", font=("Segoe UI", 9)).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(2, 8)
        )

        def _update_len(_event=None):
            len_var.set(f"Entered length: {len(entry1.get())} characters")

        def _attach_paste_menu(widget):
            menu = tk.Menu(widget, tearoff=0)
            menu.add_command(label="Paste", command=lambda: (widget.event_generate("<<Paste>>"), widget.after(10, _update_len)))
            menu.add_command(label="Clear", command=lambda: (widget.delete(0, "end"), _update_len()))
            widget.bind("<Button-3>", lambda ev: menu.tk_popup(ev.x_root, ev.y_root))
            widget.bind("<KeyRelease>", _update_len)
            widget.bind("<<Paste>>", lambda _ev: widget.after(10, _update_len))

        _attach_paste_menu(entry1)
        _attach_paste_menu(entry2)

        def _on_ok(_event=None):
            p1 = entry1.get()
            p2 = entry2.get()
            if len(p1) < min_length or not p1.strip():
                status_var.set(f"Password must be at least {min_length} non-whitespace characters.")
                return
            if p1 != p2:
                status_var.set("Passwords do not match. Re-enter both fields.")
                entry2.delete(0, "end")
                return
            result["password"] = p1
            result["cancelled"] = None
            entry1.delete(0, "end")
            entry2.delete(0, "end")
            root.destroy()

        def _on_cancel(_event=None):
            entry1.delete(0, "end")
            entry2.delete(0, "end")
            result["password"] = None
            result["cancelled"] = "1"
            root.destroy()

        btn_row = tk.Frame(frame)
        btn_row.grid(row=5, column=0, columnspan=2, sticky="e", pady=(4, 0))
        tk.Button(btn_row, text="Cancel", width=10, command=_on_cancel).pack(side="right", padx=(6, 0))
        tk.Button(btn_row, text="Verify & Save", width=14, command=_on_ok).pack(side="right")

        root.protocol("WM_DELETE_WINDOW", _on_cancel)
        root.bind("<Escape>", _on_cancel)
        root.bind("<Return>", _on_ok)
        entry1.focus_set()
        root.mainloop()
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    if result["cancelled"] is not None or result["password"] is None:
        raise KeyboardInterrupt("GUI password prompt cancelled by operator.")
    return result["password"]


def rotate_active_env_password_interactive(
    *,
    env_path: Path = ENV_PATH,
    baseline_path: Path = DEFAULT_BASELINE,
    backup_path: Path = DEFAULT_RECOVERY_BACKUP,
    expected_sha256: str = DEFAULT_RECOVERY_SHA256,
    passphrase_reader: Optional[Callable[[str], str]] = None,
    paste_safe_no_echo: bool = False,
    gui_password: bool = False,
    expected_db: str = "bizops_staging",
    expected_user: str = "bizops_app",
    expected_host: str = "localhost",
    expected_port: int = 3306,
    forbidden_dbs: tuple[str, ...] = ("bizops_test", "bizops_restore_test", "mysql"),
    skip_baseline_integrity: bool = False,
) -> Dict[str, Any]:
    """Prompt locally for rotated bizops_app password, test direct PyMySQL + URL.create() + DML-only
    grants BEFORE atomically updating `.env` with URL-encoded password & ACL lock, then verify."""
    if not env_path.exists():
        raise FileNotFoundError(f"Active .env not found: {env_path}")

    env_map = dotenv_values(env_path)
    raw_old = (env_map.get("DATABASE_URL") or "").strip()
    _, parsed_user, host, port, db_name = _build_safe_mysql_target(raw_old)
    if db_name != expected_db:
        raise RuntimeError(f"Refusing update: active .env targets '{db_name}', expected '{expected_db}'")
    if parsed_user != expected_user:
        raise RuntimeError(f"Refusing update: active .env user '{parsed_user}', expected '{expected_user}'")
    if host != expected_host or port != expected_port:
        raise RuntimeError(f"Refusing update: active .env target '{host}:{port}' != '{expected_host}:{expected_port}'")

    if passphrase_reader is not None:
        pw1 = passphrase_reader(f"Enter new rotated password for MySQL '{expected_user}@{host}' (min 12 chars): ")
        if len(pw1) < 12 or not pw1.strip():
            raise ValueError("Password must be at least 12 non-empty characters.")
        pw2 = passphrase_reader(f"Confirm new password for MySQL '{expected_user}@{host}': ")
        if pw1 != pw2:
            raise ValueError("Passwords do not match; .env was NOT modified.")
    elif gui_password:
        pw1 = read_gui_password_dialog(f"{expected_user}@{host}:{port}/{expected_db}")
        pw2 = pw1
    else:
        pw1 = read_secure_password(
            f"Enter new rotated password for MySQL '{expected_user}@{host}' (min 12 chars): ",
            paste_safe_no_echo=paste_safe_no_echo,
        )
        if len(pw1) < 12 or not pw1.strip():
            raise ValueError("Password must be at least 12 non-empty characters.")
        pw2 = read_secure_password(
            f"Confirm new password for MySQL '{expected_user}@{host}': ",
            paste_safe_no_echo=paste_safe_no_echo,
        )
        if pw1 != pw2:
            raise ValueError("Passwords do not match; .env was NOT modified.")

    enc_pw = urllib.parse.quote(pw1, safe="")
    candidate_raw_url = f"mysql+pymysql://{expected_user}:{enc_pw}@{host}:{port}/{expected_db}"
    sa_url = URL.create(
        drivername="mysql+pymysql",
        username=expected_user,
        password=pw1,
        host=host,
        port=port,
        database=expected_db,
    )
    pw_fragments_to_scrub = (pw1, enc_pw)

    # Task 2a: Direct PyMySQL authentication bypassing ALL URL parsing
    direct_auth_ok = False
    sqlalchemy_auth_ok = False
    try:
        try:
            direct_conn = pymysql.connect(
                host=host,
                port=port,
                user=expected_user,
                password=pw1,
                database=expected_db,
                charset="utf8mb4",
                connect_timeout=10,
            )
            try:
                with direct_conn.cursor() as cur:
                    cur.execute("SELECT DATABASE(), CURRENT_USER()")
                    d_db, d_user = cur.fetchone()
                    if str(d_db or "") != expected_db or str(d_user or "").split("@", 1)[0] != expected_user:
                        raise RuntimeError(f"Direct PyMySQL target mismatch: {d_user} / {d_db}")
                direct_auth_ok = True
            finally:
                direct_conn.close()
        except Exception as exc:
            msg = _redact_credentials(str(exc))
            for frag in pw_fragments_to_scrub:
                if frag:
                    msg = msg.replace(frag, "***")
            hint = ""
            if ("1045" in msg or "Access denied" in msg) and not gui_password:
                hint = " Retry with --gui-password if terminal input altered pasted characters."
            raise RuntimeError(
                f"Direct PyMySQL auth failed for {expected_user}@{host}:{port}/{expected_db} (active .env NOT modified): {msg}{hint}"
            ) from None

        # Task 2b: Compare against SQLAlchemy URL.create() + DML-only grant validation
        test_eng = create_engine(sa_url)
        try:
            with test_eng.connect() as conn:
                conn_db, conn_user = conn.execute(text("SELECT DATABASE(), CURRENT_USER()")).fetchone()
                if str(conn_db or "") != expected_db or str(conn_user or "").split("@", 1)[0] != expected_user:
                    raise RuntimeError(f"SQLAlchemy URL.create() mismatch before .env write: {conn_user} / {conn_db}")
                grants = [str(r[0]) for r in conn.execute(text("SHOW GRANTS FOR CURRENT_USER()")).fetchall()]
            _validate_dml_only_grants(grants, expected_db=expected_db, expected_user=expected_user)
            sqlalchemy_auth_ok = True
        except Exception as exc:
            msg = _redact_credentials(str(exc))
            for frag in pw_fragments_to_scrub:
                if frag:
                    msg = msg.replace(frag, "***")
            raise RuntimeError(
                f"SQLAlchemy URL.create() check failed after direct PyMySQL auth succeeded (active .env NOT modified): {msg}"
            ) from None
        finally:
            test_eng.dispose()
    finally:
        pw1 = ""
        pw2 = ""
        del enc_pw
        pw_fragments_to_scrub = ("", "")

    original_text = env_path.read_text(encoding="utf-8")
    new_text = _update_env_database_url_text(original_text, candidate_raw_url)
    del candidate_raw_url
    _atomic_write_restricted_env(env_path, new_text)

    res = verify_active_runtime_state(
        baseline_path=baseline_path,
        backup_path=backup_path,
        expected_sha256=expected_sha256,
        env_path=env_path,
        expected_db=expected_db,
        expected_user=expected_user,
        forbidden_dbs=forbidden_dbs,
        skip_baseline_integrity=skip_baseline_integrity,
    )
    res["auth_comparison"] = {
        "target": f"{expected_user}@{host}:{port}/{expected_db}",
        "direct_pymysql_auth": direct_auth_ok,
        "sqlalchemy_url_create_auth": sqlalchemy_auth_ok,
        "input_mode": "gui_tkinter" if (gui_password and passphrase_reader is None) else ("paste_safe_no_echo" if paste_safe_no_echo else "getpass_or_reader"),
    }
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure & verify Phase 4 active runtime MySQL credentials cleanly")
    parser.add_argument("--verify-only", action="store_true", help="Verify active .env runtime permissions, DDL denial & integrity without editing .env")
    parser.add_argument("--gui-password", action="store_true", help="Use local masked Tkinter GUI password dialog with clipboard paste")
    parser.add_argument("--paste-safe", action="store_true", help="Use native Win32 echo-off ReadConsoleW line input (when pasting in console)")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE, help="Maintenance Phase 1 baseline JSON path")
    parser.add_argument("--backup", type=Path, default=DEFAULT_RECOVERY_BACKUP, help="Verified recovery .sql.enc path")
    parser.add_argument("--expected-sha256", default=DEFAULT_RECOVERY_SHA256, help="Expected SHA-256 of --backup")
    args = parser.parse_args()

    try:
        if args.verify_only:
            res = verify_active_runtime_state(
                baseline_path=args.baseline,
                backup_path=args.backup,
                expected_sha256=args.expected_sha256,
            )
        else:
            res = rotate_active_env_password_interactive(
                baseline_path=args.baseline,
                backup_path=args.backup,
                expected_sha256=args.expected_sha256,
                paste_safe_no_echo=args.paste_safe,
                gui_password=args.gui_password,
            )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("status") == "PASS" else 1
    except (KeyboardInterrupt, EOFError):
        print("\nConfiguration cancelled cleanly; .env left unchanged.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "FAILED",
                    "error": _redact_credentials(str(exc)),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

