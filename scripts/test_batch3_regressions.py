"""
Batch 3 Comprehensive Regression Suite (DEF-003 Settings Persistence + Preference Effects + DEF-016 Large Dataset Pagination)

Supports:
  --mysql-isolated   Executes against dedicated bizops_test MySQL via .env.test.local (aborts on staging).
  (default)          Executes against a fresh isolated temp SQLite database under test-results/.isolated-db/.
"""

from __future__ import annotations

import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

MYSQL_ISOLATED_MODE = "--mysql-isolated" in sys.argv[1:]

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    assert_isolated_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    snapshot_rate_limit_keys,
)

if MYSQL_ISOLATED_MODE:
    _iso_info = activate_isolated_mysql_env(verify_live=True)
    _sqlite_tmp_dir = None
else:
    from scripts.isolated_test_env import activate_isolated_sqlite_env

    iso_base = ROOT_DIR / "test-results" / ".isolated-db"
    iso_base.mkdir(parents=True, exist_ok=True)
    _sqlite_tmp_dir = Path(tempfile.mkdtemp(prefix="batch3_sqlite_", dir=str(iso_base)))
    _sqlite_db_file = (_sqlite_tmp_dir / "batch3_test.db").resolve()
    activate_isolated_sqlite_env(_sqlite_db_file, verbose=False)

from fastapi.testclient import TestClient

import backend.database as db
from backend import ai_backend

if MYSQL_ISOLATED_MODE:
    assert db.is_mysql_mode() and db.mysql_engine is not None
    assert_isolated_engine(db.mysql_engine)
    ai_backend.init_db()
else:
    assert not db.is_mysql_mode()
    ai_backend.init_db()


RESULTS = []
CREATED_USER_IDS = []
PRE_RATE_LIMIT_KEYS = snapshot_rate_limit_keys(db.mysql_engine) if MYSQL_ISOLATED_MODE else set()


