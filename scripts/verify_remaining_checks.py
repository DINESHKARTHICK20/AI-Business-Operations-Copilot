"""
Comprehensive Remaining Integrity & Concurrency Verification Suite (Isolated Synthetic Fixtures)

Verifies on bizops_test:
1. Dynamic financial sum parity against independently computed synthetic invoice/item totals
2. Isolated backup SQL schema/data restoration check inside _disposable_restore_* prefix
3. Active FK constraints on DATABASE() = bizops_test & zero orphan checks
4. 20-thread atomic stock deduction, transaction rollback atomicity, and 45-thread pool stability
"""

from __future__ import annotations

import concurrent.futures
import re
import secrets
import sys
import time
from decimal import Decimal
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


def run_remaining_checks() -> bool:
    print("=" * 70)
    print("COMPREHENSIVE REMAINING INTEGRITY & CONCURRENCY CHECKS (ISOLATED)")
    print("=" * 70)

    pre_baseline = capture_db_baseline(mysql_engine)
    pre_rate_keys = snapshot_rate_limit_keys(mysql_engine)
    created_user_ids: list[int] = []
    created_tables: list[str] = []

    try:
        # CHECK 1 & 2: Synthetic Financial Totals vs Independent Decimal Calculation
        with mysql_engine.begin() as conn:
            tag = secrets.token_hex(4)
            uid = int(conn.execute(text(
                "INSERT INTO users (name, email, password_hash, company, biz_type, is_active, is_verified) "
                "VALUES ('Rem User', :em, '$2b$12$abcdefghijklmnopqrstuvwxyzABCDEFGH1234567890123456', 'RemCo', 'SaaS', 1, 1)"
            ), {"em": f"remchk_{tag}@disposable.local"}).lastrowid)
            created_user_ids.append(uid)

            cid = int(conn.execute(text(
                "INSERT INTO customers (user_id, name, email, company, status, total_spend, orders) "
                "VALUES (:u, 'Rem Cust', 'rc@x.local', 'RC', 'Active', 2360.00, 1)"
            ), {"u": uid}).lastrowid)
            pid = int(conn.execute(text(
                "INSERT INTO products (user_id, name, sku, category, stock, reorder, price, price_num, status) "
                "VALUES (:u, 'Rem Prod', :sk, 'Test', 100, 10, '₹1,000', 1000.00, 'In Stock')"
            ), {"u": uid, "sk": f"REM-{tag}"}).lastrowid)
            inv_id = f"inv_rem_{tag}"
            conn.execute(text(
                "INSERT INTO invoices (id, user_id, customer_id, invoice_number, client, amount, amount_num, status, items, subtotal, tax, discount, total) "
                "VALUES (:iid, :u, :c, :num, 'RC', '₹2,360', 2360.00, 'Paid', '[]', 2000.00, 18.00, 0.00, 2360.00)"
            ), {"iid": inv_id, "u": uid, "c": cid, "num": f"REM-{tag}"})
            conn.execute(text(
                "INSERT INTO invoice_items (user_id, invoice_id, product_id, product_name, quantity, unit_price, line_total) "
                "VALUES (:u, :iid, :p, 'Rem Prod', 2, 1000.00, 2000.00)"
            ), {"u": uid, "iid": inv_id, "p": pid})

            sums = conn.execute(text(
                "SELECT (SELECT COALESCE(SUM(amount_num),0) FROM invoices WHERE user_id=:u), "
                "(SELECT COALESCE(SUM(total),0) FROM invoices WHERE user_id=:u), "
                "(SELECT COALESCE(SUM(line_total),0) FROM invoice_items WHERE user_id=:u), "
                "(SELECT COALESCE(SUM(total_spend),0) FROM customers WHERE user_id=:u)"
            ), {"u": uid}).fetchone()
        fin_ok = (
            Decimal(str(sums[0])) == Decimal("2360.00")
            and Decimal(str(sums[1])) == Decimal("2360.00")
            and Decimal(str(sums[2])) == Decimal("2000.00")
            and Decimal(str(sums[3])) == Decimal("2360.00")
        )
        print(f"[{'PASS' if fin_ok else 'FAIL'}] CHECK 1-2: Synthetic Financial Parity (sum={sums[0]})")

        # CHECK 4: Isolated Backup SQL Restoration & FK Rejection
        sql_dump_path = ROOT_DIR / "backups" / "bizops_staging_backup_preswitch_20261123_200504.sql"
        dump_ok = False
        fk_disp_ok = False
        if sql_dump_path.exists():
            sql_text = sql_dump_path.read_text(encoding="utf-8")
            tbls = [
                "users", "customers", "products", "invoices", "invoice_items",
                "employees", "notifications", "business_activities", "profit_products",
                "legacy_orphans_archive", "user_sessions", "alembic_version",
            ]
            with mysql_engine.begin() as conn:
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
                for t in reversed(tbls):
                    conn.execute(text(f"DROP TABLE IF EXISTS `_disposable_restore_{t}`;"))
                for t in tbls:
                    m = re.search(rf"CREATE TABLE `{t}` \((.*?)\) ENGINE=InnoDB.*?;", sql_text, re.DOTALL)
                    if m:
                        body = re.sub(r"CONSTRAINT `(.*?)` FOREIGN KEY", r"CONSTRAINT `_disp_\1` FOREIGN KEY", m.group(1))
                        for ot in tbls:
                            body = re.sub(rf"REFERENCES `{ot}`", f"REFERENCES `_disposable_restore_{ot}`", body)
                        conn.execute(text(f"CREATE TABLE `_disposable_restore_{t}` ({body}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"))
                        created_tables.append(t)
                        for ln in sql_text.splitlines():
                            if ln.startswith(f"INSERT INTO `{t}`"):
                                conn.execute(text(ln.replace(f"INSERT INTO `{t}`", f"INSERT INTO `_disposable_restore_{t}`", 1)))
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
                dump_ok = len(created_tables) == 12

            with mysql_engine.connect() as conn:
                try:
                    conn.execute(text("INSERT INTO `_disposable_restore_customers` (id, user_id, name, email) VALUES (99999, 88888, 'Bad', 'bad@x.local');"))
                    conn.commit()
                except Exception as exc:
                    conn.rollback()
                    fk_disp_ok = "1452" in str(exc) or "foreign key" in str(exc).lower()

            with mysql_engine.begin() as conn:
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
                for t in reversed(created_tables):
                    conn.execute(text(f"DROP TABLE IF EXISTS `_disposable_restore_{t}`;"))
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
            created_tables.clear()
        print(f"[{'PASS' if (dump_ok and fk_disp_ok) else 'FAIL'}] CHECK 4: Disposable Restore & FK Check")

        # CHECK 5: Active FKs in bizops_test + Zero Orphans
        with mysql_engine.connect() as conn:
            fks = conn.execute(text(
                "SELECT TABLE_NAME, CONSTRAINT_NAME FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL"
            )).fetchall()
            orphans = int(conn.execute(text(
                "SELECT COUNT(*) FROM customers WHERE user_id NOT IN (SELECT id FROM users)"
            )).scalar() or 0)
        fk_check_ok = len(fks) >= 8 and orphans == 0
        print(f"[{'PASS' if fk_check_ok else 'FAIL'}] CHECK 5: Active FKs ({len(fks)}) & Orphans ({orphans})")

        # CHECK 6: Concurrent Stock Deduction (20x5 from 100 -> 0), Rollback Atomicity & 45-Thread Pool Stability
        def deduct(amt: int) -> int:
            with mysql_engine.begin() as conn:
                return conn.execute(
                    text("UPDATE products SET stock = stock - :a WHERE id = :p AND stock >= :a"),
                    {"a": amt, "p": pid},
                ).rowcount

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            res_ded = list(ex.map(deduct, [5] * 20))
        with mysql_engine.connect() as conn:
            raw_after = conn.execute(text("SELECT stock FROM products WHERE id = :p"), {"p": pid}).scalar()
            stock_after = int(raw_after) if raw_after is not None else -1
        conc_ok = (sum(res_ded) == 20 and stock_after == 0)

        with mysql_engine.connect() as conn:
            tr = conn.begin()
            try:
                conn.execute(text("UPDATE products SET stock = stock + 10 WHERE id = :p"), {"p": pid})
                raise RuntimeError("Simulated rollback")
            except RuntimeError:
                tr.rollback()
            raw_rb = conn.execute(text("SELECT stock FROM products WHERE id = :p"), {"p": pid}).scalar()
            stock_rb = int(raw_rb) if raw_rb is not None else -1
        rb_ok = (stock_rb == 0)

        def pool_ping(_: int) -> bool:
            with mysql_engine.connect() as conn:
                time.sleep(0.01)
                return conn.execute(text("SELECT 1")).scalar() == 1

        with concurrent.futures.ThreadPoolExecutor(max_workers=15) as ex:
            pool_ok = all(ex.map(pool_ping, range(45)))

        print(f"[{'PASS' if (conc_ok and rb_ok and pool_ok) else 'FAIL'}] CHECK 6: Concurrency={conc_ok}, Rollback={rb_ok}, Pool={pool_ok}")
        return fin_ok and dump_ok and fk_disp_ok and fk_check_ok and conc_ok and rb_ok and pool_ok
    finally:
        with mysql_engine.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
            for t in reversed(created_tables):
                conn.execute(text(f"DROP TABLE IF EXISTS `_disposable_restore_{t}`;"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
        cleanup_isolated_users(mysql_engine, created_user_ids)
        cleanup_new_rate_limit_keys(mysql_engine, pre_rate_keys)
        post_baseline = capture_db_baseline(mysql_engine)
        ok_clean, diff = compare_db_baselines(pre_baseline, post_baseline, ignore_tables=())
        print(f"Post-Cleanup Parity (bizops_test): ok={ok_clean}, diff={diff}")


if __name__ == "__main__":
    sys.exit(0 if run_remaining_checks() else 1)
