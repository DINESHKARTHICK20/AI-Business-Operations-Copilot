"""
SEC-05 Database Integrity Hardening Verification Suite (Isolated Synthetic Fixtures)

Verifies on bizops_test:
1. Backup SQL schema/data restoration check inside isolated _sandbox_restore_* prefix + dynamic row parity
2. Cross-tenant composite FK rejection (RESTRICT / CASCADE) using synthetic tenants A & B
3. Financial record deletion protection (ON DELETE RESTRICT)
4. Active MySQL FOREIGN_KEY constraint inspection on DATABASE() = bizops_test
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    assert_isolated_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    snapshot_rate_limit_keys,
)

activate_isolated_mysql_env(verify_live=True, verbose=True)

from sqlalchemy import text
from backend.database import mysql_engine
from scripts.db_baseline import capture_db_baseline, compare_db_baselines

assert_isolated_engine(mysql_engine)


def run_sec05_hardening() -> bool:
    print("=" * 70)
    print("SEC-05 DATABASE INTEGRITY HARDENING VERIFICATION (ISOLATED)")
    print("=" * 70)

    pre_baseline = capture_db_baseline(mysql_engine)
    pre_rate_keys = snapshot_rate_limit_keys(mysql_engine)
    created_user_ids: list[int] = []
    sandbox_tables_created: list[str] = []

    try:
        # PART 1: Isolated Sandbox Backup Dump Schema & Row Parity Check (against SQLite/SQL backup file)
        print("\n--- PART 1: Isolated Sandbox Backup Restoration & Parity ---")
        sql_dump_path = ROOT_DIR / "backups" / "bizops_staging_backup_preswitch_20261123_200504.sql"
        part1_ok = False
        if sql_dump_path.exists():
            sql_dump_text = sql_dump_path.read_text(encoding="utf-8")
            all_tables = [
                "users", "customers", "products", "invoices", "invoice_items",
                "employees", "expenses", "notifications", "business_activities",
                "profit_products", "legacy_orphans_archive", "user_sessions", "alembic_version",
            ]
            expected_inserts: dict[str, int] = {}
            for t in all_tables:
                expected_inserts[t] = sum(1 for ln in sql_dump_text.splitlines() if ln.startswith(f"INSERT INTO `{t}`"))

            restored_counts: dict[str, int] = {}
            with mysql_engine.begin() as conn:
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
                for t in reversed(all_tables):
                    conn.execute(text(f"DROP TABLE IF EXISTS `_sandbox_restore_{t}`;"))
                for t in all_tables:
                    m = re.search(rf"CREATE TABLE `{t}` \((.*?)\) ENGINE=InnoDB.*?;", sql_dump_text, re.DOTALL)
                    if not m:
                        continue
                    body = m.group(1)
                    body = re.sub(r"CONSTRAINT `(.*?)` FOREIGN KEY", r"CONSTRAINT `_sbx_\1` FOREIGN KEY", body)
                    for other_t in all_tables:
                        body = re.sub(rf"REFERENCES `{other_t}`", f"REFERENCES `_sandbox_restore_{other_t}`", body)
                    conn.execute(text(f"CREATE TABLE `_sandbox_restore_{t}` ({body}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"))
                    sandbox_tables_created.append(t)
                    for ln in sql_dump_text.splitlines():
                        if ln.startswith(f"INSERT INTO `{t}`"):
                            conn.execute(text(ln.replace(f"INSERT INTO `{t}`", f"INSERT INTO `_sandbox_restore_{t}`", 1)))
                    restored_counts[t] = int(conn.execute(text(f"SELECT COUNT(*) FROM `_sandbox_restore_{t}`;")).scalar() or 0)
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))

            part1_ok = (
                len(restored_counts) == 13
                and all(restored_counts[t] == expected_inserts[t] for t in all_tables)
                and sum(restored_counts.values()) > 0
            )
            print(f"Restored {len(restored_counts)}/13 tables, rows={sum(restored_counts.values())} (parity={part1_ok})")
        else:
            print("Backup dump missing; skipping dump restoration.")

        # Clean up sandbox tables right after verification
        with mysql_engine.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
            for t in reversed(sandbox_tables_created):
                conn.execute(text(f"DROP TABLE IF EXISTS `_sandbox_restore_{t}`;"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
        sandbox_tables_created.clear()

        # PART 2 & 3: Deterministic Synthetic Tenants A & B for Composite FK & RESTRICT Checks
        print("\n--- PART 2 & 3: Synthetic Cross-Tenant & RESTRICT Integrity Checks ---")
        with mysql_engine.begin() as conn:
            tag = secrets.token_hex(4)
            u_a = int(conn.execute(text(
                "INSERT INTO users (name, email, password_hash, company, biz_type, is_active, is_verified) "
                "VALUES ('Synth A', :em, '$2b$12$abcdefghijklmnopqrstuvwxyzABCDEFGH1234567890123456', 'SynthA', 'SaaS', 1, 1)"
            ), {"em": f"sec05_a_{tag}@disposable.local"}).lastrowid)
            u_b = int(conn.execute(text(
                "INSERT INTO users (name, email, password_hash, company, biz_type, is_active, is_verified) "
                "VALUES ('Synth B', :em, '$2b$12$abcdefghijklmnopqrstuvwxyzABCDEFGH1234567890123456', 'SynthB', 'SaaS', 1, 1)"
            ), {"em": f"sec05_b_{tag}@disposable.local"}).lastrowid)
            created_user_ids.extend([u_a, u_b])

            c_a = int(conn.execute(text(
                "INSERT INTO customers (user_id, name, email, company, status) VALUES (:u, 'Cust A', 'ca@x.local', 'CA', 'Active')"
            ), {"u": u_a}).lastrowid)
            c_b = int(conn.execute(text(
                "INSERT INTO customers (user_id, name, email, company, status) VALUES (:u, 'Cust B', 'cb@x.local', 'CB', 'Active')"
            ), {"u": u_b}).lastrowid)
            p_a = int(conn.execute(text(
                "INSERT INTO products (user_id, name, sku, category, stock, reorder, price, price_num, status) "
                "VALUES (:u, 'Prod A', :sk, 'SaaS', 10, 2, '₹100', 100.00, 'In Stock')"
            ), {"u": u_a, "sk": f"S05-A-{tag}"}).lastrowid)
            p_b = int(conn.execute(text(
                "INSERT INTO products (user_id, name, sku, category, stock, reorder, price, price_num, status) "
                "VALUES (:u, 'Prod B', :sk, 'SaaS', 10, 2, '₹100', 100.00, 'In Stock')"
            ), {"u": u_b, "sk": f"S05-B-{tag}"}).lastrowid)
            inv_a = f"inv_sec05_{tag}"
            conn.execute(text(
                "INSERT INTO invoices (id, user_id, customer_id, invoice_number, client, amount, amount_num, status, items, subtotal, tax, discount, total) "
                "VALUES (:iid, :u, :c, :num, 'CA', '₹100', 100.00, 'Pending', '[]', 100.00, 0.00, 0.00, 100.00)"
            ), {"iid": inv_a, "u": u_a, "c": c_a, "num": f"SEC05-{tag}"})
            conn.execute(text(
                "INSERT INTO invoice_items (user_id, invoice_id, product_id, product_name, quantity, unit_price, line_total) "
                "VALUES (:u, :iid, :p, 'Prod A', 1, 100.00, 100.00)"
            ), {"u": u_a, "iid": inv_a, "p": p_a})

        def expect_fk_error(sql_stmt: str, params: dict) -> bool:
            with mysql_engine.connect() as conn:
                try:
                    conn.execute(text(sql_stmt), params)
                    conn.commit()
                    return False
                except Exception as exc:
                    conn.rollback()
                    return any(k in str(exc).lower() for k in ("1451", "1452", "foreign key"))

        neg_01 = expect_fk_error(
            "INSERT INTO invoices (id, user_id, customer_id, invoice_number, client, amount, amount_num, status, items) "
            "VALUES (:iid, :ua, :cb, 'CROSS-1', 'Cross', '₹10', 10.00, 'Draft', '[]')",
            {"iid": f"inv_cross_{tag}", "ua": u_a, "cb": c_b},
        )
        neg_02 = expect_fk_error(
            "INSERT INTO invoice_items (user_id, invoice_id, product_name, quantity, unit_price, line_total) "
            "VALUES (:ub, :inva, 'Cross Item', 1, 10.00, 10.00)",
            {"ub": u_b, "inva": inv_a},
        )
        neg_03 = expect_fk_error(
            "INSERT INTO invoice_items (user_id, invoice_id, product_id, product_name, quantity, unit_price, line_total) "
            "VALUES (:ua, :inva, :pb, 'Cross Prod', 1, 10.00, 10.00)",
            {"ua": u_a, "inva": inv_a, "pb": p_b},
        )
        neg_04 = expect_fk_error(
            "INSERT INTO customers (user_id, name, email) VALUES (99999999, 'Invalid Parent', 'x@x.local')",
            {},
        )
        neg_05 = expect_fk_error("DELETE FROM customers WHERE id = :ca", {"ca": c_a})
        neg_06 = expect_fk_error("DELETE FROM users WHERE id = :ua", {"ua": u_a})
        neg_07 = expect_fk_error("DELETE FROM products WHERE id = :pa", {"pa": p_a})

        with mysql_engine.connect() as conn:
            fks = conn.execute(text(
                "SELECT TABLE_NAME, CONSTRAINT_NAME FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL"
            )).fetchall()

        all_neg = all((neg_01, neg_02, neg_03, neg_04, neg_05, neg_06, neg_07))
        print(f"Negative FK/RESTRICT checks (7/7): {all_neg} | Isolated DB FKs detected: {len(fks)}")
        return part1_ok and all_neg and len(fks) >= 8
    finally:
        with mysql_engine.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
            for t in reversed(sandbox_tables_created):
                conn.execute(text(f"DROP TABLE IF EXISTS `_sandbox_restore_{t}`;"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
        cleanup_isolated_users(mysql_engine, created_user_ids)
        cleanup_new_rate_limit_keys(mysql_engine, pre_rate_keys)
        post_baseline = capture_db_baseline(mysql_engine)
        ok_clean, diff = compare_db_baselines(pre_baseline, post_baseline, ignore_tables=())
        print(f"Post-Cleanup Parity (bizops_test): ok={ok_clean}, diff={diff}")


if __name__ == "__main__":
    sys.exit(0 if run_sec05_hardening() else 1)
