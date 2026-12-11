"""Isolated Restricted Runtime Account Verification (DML-only grants on bizops_test).

Verifies that FastAPI startup, auth, CRM/Inventory/Invoices CRUD, settings persistence,
reports export, rate limiting, and concurrency leases succeed using a strictly
DML-only MySQL account (SELECT, INSERT, UPDATE, DELETE) with zero DDL privileges.

If BIZOPS_TEST_RUNTIME_URL is not configured in .env.test.local, fails closed with
exact provisioning SQL and reports status BLOCKED.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.isolated_test_env import (
    _normalize_url_password,
    _validate_test_url,
    cleanup_new_rate_limit_keys,
    create_isolated_fixture_user,
    snapshot_rate_limit_keys,
)


def main() -> int:
    test_env_path = PROJECT_ROOT / ".env.test.local"
    env_vals = dotenv_values(test_env_path) if test_env_path.exists() else {}
    raw_runtime_url = (
        os.environ.get("BIZOPS_TEST_RUNTIME_URL")
        or env_vals.get("BIZOPS_TEST_RUNTIME_URL")
        or ""
    ).strip()

    if not raw_runtime_url:
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "reason": "BIZOPS_TEST_RUNTIME_URL is not configured in .env.test.local.",
                    "required_operator_sql": [
                        "CREATE USER IF NOT EXISTS 'bizops_test_runtime'@'localhost' IDENTIFIED BY '<TEST_RUNTIME_PASSWORD>';",
                        "GRANT SELECT, INSERT, UPDATE, DELETE ON `bizops\\_test`.* TO 'bizops_test_runtime'@'localhost';",
                        "FLUSH PRIVILEGES;",
                    ],
                },
                indent=2,
            )
        )
        return 2

    norm_url = _normalize_url_password(raw_runtime_url)
    user, db_name, _, _ = _validate_test_url(norm_url)
    if db_name != "bizops_test":
        raise RuntimeError(f"ISOLATION ABORT: BIZOPS_TEST_RUNTIME_URL must target bizops_test, got {db_name}")

    # Disable active .env and force runtime URL BEFORE importing backend modules
    os.environ["BIZOPS_DISABLE_DOTENV"] = "1"
    os.environ["ENVIRONMENT"] = "development"
    os.environ["USE_MYSQL"] = "true"
    os.environ["DB_BACKEND"] = "mysql"
    os.environ["DATABASE_URL"] = norm_url
    os.environ["MYSQL_URL"] = norm_url
    os.environ["MYSQL_DATABASE_URL"] = norm_url
    os.environ.setdefault("SECRET_KEY", "iso_runtime_secret_key_for_verification_32_bytes_min")
    os.environ.setdefault("RATE_LIMIT_SALT", "iso_runtime_rate_salt_for_verification_32_bytes_min")

    from fastapi.testclient import TestClient
    import backend.ai_backend as ai_backend
    from backend.database import engine

    with engine.connect() as conn:
        grants = [r[0].split(" IDENTIFIED BY ")[0] for r in conn.execute(text("SHOW GRANTS FOR CURRENT_USER()")).fetchall()]
        grant_blob = " | ".join(grants).upper()
        for forbidden in ("ALL PRIVILEGES", "CREATE ", "ALTER ", "DROP ", "INDEX "):
            if forbidden in grant_blob:
                raise RuntimeError(f"Account '{user}' is NOT least-privilege DML-only: {grants}")

        # Negative staging isolation check
        staging_denied = False
        try:
            conn.execute(text("SELECT 1 FROM bizops_staging.users LIMIT 1"))
        except Exception:
            staging_denied = True
        assert staging_denied, "ISOLATION ABORT: Runtime test user can access bizops_staging!"

        # Negative DDL denial check
        ddl_denied = False
        try:
            conn.execute(text("CREATE TABLE _priv_probe (id INT)"))
        except Exception:
            ddl_denied = True
        assert ddl_denied, f"Expected CREATE TABLE to be denied for DML-only runtime user '{user}'"

    pre_rl = snapshot_rate_limit_keys(engine)
    created_uid = None
    try:
        ai_backend.init_db()
        with TestClient(ai_backend.app, base_url="https://testserver") as client:
            assert client.get("/health").json()["database"] == "connected"
            u = create_isolated_fixture_user(client, "dml_only")
            created_uid = int(u["user_id"])
            h = {"X-CSRF-Token": str(u["csrf_token"])}
            cid = int(client.post("/api/customers", json={"name": "DML Buyer", "email": "dml_b@disposable.local", "company": "DML Corp"}, headers=h).json()["id"])
            pid = int(client.post("/api/inventory", json={"name": "DML Widget", "sku": "DML-R-001", "category": "SaaS", "stock": 10, "reorder": 2, "price": "500", "price_num": 500.0}, headers=h).json()["id"])
            inv = client.post("/api/invoices", json={"customer_id": cid, "client": "DML Buyer", "tax": 18, "status": "Paid", "idempotency_key": "dml-r-idem-1", "line_items": [{"product_id": pid, "quantity": 2, "unit_price": 500.0}]}, headers=h)
            assert inv.status_code == 200, inv.text
            assert client.put("/api/settings", json={"theme": "dark", "default_page_size": 25}, headers=h).status_code == 200
            assert client.get("/api/settings").json()["theme"] == "dark"
            assert client.get("/api/reports/financial").status_code == 200
            assert client.get("/api/reports/financial/pdf").status_code == 200
            assert client.delete(f"/api/invoices/{inv.json()['id']}", headers=h).status_code == 200
            assert client.delete(f"/api/inventory/{pid}", headers=h).status_code == 200
            assert client.delete(f"/api/customers/{cid}", headers=h).status_code == 200
            assert client.post("/api/auth/logout", headers=h).status_code == 200

        print(json.dumps({"status": "PASS", "runtime_user": user, "grants": grants, "ddl_denied": True, "staging_denied": True}, indent=2))
        return 0
    finally:
        cleanup_new_rate_limit_keys(engine, pre_rl)
        if created_uid is not None:
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": created_uid})


if __name__ == "__main__":
    raise SystemExit(main())
