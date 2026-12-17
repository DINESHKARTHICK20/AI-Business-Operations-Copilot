"""Controlled Active Database Rollout — Phase 3 Migration Executor (008 -> 011).

Executes revisions 009, 010, and 011 sequentially against bizops_staging using a dedicated
least-privilege migration account (`bizops_migrator@localhost`) supplied via masked local
prompt, verifies pre/post conditions and schema-aware integrity parity without touching `.env`,
and halts cleanly without auto-downgrading on any error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.configure_test_mysql import read_masked_password
from scripts.db_baseline import capture_db_baseline, compare_db_baselines
from scripts.mysql_backup_restore import compute_sha256
from scripts.verify_migration_integrity import verify_upgrade_integrity

MIGRATION_STEPS = (
    "009_invoice_idempotency_hash",
    "010_user_settings_persistence",
    "011_performance_indexes",
)

_HOST_SAFE_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _redact_credentials(msg: str) -> str:
    """Scrub URL authority credentials and getaddrinfo host fragments from exception text."""
    redacted = re.sub(r"://[^/\s]+@", "://***:***@", str(msg or ""))
    redacted = re.sub(r"on '[^']*@[^']*'", "on '***@***'", redacted)
    return redacted


def _build_safe_mysql_target(raw_url: str) -> tuple[URL, str, str, int, str]:
    """Normalize MySQL URL via backend.database.normalize_database_url and construct a safe SQLAlchemy URL.

    Prevents '@' or special-character passwords from splitting into malformed hostnames, prevents
    double percent-encoding of already-encoded URLs, and rejects non-hostname targets pre-DNS.
    """
    from backend.database import normalize_database_url

    norm_url = normalize_database_url(raw_url)
    if not norm_url or "://" not in norm_url or "@" not in norm_url:
        raise ValueError("Invalid database connection URL structure.")

    scheme_and_creds, host_and_db = norm_url.rsplit("@", 1)
    drivername, creds = scheme_and_creds.split("://", 1)
    if ":" in creds:
        enc_user, enc_pw = creds.split(":", 1)
    else:
        enc_user, enc_pw = creds, ""

    username = urllib.parse.unquote(enc_user)
    password = urllib.parse.unquote(enc_pw)

    host_port, _, db_and_q = host_and_db.partition("/")
    db_name = db_and_q.split("?", 1)[0]
    host, _, port_str = host_port.partition(":")
    port = int(port_str) if port_str else 3306

    if not host or not _HOST_SAFE_RE.match(host):
        raise ValueError("Malformed or unsafe database hostname after URL normalization.")

    sa_url = URL.create(
        drivername=drivername,
        username=username,
        password=password,
        host=host,
        port=port,
        database=db_name,
    )
    return sa_url, username, host, port, db_name


def _check_migrator_grants_and_isolation(
    mig_url: str,
    *,
    expected_db: str = "bizops_staging",
    expected_user: str = "bizops_migrator",
    allow_test_db_mode: bool = False,
) -> Dict[str, Any]:
    eng = create_engine(mig_url)
    try:
        with eng.connect() as conn:
            actual_db, actual_user_host = conn.execute(text("SELECT DATABASE(), CURRENT_USER()")).fetchone()
            actual_user = str(actual_user_host or "").split("@", 1)[0]
            if str(actual_db or "") != expected_db:
                raise RuntimeError(f"Connected database mismatch: '{actual_db}' != '{expected_db}'")
            if actual_user != expected_user:
                raise RuntimeError(f"Connected account mismatch: '{actual_user}' != '{expected_user}'")

            grants = [str(r[0]) for r in conn.execute(text("SHOW GRANTS FOR CURRENT_USER()")).fetchall()]
            escaped_db = expected_db.replace("_", "\\_")
            scoped_grant_found = False

            for g in grants:
                up = g.upper()
                if "GRANT USAGE ON *.*" in up:
                    continue
                if " ON *.* " in up or "WITH GRANT OPTION" in up or "SUPER" in up:
                    raise RuntimeError(f"ISOLATION ABORT: Excessive global or grant privilege detected: {g}")
                if "ALL PRIVILEGES" in up and not allow_test_db_mode:
                    raise RuntimeError(f"ISOLATION ABORT: Refusing overly broad ALL PRIVILEGES grant on migration account: {g}")
                if f"ON `{expected_db}`.*" in g and not allow_test_db_mode:
                    raise RuntimeError(f"ISOLATION ABORT: Unescaped underscore wildcard in GRANT target ({expected_db}): {g}")
                if f"ON `{escaped_db}`.*" in g:
                    scoped_grant_found = True

            if not scoped_grant_found and not allow_test_db_mode:
                raise RuntimeError(f"Missing strictly escaped grant on `{escaped_db}`.* for {expected_user}")

            forbidden_dbs = ["bizops_test", "bizops_restore_test"] if expected_db == "bizops_staging" else ["bizops_staging", "bizops_restore_test"]
            denied_map: Dict[str, bool] = {}
            for fdb in forbidden_dbs:
                denied = False
                try:
                    conn.execute(text(f"SHOW TABLES FROM `{fdb}`"))
                except Exception:
                    denied = True
                if not denied:
                    raise RuntimeError(f"ISOLATION ABORT: Migration account unexpectedly accessed '{fdb}'!")
                denied_map[fdb] = True

            rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            return {
                "database": str(actual_db),
                "account": str(actual_user_host),
                "grants": grants,
                "escaped_scope_verified": scoped_grant_found or allow_test_db_mode,
                "forbidden_dbs_denied": denied_map,
                "initial_alembic_rev": rev,
            }
    finally:
        eng.dispose()


def _capture_sanitized_failure_schema(url: str) -> Dict[str, Any]:
    eng = create_engine(url)
    try:
        insp = inspect(eng)
        tbls = sorted(insp.get_table_names())
        with eng.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar() if "alembic_version" in tbls else None
        inv_cols = [c["name"] for c in insp.get_columns("invoices")] if "invoices" in tbls else []
        us_cols = [c["name"] for c in insp.get_columns("user_settings")] if "user_settings" in tbls else []
        return {
            "alembic_version": rev,
            "tables_count": len(tbls),
            "tables": tbls,
            "invoices_columns": inv_cols,
            "user_settings_columns": us_cols,
        }
    except Exception as exc:
        return {"inspection_error": type(exc).__name__}
    finally:
        eng.dispose()


def run_phase3_migration(
    *,
    baseline_path: Path,
    backup_path: Path,
    expected_backup_sha256: str,
    target_db: str = "bizops_staging",
    migrator_user: str = "bizops_migrator",
    migrator_url_override: Optional[str] = None,
    passphrase_reader: Optional[Callable[[str], str]] = None,
    allow_test_db_mode: bool = False,
) -> Dict[str, Any]:
    b_path = baseline_path if baseline_path.is_absolute() else (PROJECT_ROOT / baseline_path)
    bak_path = backup_path if backup_path.is_absolute() else (PROJECT_ROOT / backup_path)
    if not b_path.exists():
        raise FileNotFoundError(f"Baseline file missing: {b_path}")
    if not bak_path.exists():
        raise FileNotFoundError(f"Recovery backup file missing: {bak_path}")

    actual_sha = compute_sha256(bak_path)
    if actual_sha.lower() != expected_backup_sha256.lower():
        raise RuntimeError(f"Recovery backup SHA-256 mismatch: {actual_sha} != {expected_backup_sha256}")

    pre_baseline = json.loads(b_path.read_text(encoding="utf-8"))
    if pre_baseline.get("database") != target_db:
        raise RuntimeError(f"Baseline target '{pre_baseline.get('database')}' != '{target_db}'")
    if pre_baseline.get("alembic_revision") != "008_remove_legacy_password":
        raise RuntimeError(f"Expected baseline rev '008_remove_legacy_password', got '{pre_baseline.get('alembic_revision')}'")

    env_map = dotenv_values(PROJECT_ROOT / ".env") if (PROJECT_ROOT / ".env").exists() else {}
    active_raw_url = (env_map.get("DATABASE_URL") or "").strip() if not allow_test_db_mode else (migrator_url_override or "")
    _, _, host, port, _ = _build_safe_mysql_target(active_raw_url)

    if migrator_url_override:
        mig_url = migrator_url_override
    else:
        reader = passphrase_reader or read_masked_password
        mig_pw = reader(f"Enter password for dedicated MySQL account '{migrator_user}@{host}': ")
        if not mig_pw:
            raise ValueError("Empty migration password.")
        enc_pw = urllib.parse.quote(mig_pw, safe="")
        mig_pw = ""
        mig_url = f"mysql+pymysql://{migrator_user}:{enc_pw}@{host}:{port}/{target_db}"
        del enc_pw

    # Task 1 & 2: verify migrator grants, DB isolation & active parity pre-DDL
    mig_env: Optional[Dict[str, str]] = None
    try:
        migrator_info = _check_migrator_grants_and_isolation(
            mig_url,
            expected_db=target_db,
            expected_user=migrator_user,
            allow_test_db_mode=allow_test_db_mode,
        )
        if migrator_info["initial_alembic_rev"] != "008_remove_legacy_password":
            raise RuntimeError(f"Expected initial revision '008_remove_legacy_password', got '{migrator_info['initial_alembic_rev']}'")

        pre_eng = create_engine(mig_url)
        try:
            with pre_eng.connect() as conn:
                my_id = conn.execute(text("SELECT CONNECTION_ID()")).scalar()
                writers = [
                    r[0]
                    for r in conn.execute(
                        text("SELECT ID FROM information_schema.processlist WHERE DB = :db"),
                        {"db": target_db},
                    ).fetchall()
                    if r[0] != my_id
                ]
            if writers and not allow_test_db_mode:
                raise RuntimeError(f"HALT: Active DB connections detected on {target_db}: {writers}")
            live_pre = capture_db_baseline(pre_eng)
            pre_ok, pre_diffs = compare_db_baselines(pre_baseline, live_pre)
            if not pre_ok:
                raise RuntimeError(f"HALT: Pre-migration baseline parity mismatch: {json.dumps(pre_diffs)}")
        finally:
            pre_eng.dispose()

        # Task 3: Execute revisions 009, 010, and 011 sequentially using transient migration URL
        mig_env = os.environ.copy()
        mig_env["BIZOPS_DISABLE_DOTENV"] = "1"
        mig_env["USE_MYSQL"] = "true"
        mig_env["DB_BACKEND"] = "mysql"
        mig_env["DATABASE_URL"] = mig_url
        mig_env["ALEMBIC_DATABASE_URL"] = mig_url
        mig_env["ALEMBIC_EXPECTED_DB"] = target_db
        mig_env["ALEMBIC_EXPECTED_USER"] = migrator_user

        step_results = []
        check_eng = create_engine(mig_url)
        try:
            for target_rev in MIGRATION_STEPS:
                t0 = time.monotonic()
                proc = subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", target_rev],
                    cwd=str(PROJECT_ROOT),
                    env=mig_env,
                    capture_output=True,
                    text=True,
                )
                elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
                with check_eng.connect() as conn:
                    curr_rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
                if proc.returncode != 0 or curr_rev != target_rev:
                    diag = _capture_sanitized_failure_schema(mig_url)
                    return {
                        "status": "FAILED",
                        "failed_at_revision": target_rev,
                        "returncode": proc.returncode,
                        "observed_revision": curr_rev,
                        "stderr_tail": (proc.stderr or "")[-600:],
                        "sanitized_schema_state": diag,
                        "completed_steps": step_results,
                        "action_required": "HALTED cleanly without downgrading or auto-restoring. Request explicit operator approval before recovery.",
                    }
                step_results.append({
                    "revision": target_rev,
                    "status": "APPLIED",
                    "observed_revision": curr_rev,
                    "elapsed_ms": elapsed_ms,
                })
        finally:
            check_eng.dispose()
    finally:
        # Task 5: purge transient migration credentials from dict/memory immediately
        if mig_env is not None:
            mig_env.pop("ALEMBIC_DATABASE_URL", None)
            mig_env.pop("DATABASE_URL", None)
            mig_env.clear()
        mig_url_ref = ""
        del mig_url_ref

    # Task 4: Schema-aware integrity verification using non-migrator engine (read-only)
    verify_raw_url = migrator_url_override if allow_test_db_mode else active_raw_url
    verify_sa_url, _, v_host, v_port, v_db = _build_safe_mysql_target(verify_raw_url)
    read_eng = create_engine(verify_sa_url)
    try:
        integrity_res = verify_upgrade_integrity(
            read_eng,
            pre_baseline,
            expected_from_rev="008_remove_legacy_password",
            expected_to_rev="011_performance_indexes",
        )
    except AssertionError:
        raise
    except Exception as exc:
        raise RuntimeError(
            f"Post-migration read verification failed ({type(exc).__name__}) on {v_host}:{v_port}/{v_db}: {_redact_credentials(str(exc))}"
        ) from None
    finally:
        read_eng.dispose()

    return {
        "status": "PASS",
        "phase": "phase3_active_migration_008_to_011",
        "task1_prechecks": {
            "recovery_backup": str(bak_path.relative_to(PROJECT_ROOT)) if bak_path.is_relative_to(PROJECT_ROOT) else str(bak_path),
            "recovery_sha256": actual_sha,
            "pre_parity_ok": True,
        },
        "task2_migrator_verification": {
            "database": migrator_info["database"],
            "account": migrator_info["account"],
            "grants": migrator_info["grants"],
            "escaped_scope_verified": migrator_info["escaped_scope_verified"],
            "forbidden_dbs_denied": migrator_info["forbidden_dbs_denied"],
        },
        "task3_migration_steps": step_results,
        "task4_integrity_verification": integrity_res,
        "task5_post_migration_safety": {
            "transient_migrator_env_purged": True,
            "next_operator_action": "Lock/revoke bizops_migrator@localhost in MySQL Workbench before Phase 4 runtime grant hardening.",
        },
    }


def verify_post_migration_readonly(
    *,
    baseline_path: Path,
    backup_path: Optional[Path] = None,
    expected_backup_sha256: Optional[str] = None,
    target_db: str = "bizops_staging",
) -> Dict[str, Any]:
    """Read-only Phase 3 Task 2 & Task 3 integrity check without invoking Alembic DDL."""
    b_path = baseline_path if baseline_path.is_absolute() else (PROJECT_ROOT / baseline_path)
    if not b_path.exists():
        raise FileNotFoundError(f"Baseline file missing: {b_path}")
    pre_baseline = json.loads(b_path.read_text(encoding="utf-8"))

    env_map = dotenv_values(PROJECT_ROOT / ".env") if (PROJECT_ROOT / ".env").exists() else {}
    active_raw_url = (env_map.get("DATABASE_URL") or "").strip()
    verify_sa_url, v_user, v_host, v_port, v_db = _build_safe_mysql_target(active_raw_url)
    if v_db != target_db:
        raise RuntimeError(f"Target database mismatch: '{v_db}' != '{target_db}'")

    read_eng = create_engine(verify_sa_url)
    try:
        with read_eng.connect() as conn:
            my_id = conn.execute(text("SELECT CONNECTION_ID()")).scalar()
            actual_db, actual_user = conn.execute(text("SELECT DATABASE(), CURRENT_USER()")).fetchone()
            writers = [
                r[0]
                for r in conn.execute(
                    text("SELECT ID FROM information_schema.processlist WHERE DB = :db"),
                    {"db": target_db},
                ).fetchall()
                if r[0] != my_id
            ]
        integrity_res = verify_upgrade_integrity(
            read_eng,
            pre_baseline,
            expected_from_rev="008_remove_legacy_password",
            expected_to_rev="011_performance_indexes",
        )
    except AssertionError:
        raise
    except Exception as exc:
        raise RuntimeError(
            f"Read-only verification failed ({type(exc).__name__}) on {v_host}:{v_port}/{v_db}: {_redact_credentials(str(exc))}"
        ) from None
    finally:
        read_eng.dispose()

    bak_check: Optional[Dict[str, Any]] = None
    if backup_path is not None:
        bak_p = backup_path if backup_path.is_absolute() else (PROJECT_ROOT / backup_path)
        actual_sha = compute_sha256(bak_p)
        sha_ok = actual_sha.lower() == str(expected_backup_sha256 or "").lower() if expected_backup_sha256 else True
        bak_check = {
            "backup_file": str(bak_p.relative_to(PROJECT_ROOT)) if bak_p.is_relative_to(PROJECT_ROOT) else str(bak_p),
            "exists": bak_p.exists(),
            "bytes": bak_p.stat().st_size if bak_p.exists() else 0,
            "sha256": actual_sha,
            "sha256_matches_expected": sha_ok,
        }

    return {
        "status": "PASS",
        "phase": "phase3_post_migration_readonly_verification",
        "database": str(actual_db),
        "verified_via_account": str(actual_user),
        "other_active_writers": writers,
        "integrity": integrity_res,
        "recovery_backup_check": bak_check,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute Phase 3 active MySQL migration 008 -> 011 safely")
    parser.add_argument("--baseline", type=Path, required=True, help="Maintenance Phase 1 baseline JSON")
    parser.add_argument("--backup", type=Path, help="Verified Phase 2 .sql.enc backup path")
    parser.add_argument("--expected-sha256", help="Verified SHA-256 hex digest of --backup")
    parser.add_argument("--verify-post-migration-only", action="store_true", help="Run read-only post-migration integrity checks without running Alembic")
    args = parser.parse_args()
    try:
        if args.verify_post_migration_only:
            res = verify_post_migration_readonly(
                baseline_path=args.baseline,
                backup_path=args.backup,
                expected_backup_sha256=args.expected_sha256,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get("status") == "PASS" else 1
        if not args.backup or not args.expected_sha256:
            raise SystemExit("--backup and --expected-sha256 are required unless --verify-post-migration-only is set")
        res = run_phase3_migration(
            baseline_path=args.baseline,
            backup_path=args.backup,
            expected_backup_sha256=args.expected_sha256,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("status") == "PASS" else 1
    except (KeyboardInterrupt, EOFError):
        print("\nMigration cancelled cleanly before execution.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
