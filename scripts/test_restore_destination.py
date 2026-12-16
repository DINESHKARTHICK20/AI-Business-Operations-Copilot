"""Isolated Restore Destination Verification (bizops_restore_app -> bizops_restore_test).

Verifies full mysqldump --result-file + binary UTF-8 restore into the separately provisioned
bizops_restore_test database using ONLY synthetic data (never copies genuine staging data).
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.isolated_test_env import (
    _validate_test_url,
    activate_isolated_mysql_env,
    assert_no_unsafe_env_overrides,
    reset_test_mysql_tables,
    verify_mysql_isolation_live,
)
from scripts.mysql_backup_restore import create_mysql_backup, restore_mysql_backup


def main() -> int:
    assert_no_unsafe_env_overrides("mysql", role="restore_verify")
    test_env_path = PROJECT_ROOT / ".env.test.local"
    env_vals = dotenv_values(test_env_path) if test_env_path.exists() else {}
    raw_restore_url = (
        os.environ.get("BIZOPS_TEST_RESTORE_URL")
        or env_vals.get("BIZOPS_TEST_RESTORE_URL")
        or ""
    ).strip()

    if not raw_restore_url:
        print(json.dumps({"status": "BLOCKED", "reason": "BIZOPS_TEST_RESTORE_URL missing from .env.test.local"}, indent=2))
        return 2

    try:
        restore_url, restore_user, restore_db, _ = _validate_test_url(raw_restore_url, role="restore_verify")
        restore_live = verify_mysql_isolation_live(restore_url, role="restore_verify")
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "reason": f"Restore destination account could not authenticate or failed role validation: {type(exc).__name__}",
                    "detail": str(exc),
                    "required_operator_action": "Configure valid credentials for bizops_restore_app@localhost locally via: .\\.venv\\Scripts\\python.exe scripts\\configure_test_mysql.py --configure-roles",
                },
                indent=2,
            )
        )
        return 2

    # Confirm restore account cannot read or write bizops_staging or bizops_test
    restore_eng = create_engine(restore_url)
    with restore_eng.connect() as conn:
        for forbidden_db in ("bizops_staging", "bizops_test"):
            denied = False
            try:
                conn.execute(text(f"SELECT 1 FROM `{forbidden_db}`.users LIMIT 1"))
            except Exception:
                denied = True
            assert denied, f"ISOLATION ABORT: {restore_user} unexpectedly accessed {forbidden_db}!"

    # Create synthetic data exclusively inside bizops_test and back it up
    activate_isolated_mysql_env(verify_live=True, verbose=False, role="migration_test")
    from backend.database import engine as test_engine
    from backend.ai_backend import hash_password

    work_dir = Path(tempfile.mkdtemp(prefix="bizops_restore_verify_"))
    passphrase = secrets.token_urlsafe(24)
    try:
        reset_test_mysql_tables(test_engine)
        pw_hash = hash_password("RestoreSynth#2026!Qx")
        with test_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, name, company, email, password_hash, biz_type, is_active, is_verified) "
                    "VALUES (951, 'Restore Owner', 'Restore Synth ₹ Co', 'rest_synth@disposable.local', :pw, 'SaaS', 1, 1)"
                ),
                {"pw": pw_hash},
            )
            conn.execute(
                text(
                    "INSERT INTO customers (id, user_id, name, email, company, status, total_spend, orders, churn) "
                    "VALUES (961, 951, 'Synth Buyer', 'sb@disposable.local', 'Synth Corp', 'Active', 4200.00, 1, 5)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO products (id, user_id, name, sku, category, stock, reorder, price, price_num, status) "
                    "VALUES (971, 951, 'Synth Widget ₹', 'SKU-REST-951', 'Hardware', 10, 2, '₹4,200', 4200.00, 'In Stock')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO invoices (id, invoice_number, user_id, customer_id, client, items, subtotal, tax, discount, amount, amount_num, total, status) "
                    "VALUES ('inv_rest_1', 'INV-951-0001', 951, 961, 'Synth Buyer', 'Item ₹', 4200.00, 0.0, 0.0, '₹4,200', 4200.00, 4200.00, 'Paid')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO invoice_items (user_id, invoice_id, product_id, product_name, quantity, unit_price, line_total) "
                    "VALUES (951, 'inv_rest_1', 971, 'Synth Widget ₹', 1, 4200.00, 4200.00)"
                )
            )

        bak = create_mysql_backup(
            os.environ["DATABASE_URL"],
            work_dir,
            prefix="synth_to_restore",
            encrypt_passphrase=passphrase,
        )
        assert bak.get("enc_file") and Path(bak["enc_file"]).exists(), "Encrypted .sql.enc backup was not created"
        assert bak.get("enc_sha256"), "Encrypted backup SHA-256 missing"
        # Remove plaintext SQL so restore is forced to decrypt from the .sql.enc archive
        Path(bak["sql_file"]).unlink()

        # Wipe bizops_restore_test cleanly and restore encrypted synthetic backup into it
        with restore_eng.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for r in conn.execute(text("SHOW TABLES")).fetchall():
                conn.execute(text(f"DROP TABLE IF EXISTS `{r[0]}`"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

        restore_res = restore_mysql_backup(
            restore_url,
            Path(bak["enc_file"]),
            expected_sha256=bak["enc_sha256"],
            decrypt_passphrase=passphrase,
        )

        insp_r = inspect(restore_eng)
        tbls = insp_r.get_table_names()
        fks = sum(len(insp_r.get_foreign_keys(t)) for t in tbls)
        expected_rows = {"users": 1, "customers": 1, "products": 1, "invoices": 1, "invoice_items": 1}
        actual_rows = {}
        with restore_eng.connect() as conn:
            rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            inv_sum = str(conn.execute(text("SELECT COALESCE(SUM(amount_num), 0) FROM invoices")).scalar())
            for tbl_name, expected_cnt in expected_rows.items():
                cnt = int(conn.execute(text(f"SELECT COUNT(*) FROM `{tbl_name}`")).scalar() or 0)
                actual_rows[tbl_name] = cnt
                assert cnt == expected_cnt, f"Row count mismatch on {tbl_name}: {cnt} != {expected_cnt}"
            restored_company = conn.execute(text("SELECT company FROM users WHERE id = 951")).scalar()
            restored_prod = conn.execute(text("SELECT name FROM products WHERE id = 971")).scalar()
            restored_inv_item = conn.execute(text("SELECT items FROM invoices WHERE id = 'inv_rest_1'")).scalar()
            assert rev == "011_performance_indexes", rev
            assert len(tbls) == 17, len(tbls)
            assert fks == 15, fks
            assert inv_sum in ("4200.00", "4200.0", "4200"), inv_sum
            assert restored_company == "Restore Synth ₹ Co", restored_company
            assert restored_prod == "Synth Widget ₹", restored_prod
            assert restored_inv_item == "Item ₹", restored_inv_item

        print(json.dumps({
            "status": "PASS",
            "mode": "encrypted_native_backup_restore",
            "restore_db": restore_db,
            "restore_user": restore_user,
            "backup_checksum_verified": True,
            "encrypted_file": Path(bak["enc_file"]).name,
            "enc_sha256_prefix": bak["enc_sha256"][:16],
            "tables": len(tbls),
            "fks": fks,
            "alembic_rev": rev,
            "row_counts": actual_rows,
            "synthetic_inv_sum": inv_sum,
            "unicode_roundtrip_ok": True,
            "staging_denied": restore_live["staging_denied"],
            "bizops_test_denied": True,
            "restore_status": restore_res.get("status"),
        }, indent=2, ensure_ascii=False))
        return 0
    finally:
        reset_test_mysql_tables(test_engine)
        shutil.rmtree(work_dir, ignore_errors=True)
        try:
            with restore_eng.begin() as conn:
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
                for r in conn.execute(text("SHOW TABLES")).fetchall():
                    conn.execute(text(f"DROP TABLE IF EXISTS `{r[0]}`"))
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        except Exception:
            pass
        restore_eng.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