def record(defect: str, name: str, ok: bool, detail: str = ""):
    RESULTS.append((defect, name, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {defect} | {name}: {detail}", flush=True)


def _new_authed_client(tag: str) -> tuple[TestClient, dict]:
    client = TestClient(ai_backend.app, base_url="http://testserver")
    email = f"b3_{tag}_{secrets.token_hex(5)}@example.com"
    pw = f"Batch3Pass!_{secrets.token_hex(6)}"
    csrf1 = client.get("/api/auth/csrf").json()["csrf_token"]
    reg = client.post(
        "/api/auth/register",
        json={"name": f"{tag} Owner", "email": email, "password": pw, "company": f"{tag} Co"},
        headers={"X-CSRF-Token": csrf1},
    )
    assert reg.status_code == 200, f"Signup failed: {reg.status_code} {reg.text}"
    uid = int(reg.json()["user"]["id"])
    CREATED_USER_IDS.append(uid)

    csrf2 = client.get("/api/auth/csrf").json()["csrf_token"]
    log = client.post(
        "/api/auth/login",
        json={"email": email, "password": pw},
        headers={"X-CSRF-Token": csrf2},
    )
    assert log.status_code == 200, f"Login failed: {log.status_code} {log.text}"
    csrf_tok = log.json().get("csrf_token") or csrf2
    return client, {"id": uid, "email": email, "password": pw, "csrf": csrf_tok}


def run_def003_tests():
    c1, u1 = _new_authed_client("settings1")
    c2, u2 = _new_authed_client("settings2")

    # 1. Default settings state + schema readiness + auth guard
    unauth = TestClient(ai_backend.app, base_url="http://testserver")
    r_unauth_get = unauth.get("/api/settings")
    u_csrf = unauth.get("/api/auth/csrf").json()["csrf_token"]
    r_unauth_put = unauth.put("/api/settings", json={"theme": "dark"}, headers={"X-CSRF-Token": u_csrf})
    r_def = c1.get("/api/settings")
    def_json = r_def.json()
    ok_defaults = (
        r_unauth_get.status_code == 401
        and r_unauth_put.status_code == 401
        and r_def.status_code == 200
        and def_json.get("settings_schema_ready") is True
        and def_json.get("theme") == "light"
        and def_json.get("accent_color") == "#4f46e5"
        and def_json.get("compact_mode") is False
        and def_json.get("default_page_size") == 10
        and def_json.get("notify_inventory_alerts") is True
        and def_json.get("notify_invoice_events") is True
        and def_json.get("notify_ai_insights") is True
        and def_json.get("ai_proactive_insights") is True
        and def_json.get("ai_action_suggestions") is True
    )
    record("DEF-003", "Default settings state & auth guard", ok_defaults, f"unauth=({r_unauth_get.status_code},{r_unauth_put.status_code}), schema_ready={def_json.get('settings_schema_ready')}")

    # 2. Validation enforcement (422 on invalid fields)
    invalid_payloads = [
        {"theme": "neon"},
        {"accent_color": "#000000"},
        {"default_page_size": 77},
        {"website": "javascript:alert(1)"},
        {"phone": "invalid-phone-xyz"},
        {"company": "   "},
        {"name": "   "},
    ]
    val_statuses = [
        c1.put("/api/settings", json=p, headers={"X-CSRF-Token": u1["csrf"]}).status_code
        for p in invalid_payloads
    ]
    record("DEF-003", "Settings validation rejects malformed inputs (422)", all(s == 422 for s in val_statuses), f"statuses={val_statuses}")

    # 3. Persist real settings across sections & survive fresh session + DB verification
    r_upd1 = c1.put(
        "/api/settings",
        json={
            "section": "company",
            "company": "Kaveri Precision Exports",
            "biz_type": "Manufacturing",
            "website": "https://kaveriexports.example.com",
            "country": "India",
        },
        headers={"X-CSRF-Token": u1["csrf"]},
    )
    r_upd2 = c1.put(
        "/api/settings",
        json={
            "section": "profile",
            "name": "Meenakshi Sundaram",
            "job_title": "VP Operations",
            "phone": "+91 98400 11223",
        },
        headers={"X-CSRF-Token": u1["csrf"]},
    )
    r_upd3 = c1.put(
        "/api/settings",
        json={
            "section": "appearance",
            "theme": "dark",
            "accent_color": "#10b981",
            "compact_mode": True,
        },
        headers={"X-CSRF-Token": u1["csrf"]},
    )
    r_upd4 = c1.put(
        "/api/settings",
        json={
            "section": "notifications",
            "notify_inventory_alerts": False,
            "notify_invoice_events": False,
            "notify_ai_insights": False,
        },
        headers={"X-CSRF-Token": u1["csrf"]},
    )
    r_upd5 = c1.put(
        "/api/settings",
        json={
            "section": "ai",
            "ai_proactive_insights": False,
            "ai_action_suggestions": False,
            "default_page_size": 25,
        },
        headers={"X-CSRF-Token": u1["csrf"]},
    )

    # Logout & login on a brand-new TestClient session to verify persistence across logout/login
    c1_relog = TestClient(ai_backend.app, base_url="http://testserver")
    csrf_rl = c1_relog.get("/api/auth/csrf").json()["csrf_token"]
    log_rl = c1_relog.post(
        "/api/auth/login",
        json={"email": u1["email"], "password": u1["password"]},
        headers={"X-CSRF-Token": csrf_rl},
    )
    csrf_u1_new = log_rl.json().get("csrf_token") or csrf_rl
    r_after = c1_relog.get("/api/settings")
    s_after = r_after.json()
    r_me = c1_relog.get("/api/auth/me").json()
    c2_s = c2.get("/api/settings").json()

    # Verify direct DB state in user_settings & users tables
    conn = ai_backend.get_db()
    cur = conn.cursor()
    cur.execute("SELECT name, company, biz_type FROM users WHERE id = ?", (u1["id"],))
    u_row = dict(cur.fetchone())
    cur.execute("SELECT * FROM user_settings WHERE user_id = ?", (u1["id"],))
    us_row = dict(cur.fetchone())
    conn.close()

    ok_persist = (
        all(r.status_code == 200 for r in (r_upd1, r_upd2, r_upd3, r_upd4, r_upd5))
        and s_after.get("company") == "Kaveri Precision Exports"
        and s_after.get("biz_type") == "Manufacturing"
        and s_after.get("website") == "https://kaveriexports.example.com"
        and s_after.get("name") == "Meenakshi Sundaram"
        and s_after.get("job_title") == "VP Operations"
        and s_after.get("phone") == "+91 98400 11223"
        and s_after.get("theme") == "dark"
        and s_after.get("accent_color") == "#10b981"
        and s_after.get("compact_mode") is True
        and s_after.get("notify_inventory_alerts") is False
        and s_after.get("notify_invoice_events") is False
        and s_after.get("notify_ai_insights") is False
        and s_after.get("ai_proactive_insights") is False
        and s_after.get("ai_action_suggestions") is False
        and s_after.get("default_page_size") == 25
        and r_me.get("name") == "Meenakshi Sundaram"
        and r_me.get("company") == "Kaveri Precision Exports"
        and u_row.get("name") == "Meenakshi Sundaram"
        and us_row.get("theme") == "dark"
        and c2_s.get("theme") == "light"
        and c2_s.get("company") != "Kaveri Precision Exports"
    )
    record("DEF-003", "Real DB persistence across re-login & tenant isolation", ok_persist, f"db_theme={us_row.get('theme')}, c2_theme={c2_s.get('theme')}")

    # 4. Preference effects on notification generation & AI insights/actions
    # Record pre-action notifications (only welcome notification exists from registration)
    baseline_notifs = len(c1_relog.get("/api/notifications").json())

    # While notifications/AI preferences are False:
    r_cust = c1_relog.post(
        "/api/customers",
        json={
            "name": "Batch3 Cust",
            "email": "cust@b3.example.com",
            "company": "Batch3 Enterprise",
            "status": "At Risk",
            "ltv": "₹10,000",
            "total_spend": 10000.0,
            "orders": 2,
            "days_since_last_purchase": 95,
            "support_tickets": 3,
        },
        headers={"X-CSRF-Token": csrf_u1_new},
    )
    assert r_cust.status_code == 200, f"Customer create failed: {r_cust.status_code} {r_cust.text}"
    r_prod_suppressed = c1_relog.post(
        "/api/inventory",
        json={
            "name": "Low Stock Suppressed SKU",
            "sku": "B3-SUP-01",
            "category": "Hardware",
            "price": "₹500",
            "price_num": 500.0,
            "stock": 2,
            "reorder": 15,
        },
        headers={"X-CSRF-Token": csrf_u1_new},
    )
    assert r_prod_suppressed.status_code == 200, f"Inventory create failed: {r_prod_suppressed.status_code} {r_prod_suppressed.text}"
    r_inv_suppressed = c1_relog.post(
        "/api/invoices",
        json={"client": "Batch3 Cust", "customer_id": r_cust.json()["id"], "line_items": [{"product_id": r_prod_suppressed.json()["id"], "quantity": 1}]},
        headers={"X-CSRF-Token": csrf_u1_new},
    )
    assert r_inv_suppressed.status_code == 200, f"Invoice create failed: {r_inv_suppressed.status_code} {r_inv_suppressed.text}"
    inv_id = r_inv_suppressed.json().get("id")
    r_patch_suppressed = c1_relog.patch(f"/api/invoices/{inv_id}/status", json={"status": "Overdue"}, headers={"X-CSRF-Token": csrf_u1_new})
    assert r_patch_suppressed.status_code == 200
    conn_n = ai_backend.get_db()
    ai_backend.add_notification(conn_n, u1["id"], "ai", "Suppressed AI Insight", "Should not insert")
    conn_n.close()

    notifs_suppressed = c1_relog.get("/api/notifications").json()
    insights_paused = c1_relog.get("/api/dashboard/insights").json()
    actions_disabled = c1_relog.get("/api/action-center").json()

    # Re-enable notifications & AI preferences, then trigger new low-stock product + paid status notification
    c1_relog.put(
        "/api/settings",
        json={
            "notify_inventory_alerts": True,
            "notify_invoice_events": True,
            "notify_ai_insights": True,
            "ai_proactive_insights": True,
            "ai_action_suggestions": True,
        },
        headers={"X-CSRF-Token": csrf_u1_new},
    )
    r_prod_en = c1_relog.post(
        "/api/inventory",
        json={
            "name": "Low Stock Enabled SKU",
            "sku": "B3-EN-02",
            "category": "Hardware",
            "price": "₹600",
            "price_num": 600.0,
            "stock": 1,
            "reorder": 20,
        },
        headers={"X-CSRF-Token": csrf_u1_new},
    )
    assert r_prod_en.status_code == 200, f"Enabled inventory create failed: {r_prod_en.status_code} {r_prod_en.text}"
    r_patch = c1_relog.patch(f"/api/invoices/{inv_id}/status", json={"status": "Paid"}, headers={"X-CSRF-Token": csrf_u1_new})
    assert r_patch.status_code == 200, f"Invoice status patch failed: {r_patch.status_code} {r_patch.text}"
    notifs_enabled = c1_relog.get("/api/notifications").json()
    insights_live = c1_relog.get("/api/dashboard/insights").json()
    actions_live = c1_relog.get("/api/action-center").json()

    ok_effects = (
        len(notifs_suppressed) == baseline_notifs
        and not any(n.get("type") in ("inventory", "payment") for n in notifs_suppressed)
        and not any(n.get("title") == "Suppressed AI Insight" for n in notifs_suppressed)
        and len(insights_paused) == 1
        and "paused in Settings" in insights_paused[0].get("text", "")
        and actions_disabled.get("status") == "disabled"
        and actions_disabled.get("actions") == []
        and len(notifs_enabled) >= baseline_notifs + 2
        and any(n.get("type") == "inventory" for n in notifs_enabled)
        and any(n.get("type") == "payment" for n in notifs_enabled)
        and all("paused in Settings" not in it.get("text", "") for it in insights_live)
        and actions_live.get("status") == "success"
        and len(actions_live.get("actions", [])) >= 1
    )
    record("DEF-003", "Settings control notification emission & AI engine behavior", ok_effects, f"baseline={baseline_notifs}, suppressed={len(notifs_suppressed)}, enabled={len(notifs_enabled)}, actions_live={len(actions_live.get('actions', []))}")

    # 5. Pre-010 compatibility guard (never reports fake 200 when user_settings table missing)
    orig_table_exists = ai_backend._table_exists
    def _mock_missing_settings_table(cursor, tbl_name: str) -> bool:
        if tbl_name == "user_settings":
            return False
        return orig_table_exists(cursor, tbl_name)

    with patch.object(ai_backend, "_table_exists", side_effect=_mock_missing_settings_table):
        r_pre010_get = c1_relog.get("/api/settings")
        r_pre010_put = c1_relog.put(
            "/api/settings",
            json={"section": "appearance", "theme": "dark"},
            headers={"X-CSRF-Token": csrf_u1_new},
        )
    ok_compat = (
        r_pre010_get.status_code == 200
        and r_pre010_get.json().get("settings_schema_ready") is False
        and bool(r_pre010_get.json().get("migration_notice"))
        and r_pre010_put.status_code == 503
    )
    record("DEF-003", "Pre-010 missing table returns 503 instead of fake success", ok_compat, f"get={r_pre010_get.status_code}, put={r_pre010_put.status_code}")


def run_def016_tests():
    c1, u1 = _new_authed_client("pag1")
    c2, u2 = _new_authed_client("pag2")

    # Seed 515 customers directly under u1 and 1 under u2 to verify >500 chunk retrieval & tenant boundaries
    conn = ai_backend.get_db()
    cur = conn.cursor()
    rows_u1 = [
        (u1["id"], f"PagCust {i:03d}", f"pagcust{i:03d}@b3.example.com", "PagCo", "Active", "₹1,000", 1000.0, 1, "Today", 10, 5, 0, 0, 1000.0)
        for i in range(1, 516)
    ]
    cur.executemany(
        """
        INSERT INTO customers (user_id, name, email, company, status, ltv, total_spend, orders, joined, churn, days_since_last_purchase, support_tickets, complaints, average_order_value)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows_u1,
    )
    cur.execute(
        """
        INSERT INTO customers (user_id, name, email, company, status, ltv, total_spend, orders, joined, churn, days_since_last_purchase, support_tickets, complaints, average_order_value)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (u2["id"], "OtherTenantSecretCust", "secret@u2.example.com", "SecretCo", "Active", "₹9,000", 9000.0, 2, "Today", 5, 2, 0, 0, 4500.0),
    )
    conn.commit()
    conn.close()

    # Fetch paginated chunks just as frontend fetchAllTenantPages does (limit=500)
    chunk1 = c1.get("/api/customers?limit=500&offset=0").json()
    chunk2 = c1.get("/api/customers?limit=500&offset=500").json()
    all_u1 = chunk1 + chunk2
    names_u1 = {r["name"] for r in all_u1}
    u2_list = c2.get("/api/customers?limit=500&offset=0").json()

    ok_pag = (
        len(chunk1) == 500
        and len(chunk2) == 15
        and len(all_u1) == 515
        and "PagCust 001" in names_u1
        and "PagCust 515" in names_u1
        and "OtherTenantSecretCust" not in names_u1
        and len(u2_list) == 1
        and u2_list[0]["name"] == "OtherTenantSecretCust"
    )
    record("DEF-016", "Multi-chunk retrieval >500 records & tenant isolation", ok_pag, f"chunk1={len(chunk1)}, chunk2={len(chunk2)}, u2={len(u2_list)}")


def main():
    mode_lbl = f"MySQL isolated ({_iso_info.get('database')})" if MYSQL_ISOLATED_MODE else f"SQLite isolated ({os.environ['DB_PATH']})"
    print(f"=== Running Batch 3 Regression Suite in {mode_lbl} ===")
    try:
        run_def003_tests()
        run_def016_tests()
    finally:
        if MYSQL_ISOLATED_MODE:
            cleanup_isolated_users(db.mysql_engine, CREATED_USER_IDS)
            cleanup_new_rate_limit_keys(db.mysql_engine, PRE_RATE_LIMIT_KEYS)
        elif _sqlite_tmp_dir and _sqlite_tmp_dir.exists():
            shutil.rmtree(_sqlite_tmp_dir, ignore_errors=True)

    passed = sum(1 for r in RESULTS if r[2])
    failed = sum(1 for r in RESULTS if not r[2])
    print(f"\nBATCH 3 REGRESSION SUMMARY ({'MySQL' if MYSQL_ISOLATED_MODE else 'SQLite'}): {passed}/{len(RESULTS)} passed, {failed} failed.")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
