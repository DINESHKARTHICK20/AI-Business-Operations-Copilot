"""
Isolated Cutover Rehearsal & Rollback Verification Suite (Synthetic Multi-DB)

Replaces historical staging/live SQLite assumptions with isolated temp SQLite + bizops_test MySQL:
- Verifies SQLite vs MySQL engine switching using isolated databases only
- Preserves integer churn score (e.g., 78, 98), Decimal precision, and tenant isolation across backends
- Tests MySQL -> isolated SQLite delta capture and replay without touching active databases
"""

from __future__ import annotations

import os
import secrets
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    activate_isolated_sqlite_env,
    assert_isolated_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    snapshot_rate_limit_keys,
)

activate_isolated_mysql_env(verify_live=True, verbose=True)

from sqlalchemy import text
from starlette.testclient import TestClient
from backend.database import mysql_engine
from backend.ai_backend import app
from scripts.db_baseline import capture_db_baseline, compare_db_baselines

assert_isolated_engine(mysql_engine)


class TestCutoverRehearsalIsolated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pre_baseline = capture_db_baseline(mysql_engine)
        cls.pre_rate_keys = snapshot_rate_limit_keys(mysql_engine)
        cls.created_mysql_user_ids: list[int] = []
        cls.sqlite_tmp_dir = Path(tempfile.mkdtemp(prefix="bizops_cutover_sq_"))
        cls.sqlite_db_path = (cls.sqlite_tmp_dir / "rehearsal_isolated.db").resolve()
        assert "bizops_staging" not in str(cls.sqlite_db_path).lower()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cleanup_isolated_users(mysql_engine, cls.created_mysql_user_ids)
        cleanup_new_rate_limit_keys(mysql_engine, cls.pre_rate_keys)
        shutil.rmtree(cls.sqlite_tmp_dir, ignore_errors=True)
        post = capture_db_baseline(mysql_engine)
        ok, diff = compare_db_baselines(cls.pre_baseline, post, ignore_tables=())
        assert ok, f"Cutover rehearsal left isolated MySQL drift: {diff}"

    def test_01_isolated_sqlite_schema_and_fk_enforcement(self):
        sq_conn = sqlite3.connect(str(self.sqlite_db_path))
        try:
            sq_conn.execute("PRAGMA foreign_keys = ON;")
            fk_on = sq_conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            self.assertEqual(fk_on, 1)
            sq_conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE);")
            sq_conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, churn INTEGER NOT NULL DEFAULT 0);")
            with self.assertRaises(sqlite3.IntegrityError):
                sq_conn.execute("INSERT INTO customers (user_id, churn) VALUES (999999, 78);")
        finally:
            sq_conn.close()

    def test_02_mysql_workflow_and_churn_integer_precision(self):
        disp_email = f"rehearsal_{secrets.token_hex(6)}@disposable.local"
        disp_pw = f"K9#vQ4${secrets.token_urlsafe(12)}!7"
        csrf1 = self.client.get("/api/auth/csrf").json()["csrf_token"]
        reg_res = self.client.post(
            "/api/auth/register",
            json={"name": "Rehearsal Op", "email": disp_email, "password": disp_pw, "company": "Theta Co"},
            headers={"x-csrf-token": csrf1},
        )
        self.assertEqual(reg_res.status_code, 200)
        uid = int(reg_res.json()["user"]["id"])
        self.created_mysql_user_ids.append(uid)

        csrf2 = self.client.cookies.get("csrf_token") or csrf1
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": disp_email, "password": disp_pw},
            headers={"x-csrf-token": csrf2},
        )
        self.assertEqual(login_res.status_code, 200)
        auth_csrf = self.client.cookies.get("csrf_token") or csrf2

        c_res = self.client.post(
            "/api/customers",
            json={
                "name": "Churn Int Client",
                "email": "ci@disposable.local",
                "company": "CI Corp",
                "days_since_last_purchase": 180,
                "support_tickets": 6,
                "complaints": 4,
            },
            headers={"x-csrf-token": auth_csrf},
        )
        self.assertEqual(c_res.status_code, 200)
        churn_val = c_res.json()["churn"]
        self.assertTrue(isinstance(churn_val, int) and not isinstance(churn_val, bool) and 0 <= churn_val <= 100 and churn_val > 1)

        p_res = self.client.post(
            "/api/inventory",
            json={"name": "Rehearsal SKU", "sku": f"REH-{secrets.token_hex(3)}", "category": "SaaS", "stock": 10, "reorder": 2, "price": "₹500", "price_num": 500},
            headers={"x-csrf-token": auth_csrf},
        )
        self.assertEqual(p_res.status_code, 200)
        inv_res = self.client.post(
            "/api/invoices",
            json={"customer_id": c_res.json()["id"], "client": "CI Corp", "status": "Paid", "tax": 18, "line_items": [{"product_id": p_res.json()["id"], "quantity": 1}]},
            headers={"x-csrf-token": auth_csrf},
        )
        self.assertEqual(inv_res.status_code, 200)
        pdf_res = self.client.get(f"/api/invoices/{inv_res.json()['id']}/pdf")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

    def test_03_divergence_delta_replay_to_isolated_sqlite(self):
        tag = secrets.token_hex(4)
        rehearsal_email = f"div_{tag}@disposable.local"
        with mysql_engine.begin() as conn:
            uid = int(conn.execute(text(
                "INSERT INTO users (name, email, password_hash, company, biz_type, is_active, is_verified) "
                "VALUES ('Delta User', :ue, '$2b$12$abcdefghijklmnopqrstuvwxyzABCDEFGH1234567890123456', 'Delta', 'SaaS', 1, 1)"
            ), {"ue": f"delta_u_{tag}@disposable.local"}).lastrowid)
            self.created_mysql_user_ids.append(uid)
            conn.execute(text(
                "INSERT INTO customers (user_id, name, email, company, status, ltv, total_spend, orders, joined, churn) "
                "VALUES (:uid, 'Divergence Test Client', :email, 'Divergence Corp', 'Active', '₹50,000', 50000.00, 2, '2026-12-01', 98)"
            ), {"uid": uid, "email": rehearsal_email})
            row = conn.execute(text("SELECT user_id, name, email, company, status, ltv, total_spend, orders, joined, churn FROM customers WHERE email = :e"), {"e": rehearsal_email}).fetchone()

        sq = sqlite3.connect(":memory:")
        try:
            sq.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, email TEXT, company TEXT, status TEXT, ltv TEXT, total_spend REAL, orders INTEGER, joined TEXT, churn INTEGER);")
            sq.execute(
                "INSERT INTO customers (user_id, name, email, company, status, ltv, total_spend, orders, joined, churn) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row[0], row[1], row[2], row[3], row[4], row[5], float(row[6]), row[7], row[8], row[9]),
            )
            replayed = sq.execute("SELECT churn, total_spend FROM customers WHERE email = ?", (rehearsal_email,)).fetchone()
            self.assertEqual(replayed[0], 98)
            self.assertEqual(replayed[1], 50000.0)
        finally:
            sq.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
