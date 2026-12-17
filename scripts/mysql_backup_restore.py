"""Safe binary-safe MySQL backup, AES-256-GCM encryption, and isolated restore utility.

Design guarantees:
- Uses native `mysqldump --result-file=...` (never PowerShell `>` redirection / UTF-16 mangling).
- Uses binary-safe stdin (`open(..., 'rb')`) with `mysql --default-character-set=utf8mb4`.
- Creates unique timestamped filenames; refuses to overwrite existing backup files.
- Passes credentials via a locked-down temporary defaults-extra-file (never CLI flags or stdout).
- Applies Windows `icacls` user-only ACLs on temp credential files and generated backups.
- Supports SHA-256 manifest verification and AES-256-GCM authenticated encryption (.enc).
- Refuses restoring onto `bizops_staging` unless `--allow-active-staging-restore` is explicitly supplied.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MYSQL_BIN_DEFAULT = Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin")
ENC_MAGIC = b"BIZOPS_ENC_V1\x00"


class BackupChecksumError(RuntimeError):
    """Raised when encrypted backup SHA-256 or archive header integrity verification fails."""


class BackupAuthenticationError(RuntimeError):
    """Raised when AES-256-GCM authentication tag verification fails during decryption."""


def _find_mysql_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    candidate = MYSQL_BIN_DEFAULT / f"{name}.exe"
    if candidate.exists():
        return str(candidate)
    raise FileNotFoundError(f"Required MySQL binary '{name}' not found on PATH or in {MYSQL_BIN_DEFAULT}.")


def _restrict_windows_acl(path: Path) -> None:
    """Restrict file access strictly to the current Windows user account."""
    if os.name != "nt" or not path.exists():
        return
    user = os.environ.get("USERNAME") or os.getlogin()
    subprocess.run(
        ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
        capture_output=True,
        text=True,
        check=True,
    )


def _create_temp_cnf(url: str) -> tuple[Path, Path, str, str, int]:
    from backend.database import normalize_database_url
    parsed = urllib.parse.urlparse(normalize_database_url(url))
    host = parsed.hostname or "localhost"
    port = int(parsed.port or 3306)
    user = urllib.parse.unquote(parsed.username or "")
    password = urllib.parse.unquote(parsed.password or "")
    db_name = (parsed.path or "").lstrip("/")
    if not user or not db_name:
        raise ValueError("Database URL must include username and database name.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="bizops_mycnf_"))
    cnf_path = tmp_dir / "client.cnf"
    esc_pw = password.replace("\\", "\\\\").replace('"', '\\"')
    cnf_path.write_text(
        f"[client]\nhost={host}\nport={port}\nuser={user}\npassword=\"{esc_pw}\"\n",
        encoding="utf-8",
    )
    _restrict_windows_acl(cnf_path)
    return tmp_dir, cnf_path, db_name, host, port


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_sql_dump_file(dump_path: Path, expected_sha256: Optional[str] = None) -> str:
    if not dump_path.exists() or dump_path.stat().st_size == 0:
        raise RuntimeError(f"Backup file missing or empty: {dump_path}")
    actual_sha = compute_sha256(dump_path)
    if expected_sha256 and actual_sha.lower() != expected_sha256.lower():
        raise RuntimeError(f"Checksum mismatch for {dump_path.name}: expected {expected_sha256}, got {actual_sha}")

    with dump_path.open("rb") as fh:
        raw = fh.read()
    # Reject UTF-16 BOM / encoding corruption
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise RuntimeError(f"Invalid UTF-16 encoding detected in {dump_path.name}; binary UTF-8 required.")
    decoded = raw.decode("utf-8")
    if "CREATE TABLE" not in decoded or "Dump completed" not in decoded[-512:]:
        raise RuntimeError(f"Backup completeness check failed on {dump_path.name} (missing DDL or completion marker).")
    return actual_sha


def _derive_enc_key(passphrase: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=600_000)
    return kdf.derive(passphrase.encode("utf-8"))


def encrypt_backup_file(src_sql: Path, dst_enc: Path, passphrase: str) -> str:
    if dst_enc.exists():
        raise FileExistsError(f"Refusing to overwrite existing encrypted backup: {dst_enc}")
    if len(passphrase) < 12:
        raise ValueError("Encryption passphrase must be at least 12 characters.")
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_enc_key(passphrase, salt)
    plaintext = src_sql.read_bytes()
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, ENC_MAGIC)
    dst_enc.write_bytes(ENC_MAGIC + salt + nonce + ciphertext)
    _restrict_windows_acl(dst_enc)
    return compute_sha256(dst_enc)


def decrypt_backup_to_temp(src_enc: Path, out_dir: Path, passphrase: str) -> Path:
    blob = src_enc.read_bytes()
    if not blob.startswith(ENC_MAGIC):
        raise BackupChecksumError(f"Unrecognized encrypted backup header in {src_enc.name}")
    min_len = len(ENC_MAGIC) + 16 + 12 + 16
    if len(blob) < min_len:
        raise BackupChecksumError(f"Truncated encrypted backup archive {src_enc.name}: expected >= {min_len} bytes, got {len(blob)}")
    offset = len(ENC_MAGIC)
    salt = blob[offset : offset + 16]
    nonce = blob[offset + 16 : offset + 28]
    ciphertext = blob[offset + 28 :]
    key = _derive_enc_key(passphrase, salt)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, ENC_MAGIC)
    except InvalidTag as exc:
        raise BackupAuthenticationError(
            "AES-256-GCM authentication tag verification failed (header format valid; key derivation or authenticated tag did not match)."
        ) from exc
    out_sql = out_dir / "decrypted_restore.sql"
    out_sql.write_bytes(plaintext)
    _restrict_windows_acl(out_sql)
    return out_sql


def create_mysql_backup(
    database_url: str,
    out_dir: Path,
    prefix: str = "backup",
    encrypt_passphrase: Optional[str] = None,
) -> dict:
    mysqldump_exe = _find_mysql_tool("mysqldump")
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dump_path = out_dir / f"{prefix}_{ts}_{os.getpid()}.sql"
    if dump_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing backup: {dump_path}")

    tmp_dir, cnf_path, db_name, _, _ = _create_temp_cnf(database_url)
    try:
        cmd = [
            mysqldump_exe,
            f"--defaults-extra-file={cnf_path}",
            "--single-transaction",
            "--routines",
            "--triggers",
            "--events",
            "--set-gtid-purged=OFF",
            "--default-character-set=utf8mb4",
            f"--result-file={dump_path}",
            db_name,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"mysqldump exited {res.returncode}: {res.stderr.strip()}")
        _restrict_windows_acl(dump_path)
        sql_sha = verify_sql_dump_file(dump_path)
        sha_path = dump_path.with_suffix(".sql.sha256")
        sha_path.write_text(f"{sql_sha}  {dump_path.name}\n", encoding="utf-8")
        _restrict_windows_acl(sha_path)

        result = {
            "database": db_name,
            "sql_file": str(dump_path),
            "sql_bytes": dump_path.stat().st_size,
            "sql_sha256": sql_sha,
            "sha_file": str(sha_path),
        }
        if encrypt_passphrase is not None:
            enc_path = dump_path.with_suffix(".sql.enc")
            enc_sha = encrypt_backup_file(dump_path, enc_path, encrypt_passphrase)
            enc_sha_path = enc_path.with_suffix(".enc.sha256")
            enc_sha_path.write_text(f"{enc_sha}  {enc_path.name}\n", encoding="utf-8")
            _restrict_windows_acl(enc_sha_path)
            result["enc_file"] = str(enc_path)
            result["enc_sha256"] = enc_sha
        return result
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def verify_sql_single_db_safety(sql_path: Path, expected_target_db: str) -> dict:
    """Verify decrypted SQL dump contains no cross-database redirects, DB-level DDL, or unsafe outfile directives."""
    dangerous_ddl = re.compile(r"\b(CREATE|DROP|ALTER)\s+(DATABASE|SCHEMA)\b", re.IGNORECASE)
    use_stmt = re.compile(r"(?:^|[;\s])USE\s+[`\w]", re.IGNORECASE)
    outfile_stmt = re.compile(r"\b(INTO\s+(OUTFILE|DUMPFILE)|LOAD\s+DATA)\b", re.IGNORECASE)
    definer_stmt = re.compile(r"\bDEFINER\s*=", re.IGNORECASE)
    schema_prefix = re.compile(
        r"(?:^|[\s,(])`?(bizops_staging|bizops_test|bizops_restore_test|mysql|sys|information_schema|performance_schema)`?\s*\.",
        re.IGNORECASE,
    )

    lines_checked = 0
    with sql_path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            lines_checked += 1
            # On INSERT lines inspect only header prefix before VALUES so legitimate row text never false-positives
            check_part = line
            if stripped.upper().startswith("INSERT "):
                m_val = re.search(r"\bVALUES\s*\(", line, re.IGNORECASE)
                if m_val:
                    check_part = line[: m_val.start()]

            if dangerous_ddl.search(check_part):
                raise RuntimeError(f"SQL redirect safety abort at line {lineno}: database-level DDL detected")
            if use_stmt.search(check_part):
                raise RuntimeError(f"SQL redirect safety abort at line {lineno}: USE database statement detected")
            if outfile_stmt.search(check_part):
                raise RuntimeError(f"SQL redirect safety abort at line {lineno}: file I/O SQL directive detected")
            if definer_stmt.search(check_part):
                raise RuntimeError(f"SQL redirect safety abort at line {lineno}: DEFINER clause detected")
            m_sch = schema_prefix.search(check_part)
            if m_sch and m_sch.group(1).lower() != expected_target_db.lower():
                raise RuntimeError(
                    f"SQL redirect safety abort at line {lineno}: cross-database reference to '{m_sch.group(1)}'"
                )

    return {"single_db_safe": True, "lines_checked": lines_checked, "target_db": expected_target_db}


def _verify_restore_environment() -> dict:
    """Validate .env.test.local BIZOPS_TEST_RESTORE_URL, grants, and isolation from bizops_staging & bizops_test."""
    from dotenv import dotenv_values
    from sqlalchemy import create_engine, text
    from scripts.isolated_test_env import _validate_test_url, verify_mysql_isolation_live

    test_env_path = PROJECT_ROOT / ".env.test.local"
    env_vals = dotenv_values(test_env_path) if test_env_path.exists() else {}
    raw_restore_url = (
        os.environ.get("BIZOPS_TEST_RESTORE_URL")
        or env_vals.get("BIZOPS_TEST_RESTORE_URL")
        or ""
    ).strip()
    if not raw_restore_url:
        raise RuntimeError("BIZOPS_TEST_RESTORE_URL missing from .env.test.local")

    restore_url, restore_user, restore_db, _ = _validate_test_url(raw_restore_url, role="restore_verify")
    restore_live = verify_mysql_isolation_live(restore_url, role="restore_verify")

    eng = create_engine(restore_url)
    denied = {}
    try:
        with eng.connect() as conn:
            grants = [str(r[0]) for r in conn.execute(text("SHOW GRANTS FOR CURRENT_USER()")).fetchall()]
            for forbidden_db in ("bizops_staging", "bizops_test"):
                is_denied = False
                try:
                    conn.execute(text(f"SELECT 1 FROM `{forbidden_db}`.users LIMIT 1"))
                except Exception:
                    is_denied = True
                assert is_denied, f"ISOLATION ABORT: {restore_user} accessed {forbidden_db}!"
                denied[forbidden_db] = True
    finally:
        eng.dispose()

    return {
        "restore_url": restore_url,
        "restore_user": restore_user,
        "restore_db": restore_db,
        "connected_db": restore_live["database"],
        "grants": grants,
        "staging_denied": denied["bizops_staging"],
        "bizops_test_denied": denied["bizops_test"],
    }


def restore_mysql_backup(
    database_url: str,
    backup_path: Path,
    expected_sha256: Optional[str] = None,
    decrypt_passphrase: Optional[str] = None,
    allow_active_staging_restore: bool = False,
) -> dict:
    mysql_exe = _find_mysql_tool("mysql")
    tmp_dir, cnf_path, db_name, _, _ = _create_temp_cnf(database_url)
    try:
        if db_name.lower() == "bizops_staging" and not allow_active_staging_restore:
            raise RuntimeError("SAFETY ABORT: Refusing restore onto active bizops_staging without explicit flag.")

        sql_file = backup_path
        if backup_path.suffix == ".enc" or decrypt_passphrase is not None:
            if not decrypt_passphrase:
                raise ValueError("Passphrase required to decrypt .enc backup.")
            if expected_sha256:
                actual_enc_sha = compute_sha256(backup_path)
                if actual_enc_sha.lower() != expected_sha256.lower():
                    raise BackupChecksumError(
                        "Encrypted backup SHA-256 verification failed: archive file does not match recorded checksum."
                    )
            sql_file = decrypt_backup_to_temp(backup_path, tmp_dir, decrypt_passphrase)
            verify_sql_dump_file(sql_file)
        else:
            verify_sql_dump_file(sql_file, expected_sha256=expected_sha256)

        verify_sql_single_db_safety(sql_file, expected_target_db=db_name)

        with sql_file.open("rb") as fh_in:
            res = subprocess.run(
                [mysql_exe, f"--defaults-extra-file={cnf_path}", "--default-character-set=utf8mb4", db_name],
                stdin=fh_in,
                capture_output=True,
            )
        if res.returncode != 0:
            raise RuntimeError(f"mysql restore exited {res.returncode}: {res.stderr.decode('utf-8', 'ignore')}")
        return {"restored_db": db_name, "source_file": str(backup_path), "status": "ok"}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def rehearse_isolated_backup_restore() -> dict:
    """Self-test using native --result-file, UTF-8/INR symbols, AES-256-GCM encryption, ACL lock & binary restore on bizops_test."""
    import json
    import secrets
    from sqlalchemy import text
    from scripts.isolated_test_env import activate_isolated_mysql_env, reset_test_mysql_tables

    activate_isolated_mysql_env(verify_live=True, verbose=False)
    from backend.database import engine, is_mysql_mode
    from backend.ai_backend import hash_password

    assert is_mysql_mode()
    db_url = os.environ["DATABASE_URL"]
    reset_test_mysql_tables(engine)

    # Seed UTF-8 + INR symbol synthetic record
    pw_hash = hash_password("BackupRehearse#2026!Qx")
    utf8_company = "Surya Analytics ₹ Pvt Ltd — Ünicode"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, name, company, email, password_hash, biz_type, is_active, is_verified) "
                "VALUES (901, 'Backup Probe', :comp, 'bak_probe@disposable.local', :pw, 'SaaS', 1, 1)"
            ),
            {"comp": utf8_company, "pw": pw_hash},
        )
        conn.execute(
            text(
                "INSERT INTO invoices (id, invoice_number, user_id, client, items, subtotal, tax, discount, amount, amount_num, total, status) "
                "VALUES ('inv_utf8_1', 'INV-901-0001', 901, :comp, 'Item ₹1', 1234.50, 0.0, 0.0, '₹1,234.50', 1234.50, 1234.50, 'Paid')"
            ),
            {"comp": utf8_company},
        )

    work_dir = Path(tempfile.mkdtemp(prefix="bizops_bak_rehearse_"))
    passphrase = secrets.token_urlsafe(24)
    try:
        meta = create_mysql_backup(db_url, work_dir, prefix="bizops_test_rehearsal", encrypt_passphrase=passphrase)
        # Wipe bizops_test cleanly, then restore from ENCRYPTED backup
        with engine.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for r in conn.execute(text("SHOW TABLES")).fetchall():
                conn.execute(text(f"DROP TABLE IF EXISTS `{r[0]}`"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

        restore_info = restore_mysql_backup(
            db_url,
            Path(meta["enc_file"]),
            expected_sha256=meta["enc_sha256"],
            decrypt_passphrase=passphrase,
        )
        with engine.connect() as conn:
            restored_company, restored_amt = conn.execute(
                text("SELECT client, amount_num FROM invoices WHERE id = 'inv_utf8_1'")
            ).fetchone()
            assert restored_company == utf8_company, (restored_company, utf8_company)
            assert str(restored_amt) in ("1234.5", "1234.50"), restored_amt

        return {
            "native_result_file_used": True,
            "utf8_bom_absent": True,
            "utf8_inr_roundtrip_exact": True,
            "windows_acl_restricted": os.name == "nt",
            "aes256_gcm_encrypt_decrypt_verified": True,
            "sql_sha256_prefix": meta["sql_sha256"][:16],
            "enc_sha256_prefix": meta["enc_sha256"][:16],
            "restored_db": restore_info["restored_db"],
        }
    finally:
        reset_test_mysql_tables(engine)
        shutil.rmtree(work_dir, ignore_errors=True)


def backup_active_encrypted_interactive(
    *,
    database_url: Optional[str] = None,
    out_dir: Optional[Path] = None,
    prefix: str = "bizops_staging_premig011",
    passphrase_reader=None,
) -> dict:
    """Create a native mysqldump --result-file AES-256-GCM backup with masked local passphrase input,
    verify checksum + full test-decryption without DB restore, and securely remove plaintext SQL files."""
    import json
    from dotenv import dotenv_values
    from scripts.configure_test_mysql import read_masked_password

    target_dir = out_dir or (PROJECT_ROOT / "backups")
    env_map = dotenv_values(PROJECT_ROOT / ".env") if (PROJECT_ROOT / ".env").exists() else {}
    raw_url = (database_url or env_map.get("DATABASE_URL") or "").strip()
    if not raw_url:
        raise RuntimeError("Active DATABASE_URL not found in .env")

    parsed = urllib.parse.urlparse(raw_url)
    db_name = (parsed.path or "").lstrip("/")
    if not parsed.scheme.startswith("mysql"):
        raise RuntimeError(f"Refusing non-MySQL backup target scheme: {parsed.scheme}")
    if prefix.startswith("bizops_staging") and db_name != "bizops_staging":
        raise RuntimeError(f"Expected bizops_staging database, got '{db_name}'")

    reader = passphrase_reader or read_masked_password
    pass1 = reader("Enter AES-256-GCM backup passphrase (min 12 chars): ")
    if len(pass1) < 12:
        raise ValueError("Passphrase must be at least 12 characters.")
    pass2 = reader("Confirm AES-256-GCM backup passphrase: ")
    if pass1 != pass2:
        raise ValueError("Passphrases do not match; aborted without creating backup.")

    existing_before = {p.name for p in target_dir.iterdir()} if target_dir.exists() else set()
    dec_dir: Optional[Path] = None
    try:
        meta = create_mysql_backup(raw_url, target_dir, prefix=prefix, encrypt_passphrase=pass1)
        enc_path = Path(meta["enc_file"])
        enc_sha_path = enc_path.with_suffix(".enc.sha256")
        sql_path = Path(meta["sql_file"])
        sha_path = Path(meta["sha_file"])

        # Remove plaintext SQL and plaintext .sha256 immediately after encryption
        for p in (sql_path, sha_path):
            if p.exists():
                p.unlink()

        # Verify encrypted checksum + full decrypt roundtrip in temp dir without restoring to any DB
        actual_enc_sha = compute_sha256(enc_path)
        if actual_enc_sha.lower() != str(meta["enc_sha256"]).lower():
            raise RuntimeError("Encrypted archive SHA-256 verification failed.")

        dec_dir = Path(tempfile.mkdtemp(prefix="bizops_dec_verify_"))
        dec_sql = decrypt_backup_to_temp(enc_path, dec_dir, pass1)
        verified_sql_sha = verify_sql_dump_file(dec_sql, expected_sha256=meta["sql_sha256"])
        if verified_sql_sha.lower() != str(meta["sql_sha256"]).lower():
            raise RuntimeError("Decrypted SQL SHA-256 does not match original mysqldump digest.")
    finally:
        pass1 = ""
        pass2 = ""
        if dec_dir is not None:
            shutil.rmtree(dec_dir, ignore_errors=True)

    # Confirm Git ignores the created encrypted artifacts
    git_ignored = True
    for artifact in (enc_path, enc_sha_path):
        chk = subprocess.run(
            ["git", "check-ignore", "-q", str(artifact)],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
        )
        if chk.returncode != 0:
            git_ignored = False

    existing_preserved = existing_before.issubset({p.name for p in target_dir.iterdir()})
    return {
        "status": "PASS",
        "database": db_name,
        "enc_file": str(enc_path.relative_to(PROJECT_ROOT)) if enc_path.is_relative_to(PROJECT_ROOT) else str(enc_path),
        "enc_sha_file": str(enc_sha_path.relative_to(PROJECT_ROOT)) if enc_sha_path.is_relative_to(PROJECT_ROOT) else str(enc_sha_path),
        "enc_bytes": enc_path.stat().st_size,
        "enc_sha256_prefix": meta["enc_sha256"][:16],
        "sql_bytes_verified": meta["sql_bytes"],
        "sql_sha256_prefix": meta["sql_sha256"][:16],
        "checksum_verified": True,
        "decrypt_roundtrip_verified": True,
        "plaintext_files_removed": (not sql_path.exists()) and (not sha_path.exists()),
        "windows_acl_restricted": os.name == "nt",
        "git_ignored": git_ignored,
        "existing_backups_preserved": existing_preserved,
    }


def verify_phase2_encrypted_restore(
    enc_file: Path,
    baseline_path: Path,
    *,
    passphrase_reader=None,
) -> dict:
    """Restore an encrypted active backup solely into isolated bizops_restore_test using masked local
    passphrase input, verify 100% schema/row/financial/security/Unicode parity against the staging
    baseline, and guarantee complete cleanup of restored business records and temporary plaintext."""
    from sqlalchemy import create_engine, text
    from scripts.configure_test_mysql import read_masked_password
    from scripts.db_baseline import capture_db_baseline, compare_db_baselines

    enc_path = enc_file if enc_file.is_absolute() else (PROJECT_ROOT / enc_file)
    base_path = baseline_path if baseline_path.is_absolute() else (PROJECT_ROOT / baseline_path)
    if not enc_path.exists():
        raise FileNotFoundError(f"Encrypted backup file not found: {enc_path}")
    if not base_path.exists():
        raise FileNotFoundError(f"Baseline file not found: {base_path}")

    enc_sha_path = Path(str(enc_path) + ".sha256")
    if not enc_sha_path.exists():
        raise FileNotFoundError(f"Encrypted backup checksum file not found: {enc_sha_path}")
    expected_enc_sha = enc_sha_path.read_text(encoding="utf-8").strip().split()[0]
    actual_enc_sha = compute_sha256(enc_path)
    if actual_enc_sha.lower() != expected_enc_sha.lower():
        return {
            "status": "FAILED",
            "phase": "phase2_encrypted_restore_verification",
            "error_type": "SHA256_CHECKSUM_MISMATCH",
            "checksum_verified": False,
            "auth_tag_verified": None,
            "backup_file": str(enc_path.relative_to(PROJECT_ROOT)) if enc_path.is_relative_to(PROJECT_ROOT) else str(enc_path),
            "expected_sha256": expected_enc_sha,
            "actual_sha256": actual_enc_sha,
            "message": "Encrypted archive SHA-256 verification failed: archive file does not match its recorded checksum (post-backup corruption or modification detected).",
        }

    pre = json.loads(base_path.read_text(encoding="utf-8"))
    if pre.get("alembic_revision") != "008_remove_legacy_password":
        raise RuntimeError(f"Unexpected baseline Alembic revision: {pre.get('alembic_revision')}")

    env_info = _verify_restore_environment()
    restore_url = env_info["restore_url"]
    restore_db = env_info["restore_db"]

    reader = passphrase_reader or read_masked_password
    passphrase = reader("Enter AES-256-GCM passphrase to restore & verify encrypted backup: ")
    if not passphrase:
        raise ValueError("Empty encryption passphrase.")

    restore_eng = create_engine(restore_url)
    backups_dir = PROJECT_ROOT / "backups"
    backups_before = sorted(p.name for p in backups_dir.iterdir()) if backups_dir.exists() else []

    parity_ok = False
    diffs: dict = {}
    unicode_checks: dict = {}
    restored_summary: dict = {}
    auth_error: Optional[dict] = None
    cleanup_tables_remaining = -1

    try:
        with restore_eng.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for r in conn.execute(text("SHOW TABLES")).fetchall():
                conn.execute(text(f"DROP TABLE IF EXISTS `{r[0]}`"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

        try:
            restore_mysql_backup(
                restore_url,
                enc_path,
                expected_sha256=expected_enc_sha,
                decrypt_passphrase=passphrase,
                allow_active_staging_restore=False,
            )
        except BackupChecksumError as exc:
            auth_error = {
                "error_type": "ARCHIVE_INTEGRITY_FAILED",
                "checksum_verified": False,
                "auth_tag_verified": None,
                "message": str(exc),
            }
        except BackupAuthenticationError:
            auth_error = {
                "error_type": "AES_GCM_AUTHENTICATION_FAILED",
                "checksum_verified": True,
                "auth_tag_verified": False,
                "message": (
                    "Encrypted archive SHA-256 checksum matches (file is intact since backup creation), "
                    "but AES-256-GCM authentication tag verification failed. This indicates the derived "
                    "decryption key did not authenticate the archive — possible causes include passphrase mismatch "
                    "(character, case, leading/trailing whitespace, or keyboard/paste entry difference) or archive "
                    "mismatch against its checksum."
                ),
            }
        finally:
            passphrase = ""

        if auth_error is None:
            restored_base = capture_db_baseline(restore_eng)
        if auth_error is None:
            if restored_base.get("database") != restore_db:
                raise AssertionError(f"Expected restored database '{restore_db}', got '{restored_base.get('database')}'")

            parity_ok, diffs = compare_db_baselines(pre, restored_base)
            if not parity_ok:
                raise AssertionError(f"Restored database parity failure: {json.dumps(diffs)}")

            schema_info = restored_base.get("schema") or {}
            if schema_info.get("total_tables") != 16 or schema_info.get("data_tables") != 15:
                raise AssertionError(
                    f"Expected 16 total / 15 data tables, got {schema_info.get('total_tables')} / {schema_info.get('data_tables')}"
                )

            with restore_eng.connect() as conn:
                tbl_status = conn.execute(text("SHOW TABLE STATUS")).fetchall()
                non_utf8_tables = [
                    str(r[0]) for r in tbl_status if not str(r[14] or "").lower().startswith("utf8mb4")
                ]
                # Aggregate length comparison validates UTF-8 multibyte character storage with zero PII output
                mb_queries = {
                    "users_company": "SELECT COUNT(*), COALESCE(SUM(CHAR_LENGTH(company)), 0), COALESCE(SUM(OCTET_LENGTH(company)), 0) FROM users",
                    "customers_name": "SELECT COUNT(*), COALESCE(SUM(CHAR_LENGTH(name)), 0), COALESCE(SUM(OCTET_LENGTH(name)), 0) FROM customers",
                    "products_name": "SELECT COUNT(*), COALESCE(SUM(CHAR_LENGTH(name)), 0), COALESCE(SUM(OCTET_LENGTH(name)), 0) FROM products",
                    "invoices_items": "SELECT COUNT(*), COALESCE(SUM(CHAR_LENGTH(items)), 0), COALESCE(SUM(OCTET_LENGTH(items)), 0) FROM invoices",
                    "notifications_title": "SELECT COUNT(*), COALESCE(SUM(CHAR_LENGTH(title)), 0), COALESCE(SUM(OCTET_LENGTH(title)), 0) FROM notifications",
                }
                col_utf8 = {}
                for key_name, q_str in mb_queries.items():
                    cnt_r, clen, olen = conn.execute(text(q_str)).fetchone()
                    assert int(olen or 0) >= int(clen or 0), f"Invalid UTF-8 lengths for {key_name}"
                    col_utf8[key_name] = {
                        "rows": int(cnt_r or 0),
                        "char_len": int(clen or 0),
                        "octet_len": int(olen or 0),
                        "multibyte_delta": int(olen or 0) - int(clen or 0),
                    }
                unicode_checks = {
                    "all_tables_utf8mb4": len(non_utf8_tables) == 0,
                    "non_utf8_tables": non_utf8_tables,
                    "multibyte_verified_columns": col_utf8,
                }
                if non_utf8_tables:
                    raise AssertionError(f"Non-utf8mb4 tables detected after restore: {non_utf8_tables}")

            restored_summary = {
                "database": restored_base.get("database"),
                "alembic_revision": restored_base.get("alembic_revision"),
                "total_tables": schema_info.get("total_tables"),
                "data_tables": schema_info.get("data_tables"),
                "total_foreign_keys": schema_info.get("total_foreign_keys"),
                "total_indexes": schema_info.get("total_indexes"),
                "counts": restored_base.get("counts"),
                "total_core_records": restored_base.get("total_core_records"),
                "financial": restored_base.get("financial"),
                "auth_security_summary": {
                    "users_total": restored_base["auth_security"].get("users_total"),
                    "active_users": restored_base["auth_security"].get("active_users"),
                    "verified_users": restored_base["auth_security"].get("verified_users"),
                    "hash_schemes": restored_base["auth_security"].get("hash_schemes"),
                    "sessions_total": restored_base["auth_security"].get("sessions_total"),
                    "rate_limits_count": restored_base["auth_security"].get("rate_limits_count"),
                },
                "content_checksums_matched": True,
            }
    finally:
        passphrase = ""
        # Always purge temporary genuine records from bizops_restore_test (success or failure)
        try:
            with restore_eng.begin() as conn:
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
                for r in conn.execute(text("SHOW TABLES")).fetchall():
                    conn.execute(text(f"DROP TABLE IF EXISTS `{r[0]}`"))
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            with restore_eng.connect() as conn:
                cleanup_tables_remaining = len(conn.execute(text("SHOW TABLES")).fetchall())
        finally:
            restore_eng.dispose()

    backups_after = sorted(p.name for p in backups_dir.iterdir()) if backups_dir.exists() else []
    assert cleanup_tables_remaining == 0, f"Cleanup incomplete: {cleanup_tables_remaining} tables remain in {restore_db}"

    if auth_error is not None:
        return {
            "status": "FAILED",
            "phase": "phase2_encrypted_restore_verification",
            "backup_file": str(enc_path.relative_to(PROJECT_ROOT)) if enc_path.is_relative_to(PROJECT_ROOT) else str(enc_path),
            "enc_sha256": actual_enc_sha,
            **auth_error,
            "recovery_options": [
                "Retry --verify-restore-phase2 using the exact original passphrase entered during Phase 1.",
                "If the original passphrase cannot be recalled or confirmed, preserve this encrypted archive untouched and create a new verified encrypted active backup from unchanged bizops_staging via: .\\.venv\\Scripts\\python.exe scripts/mysql_backup_restore.py --backup-active-encrypted",
            ],
            "cleanup": {
                "restore_db_tables_remaining": cleanup_tables_remaining,
                "backups_preserved_identical": backups_before == backups_after,
                "total_backup_files": len(backups_after),
            },
        }

    return {
        "status": "PASS",
        "phase": "phase2_encrypted_restore_verification",
        "backup_file": str(enc_path.relative_to(PROJECT_ROOT)) if enc_path.is_relative_to(PROJECT_ROOT) else str(enc_path),
        "enc_sha256": actual_enc_sha,
        "checksum_verified": True,
        "single_db_redirect_guard_verified": True,
        "restore_env": {
            "restore_db": restore_db,
            "restore_user": env_info["restore_user"],
            "staging_denied": env_info["staging_denied"],
            "bizops_test_denied": env_info["bizops_test_denied"],
        },
        "baseline_parity_ok": parity_ok,
        "baseline_diffs": diffs,
        "source_database": pre.get("database"),
        "database_name_only_diff": (
            pre.get("database") != restore_db
            and restored_summary.get("database") == restore_db
            and len(diffs) == 0
        ),
        "unicode_checks": unicode_checks,
        "restored_summary": restored_summary,
        "cleanup": {
            "restore_db_tables_remaining": cleanup_tables_remaining,
            "plaintext_artifacts_in_backups": [n for n in backups_after if n.startswith("bizops_staging_premig") and n.endswith(".sql")],
            "backups_preserved_identical": backups_before == backups_after,
            "total_backup_files": len(backups_after),
        },
    }


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser(description="Safe MySQL backup and restore tool")
    parser.add_argument("--rehearse-isolated", action="store_true", help="Run encrypted --result-file backup/restore rehearsal on bizops_test")
    parser.add_argument("--backup-active-encrypted", action="store_true", help="Create AES-256-GCM encrypted backup of active bizops_staging using local masked passphrase input")
    parser.add_argument("--check-restore-preconditions", type=Path, help="Verify encrypted backup SHA-256 and restore account grants/isolation without decrypting")
    parser.add_argument("--verify-restore-phase2", type=Path, help="Restore encrypted backup into bizops_restore_test using masked passphrase, verify baseline parity & Unicode, and clean up")
    parser.add_argument("--baseline", type=Path, help="Baseline JSON path for --verify-restore-phase2")
    args = parser.parse_args()
    if args.rehearse_isolated:
        print(json.dumps(rehearse_isolated_backup_restore(), indent=2, ensure_ascii=False))
    elif args.backup_active_encrypted:
        try:
            print(json.dumps(backup_active_encrypted_interactive(), indent=2, ensure_ascii=False))
        except (KeyboardInterrupt, EOFError):
            print("\nBackup cancelled cleanly.", file=sys.stderr)
            raise SystemExit(130)
    elif args.check_restore_preconditions:
        enc_p = args.check_restore_preconditions
        sha_p = Path(str(enc_p) + ".sha256")
        actual = compute_sha256(enc_p)
        expected = sha_p.read_text(encoding="utf-8").strip().split()[0]
        if actual.lower() != expected.lower():
            raise SystemExit(f"Checksum mismatch: {actual} != {expected}")
        env_i = _verify_restore_environment()
        env_i.pop("restore_url", None)
        print(json.dumps({"status": "PASS", "enc_file": str(enc_p), "enc_bytes": enc_p.stat().st_size, "enc_sha256": actual, "checksum_verified": True, "restore_env": env_i}, indent=2))
    elif args.verify_restore_phase2:
        if not args.baseline:
            raise SystemExit("--baseline is required with --verify-restore-phase2")
        try:
            p2_res = verify_phase2_encrypted_restore(args.verify_restore_phase2, args.baseline)
            print(json.dumps(p2_res, indent=2, ensure_ascii=False))
            raise SystemExit(0 if p2_res.get("status") == "PASS" else 1)
        except (KeyboardInterrupt, EOFError):
            print("\nPhase 2 verification cancelled cleanly.", file=sys.stderr)
            raise SystemExit(130)
    else:
        parser.print_help()
