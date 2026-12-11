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
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MYSQL_BIN_DEFAULT = Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin")
ENC_MAGIC = b"BIZOPS_ENC_V1\x00"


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
    parsed = urllib.parse.urlparse(url)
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
        raise ValueError(f"Unrecognized encrypted backup header in {src_enc.name}")
    offset = len(ENC_MAGIC)
    salt = blob[offset : offset + 16]
    nonce = blob[offset + 16 : offset + 28]
    ciphertext = blob[offset + 28 :]
    key = _derive_enc_key(passphrase, salt)
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, ENC_MAGIC)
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
                    raise RuntimeError("Encrypted backup SHA-256 verification failed.")
            sql_file = decrypt_backup_to_temp(backup_path, tmp_dir, decrypt_passphrase)
            verify_sql_dump_file(sql_file)
        else:
            verify_sql_dump_file(sql_file, expected_sha256=expected_sha256)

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


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser(description="Safe MySQL backup and restore tool")
    parser.add_argument("--rehearse-isolated", action="store_true", help="Run encrypted --result-file backup/restore rehearsal on bizops_test")
    args = parser.parse_args()
    if args.rehearse_isolated:
        print(json.dumps(rehearse_isolated_backup_restore(), indent=2, ensure_ascii=False))
    else:
        parser.print_help()
