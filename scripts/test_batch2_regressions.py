"""
Batch 2 Comprehensive Regression Suite (DEF-005, DEF-006, DEF-007, DEF-008, DEF-011)

Supports:
  --mysql-isolated   Executes against dedicated bizops_test MySQL via .env.test.local (aborts on staging).
  (default)          Executes against a fresh isolated temp SQLite database under test-results/.isolated-db/.
"""

from __future__ import annotations

import concurrent.futures
import os
import re
import secrets
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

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
    _sqlite_tmp_dir = Path(tempfile.mkdtemp(prefix="batch2_sqlite_", dir=str(iso_base)))
    _sqlite_db_file = (_sqlite_tmp_dir / "batch2_test.db").resolve()
    activate_isolated_sqlite_env(_sqlite_db_file, verbose=False)

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import text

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
    email = f"b2_{tag}_{secrets.token_hex(5)}@example.com"
    pw = f"Batch2Pass!_{secrets.token_hex(6)}"
    csrf1 = client.get("/api/auth/csrf").json()["csrf_token"]
    reg = client.post(
        "/api/auth/register",
        json={"name": f"{tag} Owner", "email": email, "password": pw, "company": f"{tag} Pvt Ltd"},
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
    csrf_tok = log.cookies.get("csrf_token") or log.json().get("csrf_token") or csrf2
    sess_tok = log.cookies.get("session_token") or client.cookies.get("session_token") or ""
    client.headers.update({"X-CSRF-Token": csrf_tok})
    return client, {"id": uid, "email": email, "csrf": csrf_tok, "session": sess_tok, "company": f"{tag} Pvt Ltd"}


def run_def005_tests():
    c1, u1 = _new_authed_client("d05_a")
    c2, u2 = _new_authed_client("d05_b")

    cust1 = c1.post("/api/customers", json={"name": "Idem Buyer", "email": f"ib_{secrets.token_hex(4)}@ex.com", "company": "Idem Corp", "status": "Active"}).json()
    cust1_alt = c1.post("/api/customers", json={"name": "Other Buyer", "email": f"ob_{secrets.token_hex(4)}@ex.com", "company": "Other Corp", "status": "Active"}).json()
    prod1 = c1.post("/api/inventory", json={"name": "Idem Widget", "sku": f"SKU-IDEM-{secrets.token_hex(3)}", "category": "Software", "stock": 10, "reorder": 2, "price": "₹1,000", "price_num": 1000.0}).json()

    # DEF-005.1: Identical normalized replay preserves DB state & stock
    k1 = f"idem-key-{secrets.token_hex(6)}"
    payload_1 = {
        "customer_id": cust1["id"],
        "client": "Idem Corp",
        "status": "Pending",
        "tax": 18,
        "discount": 50,
        "line_items": [{"product_id": prod1["id"], "quantity": 2}],
    }
    payload_1_norm = {
        "customer_id": cust1["id"],
        "client": "  idem corp ",
        "status": "pending",
        "tax": 18.00,
        "discount": 50.0,
        "line_items": [{"product_id": prod1["id"], "quantity": 2}],
    }
    r1 = c1.post("/api/invoices", json=payload_1, headers={"X-Idempotency-Key": k1})
    r1_rep = c1.post("/api/invoices", json=payload_1_norm, headers={"Idempotency-Key": k1})
    inv1 = r1.json()
    prod_after = next(p for p in c1.get("/api/inventory").json() if p["id"] == prod1["id"])
    cust_after = next(c for c in c1.get("/api/customers").json() if c["id"] == cust1["id"])
    invs_after = [i for i in c1.get("/api/invoices").json() if i["id"] == inv1["id"]]

    ok1 = (
        r1.status_code == 200
        and r1_rep.status_code == 200
        and r1_rep.json()["id"] == inv1["id"]
        and r1_rep.json()["invoice_number"] == inv1["invoice_number"]
        and prod_after["stock"] == 8
        and cust_after["orders"] == 1
        and len(invs_after) == 1
    )
    record("DEF-005", "Identical normalized idempotent replay", ok1, f"id={inv1.get('id')}, stock={prod_after['stock']}, orders={cust_after['orders']}")

    # DEF-005.2: Different payloads with same key -> 409 Conflict; cross-tenant same key -> 200 OK
    mismatches = [
        {**payload_1, "customer_id": cust1_alt["id"], "client": "Other Corp"},
        {**payload_1, "line_items": [{"product_id": prod1["id"], "quantity": 3}]},
        {**payload_1, "tax": 12},
        {**payload_1, "discount": 0},
        {**payload_1, "status": "Paid"},
        {**payload_1, "client": "Hijacked Name"},
        {**payload_1, "line_items": [], "amount": "5000"},
    ]
    mismatch_statuses = [c1.post("/api/invoices", json=m, headers={"X-Idempotency-Key": k1}).status_code for m in mismatches]
    cust2 = c2.post("/api/customers", json={"name": "T2 Cust", "email": f"t2c_{secrets.token_hex(4)}@ex.com", "company": "T2 Corp", "status": "Active"}).json()
    r_cross = c2.post("/api/invoices", json={"customer_id": cust2["id"], "client": "T2 Corp", "amount": "1500", "status": "Pending"}, headers={"X-Idempotency-Key": k1})
    prod_after_409 = next(p for p in c1.get("/api/inventory").json() if p["id"] == prod1["id"])
    ok2 = all(s == 409 for s in mismatch_statuses) and r_cross.status_code == 200 and r_cross.json()["id"] != inv1["id"] and prod_after_409["stock"] == 8
    record("DEF-005", "Payload conflict 409 & cross-tenant key isolation", ok2, f"mismatch={mismatch_statuses}, cross={r_cross.status_code}, stock={prod_after_409['stock']}")

    # DEF-005.3: Legacy pre-009 idempotency row (idempotency_payload_hash IS NULL)
    leg_key = f"legacy-k-{secrets.token_hex(5)}"
    r_leg = c1.post("/api/invoices", json={"customer_id": cust1["id"], "client": "Idem Corp", "status": "Pending", "tax": 5, "discount": 0, "line_items": [{"product_id": prod1["id"], "quantity": 1}]}, headers={"X-Idempotency-Key": leg_key})
    assert r_leg.status_code == 200
    leg_id = r_leg.json()["id"]
    conn = db.get_db()
    try:
        conn.execute("UPDATE invoices SET idempotency_payload_hash = NULL WHERE id = ? AND user_id = ?", (leg_id, u1["id"]))
        conn.commit()
    finally:
        conn.close()
    r_leg_same = c1.post("/api/invoices", json={"customer_id": cust1["id"], "client": "Idem Corp", "status": "Pending", "tax": 5, "discount": 0, "line_items": [{"product_id": prod1["id"], "quantity": 1}]}, headers={"X-Idempotency-Key": leg_key})
    r_leg_diff = c1.post("/api/invoices", json={"customer_id": cust1["id"], "client": "Idem Corp", "status": "Paid", "tax": 5, "discount": 0, "line_items": [{"product_id": prod1["id"], "quantity": 2}]}, headers={"X-Idempotency-Key": leg_key})
    ok3 = r_leg_same.status_code == 200 and r_leg_same.json()["id"] == leg_id and r_leg_diff.status_code == 409
    record("DEF-005", "Legacy null-hash idempotency compatibility", ok3, f"same={r_leg_same.status_code}, diff={r_leg_diff.status_code}")

    # DEF-005.4: Simultaneous identical replay consuming 100% remaining stock + rollback on partial failure
    # prod1 stock is now 7 (10 - 2 - 1)
    # First test rollback on invalid multi-item
    prod_low = c1.post("/api/inventory", json={"name": "Tiny Item", "sku": f"SKU-TINY-{secrets.token_hex(3)}", "category": "Software", "stock": 1, "reorder": 1, "price": "₹500", "price_num": 500.0}).json()
    r_rb = c1.post("/api/invoices", json={"customer_id": cust1["id"], "line_items": [{"product_id": prod1["id"], "quantity": 2}, {"product_id": prod_low["id"], "quantity": 5}]})
    stock_after_rb = next(p["stock"] for p in c1.get("/api/inventory").json() if p["id"] == prod1["id"])
    assert r_rb.status_code == 422 and stock_after_rb == 7

    # Now launch 6 simultaneous threads ordering all 7 units with same idempotency_key
    conc_key = f"conc-k-{secrets.token_hex(5)}"
    def fire_same(_):
        cl = TestClient(ai_backend.app, base_url="http://testserver")
        return cl.post(
            "/api/invoices",
            json={"customer_id": cust1["id"], "client": "Idem Corp", "status": "Pending", "line_items": [{"product_id": prod1["id"], "quantity": 7}]},
            cookies={"session_token": u1["session"], "csrf_token": u1["csrf"]},
            headers={"X-CSRF-Token": u1["csrf"], "X-Idempotency-Key": conc_key},
        )
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        conc_res = list(ex.map(fire_same, range(6)))
    conc_statuses = [r.status_code for r in conc_res]
    conc_ids = {r.json().get("id") for r in conc_res if r.status_code == 200}
    stock_final = next(p["stock"] for p in c1.get("/api/inventory").json() if p["id"] == prod1["id"])
    ok4 = all(s == 200 for s in conc_statuses) and len(conc_ids) == 1 and stock_final == 0 and r_rb.status_code == 422 and stock_after_rb == 7
    record("DEF-005", "Concurrent idempotency stock-exhaustion & rollback", ok4, f"statuses={conc_statuses}, ids={len(conc_ids)}, final_stock={stock_final}")


def run_def006_tests():
    c1, u1 = _new_authed_client("d06_a")
    c2, _u2 = _new_authed_client("d06_b")

    cust = c1.post("/api/customers", json={"name": "Report Buyer", "email": f"rb_{secrets.token_hex(4)}@ex.com", "company": "Report Corp", "status": "Active"}).json()

    # DEF-006.1 & DEF-006.3: Calendar-month revenue vs prior-year paid revenue + Action Center & Reports invoice_number
    now_dt = datetime.now()
    today_iso = now_dt.strftime("%Y-%m-%d")
    prior_ym_dt = (now_dt.replace(day=1) - timedelta(days=5))
    prior_iso = prior_ym_dt.strftime("%Y-%m-%d")
    last_year_iso = f"{now_dt.year - 1}-01-15"

    inv_curr = c1.post("/api/invoices", json={"customer_id": cust["id"], "invoice_number": "INV-CAL-NOW", "amount": "12500", "status": "Paid", "issued": today_iso}).json()
    inv_prev = c1.post("/api/invoices", json={"customer_id": cust["id"], "invoice_number": "INV-CAL-PREV", "amount": "20000", "status": "Paid", "issued": prior_iso}).json()
    inv_old = c1.post("/api/invoices", json={"customer_id": cust["id"], "invoice_number": "INV-CAL-OLDYR", "amount": "50000", "status": "Paid", "issued": last_year_iso}).json()
    inv_ovd = c1.post("/api/invoices", json={"customer_id": cust["id"], "invoice_number": "INV-OVD-09", "amount": "8000", "status": "Overdue", "issued": today_iso, "due": prior_iso}).json()

    stats = c1.get("/api/dashboard/stats").json()
    sales_ov = c1.get("/api/sales/overview").json()
    ac = c1.get("/api/action-center").json()
    rep = c1.get("/api/reports/financial").json()

    rep_text = str(rep["rows"])
    ovd_actions = [a for a in ac["actions"] if a.get("category") == "invoices"]
    ovd_display = " ".join(f"{a.get('title', '')} {a.get('problem', '')}" for a in ovd_actions)
    # monthly_revenue should strictly equal current month's paid amount (₹12,500), NEVER lifetime (₹82,500)
    curr_m_name = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][now_dt.month - 1]
    curr_m_entry = next(m for m in sales_ov["monthly"] if m["month"] == curr_m_name)
    ok_cal = (
        stats["kpis"]["monthly_revenue"] == "₹12,500"
        and stats["kpis"]["today_revenue"] == "₹12,500"
        and abs(curr_m_entry["revenue"] - 12500.0) < 0.01
    )
    record("DEF-006", "Calendar-month revenue excludes prior months/years", ok_cal, f"dash_monthly={stats['kpis']['monthly_revenue']}, sales_curr_m={curr_m_entry['revenue']}")

    ok_nums = (
        "INV-CAL-NOW" in rep_text
        and "inv_" not in rep_text
        and "INV-OVD-09" in ovd_display
        and "inv_" not in ovd_display
    )
    record("DEF-006", "Reports & Action Center expose invoice_number without UUID leak", ok_nums, f"first_row={rep['rows'][0] if rep['rows'] else None}, ovd_title={ovd_actions[0].get('title') if ovd_actions else None}")

    # DEF-006.2: >1000 records non-truncation + pagination + date filtering + tenant isolation
    # Bulk insert 1050 invoices into isolated test DB for u1 across two distinct years
    conn = db.get_db()
    try:
        cur = conn.cursor()
        sql_ins = """
            INSERT INTO invoices (id, user_id, customer_id, invoice_number, client, amount, amount_num, due, issued, status, items, subtotal, tax, discount, total, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        batch = []
        for idx in range(1, 1051):
            iss = "2024-06-15" if idx <= 1020 else "2027-03-10"
            st = "Paid" if idx % 2 == 0 else "Pending"
            batch.append((
                f"inv_bulk_{u1['id']}_{idx:04d}", u1["id"], cust["id"], f"INV-BLK-{idx:04d}",
                "Report Corp", "₹100", 100.0, "2027-04-10", iss, st, "Bulk", 100.0, 0.0, 0.0, 100.0,
                f"2026-01-01 00:{idx // 60:02d}:{idx % 60:02d}",
            ))
        cur.executemany(sql_ins, batch)
        conn.commit()
    finally:
        conn.close()

    p1 = c1.get("/api/reports/financial?page=1&page_size=50").json()
    p22 = c1.get("/api/reports/financial?page=22&page_size=50").json()
    filt_2027 = c1.get("/api/reports/financial?start_date=2027-01-01&end_date=2027-12-31&page=1&page_size=50").json()
    c2_rep = c2.get("/api/reports/financial").json()

    sum_map = {s["label"]: s["value"] for s in p1["summary"]}
    f_map = {s["label"]: s["value"] for s in filt_2027["summary"]}
    # Total rows = 4 initial + 1050 bulk = 1054; total billed = 12500+20000+50000+8000 + 1050*100 = 90500 + 105000 = ₹195,500
    # 2027 rows = 1021..1050 = 30 rows (15 Paid * 100 = ₹1,500 collected, ₹3,000 total billed)
    ok_pag = (
        len(p1["rows"]) == 50
        and p1["pagination"]["total_rows"] == 1054
        and p1["pagination"]["total_pages"] == 22
        and len(p22["rows"]) == 4
        and sum_map["Total Invoices"] == "1054"
        and sum_map["Total Billed"] == "₹195,500"
        and filt_2027["pagination"]["total_rows"] == 30
        and f_map["Total Billed"] == "₹3,000"
        and f_map["Collected Revenue"] == "₹1,500"
        and c2_rep["pagination"]["total_rows"] == 0
    )
    record("DEF-006", "Pagination, >1000 non-truncation, date filter & isolation", ok_pag, f"total={p1['pagination']['total_rows']}, billed={sum_map.get('Total Billed')}, f2027={filt_2027['pagination']['total_rows']}")


def run_def007_tests():
    c1, u1 = _new_authed_client("d07_a")
    c2, _u2 = _new_authed_client("d07_b")

    # Seed one notification for u1 cleanly via low-stock invoice deduction
    cust = c1.post("/api/customers", json={"name": "N Buyer", "email": f"nb_{secrets.token_hex(4)}@ex.com", "company": "N Corp", "status": "Active"}).json()
    prod = c1.post("/api/inventory", json={"name": "Notify SKU", "sku": f"SKU-N-{secrets.token_hex(3)}", "category": "Software", "stock": 3, "reorder": 5, "price": "₹500", "price_num": 500.0}).json()
    c1.post("/api/invoices", json={"customer_id": cust["id"], "line_items": [{"product_id": prod["id"], "quantity": 2}]})
    notifs = c1.get("/api/notifications").json()
    assert len(notifs) >= 1
    nid = notifs[0]["id"]

    # DEF-007.1: Non-existent -> 404
    r_miss_read = c1.post("/api/notifications/9999999/read")
    r_miss_unr = c1.post("/api/notifications/9999999/unread")
    r_miss_del = c1.delete("/api/notifications/9999999")
    ok1 = r_miss_read.status_code == 404 and r_miss_unr.status_code == 404 and r_miss_del.status_code == 404
    record("DEF-007", "Non-existent notification actions return 404", ok1, f"statuses={[r_miss_read.status_code, r_miss_unr.status_code, r_miss_del.status_code]}")

    # DEF-007.2: Cross-tenant access -> identical 404 without disclosure or mutation
    r_xt_read = c2.post(f"/api/notifications/{nid}/read")
    r_xt_unr = c2.post(f"/api/notifications/{nid}/unread")
    r_xt_del = c2.delete(f"/api/notifications/{nid}")
    still_unread = next(n for n in c1.get("/api/notifications").json() if n["id"] == nid)
    ok2 = (
        r_xt_read.status_code == 404
        and r_xt_unr.status_code == 404
        and r_xt_del.status_code == 404
        and r_xt_read.json().get("detail") == r_miss_read.json().get("detail")
        and still_unread["read"] is False
    )
    record("DEF-007", "Cross-tenant notification access denied 404 without disclosure", ok2, f"statuses={[r_xt_read.status_code, r_xt_unr.status_code, r_xt_del.status_code]}")

    # DEF-007.3: Valid read, idempotent repeated read (MySQL rowcount=0 trap), mark-unread, delete, then 404
    r_r1 = c1.post(f"/api/notifications/{nid}/read")
    r_r2 = c1.post(f"/api/notifications/{nid}/read")
    r_u1 = c1.post(f"/api/notifications/{nid}/unread")
    after_u = next(n for n in c1.get("/api/notifications").json() if n["id"] == nid)
    r_del = c1.delete(f"/api/notifications/{nid}")
    r_after_del = c1.post(f"/api/notifications/{nid}/read")
    ok3 = (
        r_r1.status_code == 200 and r_r1.json().get("read") is True
        and r_r2.status_code == 200 and r_r2.json().get("read") is True
        and r_u1.status_code == 200 and r_u1.json().get("read") is False
        and after_u["read"] is False
        and r_del.status_code == 200
        and r_after_del.status_code == 404
    )
    record("DEF-007", "Idempotent mark-read, mark-unread & delete lifecycle", ok3, f"r1={r_r1.status_code}, r2={r_r2.status_code}, unread={r_u1.status_code}, del={r_del.status_code}, postdel={r_after_del.status_code}")


def run_def008_tests():
    c1, _u1 = _new_authed_client("d08_a")
    c2, _u2 = _new_authed_client("d08_b")

    c_linked = c1.post("/api/customers", json={"name": "Linked Cust", "email": f"lc_{secrets.token_hex(4)}@ex.com", "company": "Linked Co", "status": "Active"}).json()
    c_free = c1.post("/api/customers", json={"name": "Free Cust", "email": f"fc_{secrets.token_hex(4)}@ex.com", "company": "Free Co", "status": "Active"}).json()
    p_linked = c1.post("/api/inventory", json={"name": "Linked Prod", "sku": f"SKU-LP-{secrets.token_hex(3)}", "category": "Cloud", "stock": 10, "reorder": 2, "price": "₹2,000", "price_num": 2000.0}).json()
    p_free = c1.post("/api/inventory", json={"name": "Free Prod", "sku": f"SKU-FP-{secrets.token_hex(3)}", "category": "Cloud", "stock": 10, "reorder": 2, "price": "₹2,000", "price_num": 2000.0}).json()

    inv = c1.post("/api/invoices", json={"customer_id": c_linked["id"], "line_items": [{"product_id": p_linked["id"], "quantity": 1}]}).json()

    # DEF-008.1 & 008.2: Linked customer and product blocked with 409; data intact
    del_c_linked = c1.delete(f"/api/customers/{c_linked['id']}")
    del_p_linked = c1.delete(f"/api/inventory/{p_linked['id']}")
    inv_check = c1.get(f"/api/invoices/{inv['id']}")
    ok1 = (
        del_c_linked.status_code == 409
        and del_p_linked.status_code == 409
        and inv_check.status_code == 200
        and len(inv_check.json()["line_items"]) == 1
        and any(c["id"] == c_linked["id"] for c in c1.get("/api/customers").json())
        and any(p["id"] == p_linked["id"] for p in c1.get("/api/inventory").json())
    )
    record("DEF-008", "Linked customer & product delete return 409 Conflict", ok1, f"cust_del={del_c_linked.status_code}, prod_del={del_p_linked.status_code}")

    # DEF-008.3: Unlinked delete allowed (200); cross-tenant returns 404
    xt_del_c = c2.delete(f"/api/customers/{c_free['id']}")
    xt_del_p = c2.delete(f"/api/inventory/{p_free['id']}")
    del_c_free = c1.delete(f"/api/customers/{c_free['id']}")
    del_p_free = c1.delete(f"/api/inventory/{p_free['id']}")
    ok2 = (
        xt_del_c.status_code == 404
        and xt_del_p.status_code == 404
        and del_c_free.status_code == 200
        and del_p_free.status_code == 200
    )
    record("DEF-008", "Unlinked delete succeeds 200 & cross-tenant returns 404", ok2, f"free_c={del_c_free.status_code}, free_p={del_p_free.status_code}, xt={[xt_del_c.status_code, xt_del_p.status_code]}")


def run_def011_tests():
    c1, u1 = _new_authed_client("d11_a")
    c2, _u2 = _new_authed_client("d11_b")

    # Seed empty report check BEFORE adding records
    empty_pdf = c1.get("/api/reports/financial/pdf?start_date=2099-01-01&end_date=2099-01-31")
    empty_doc = pymupdf.open(stream=empty_pdf.content, filetype="pdf")
    empty_txt = "\n".join(pg.get_text() for pg in empty_doc)
    ok_empty = (
        empty_pdf.status_code == 200
        and empty_pdf.headers.get("content-type", "").startswith("application/pdf")
        and empty_pdf.content.startswith(b"%PDF-1.")
        and "Revenue Report" in empty_txt
        and "No records found" in empty_txt
    )
    record("DEF-011", "Empty report genuine PDF generation", ok_empty, f"pages={empty_doc.page_count}, magic={empty_pdf.content[:8]!r}")

    # Seed multi-tenant CSV injection + 60 paginated rows + profit product
    inj_cust = c1.post("/api/customers", json={
        "name": "=CMD|' /C calc'!A0",
        "email": f"inj_{secrets.token_hex(4)}@ex.com",
        "company": "+SUM(1,2)",
        "status": "Active",
    }).json()
    prod = c1.post("/api/inventory", json={"name": "PDF SKU", "sku": f"SKU-PDF-{secrets.token_hex(3)}", "category": "Software", "stock": 500, "reorder": 10, "price": "₹1,250", "price_num": 1250.0}).json()
    for i in range(1, 61):
        c1.post("/api/invoices", json={
            "customer_id": inj_cust["id"],
            "invoice_number": f"INV-PDF-{i:03d}",
            "client": "+SUM(1,2)",
            "amount": "1500",
            "status": "Paid" if i <= 30 else "Pending",
            "issued": "2026-12-05",
        })
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO profit_products (user_id, name, category, buy, sell, qty) VALUES (?, ?, ?, ?, ?, ?)",
            (u1["id"], "@EVIL_FORMULA()", "Software", 200.0, 500.0, 10),
        )
        conn.commit()
    finally:
        conn.close()

    # Check all 6 canonical reports + profit PDF
    pdf_checks = {}
    for rt in ("financial", "customers", "inventory", "employees", "sales", "insights"):
        res = c1.get(f"/api/reports/{rt}/pdf")
        doc = pymupdf.open(stream=res.content, filetype="pdf")
        txt = "\n".join(pg.get_text() for pg in doc)
        pdf_checks[rt] = (
            res.status_code == 200
            and res.headers.get("content-type", "").startswith("application/pdf")
            and ".pdf" in (res.headers.get("content-disposition", "").lower())
            and res.content.startswith(b"%PDF-1.")
            and len(txt.strip()) > 30
        )

    fin_res = c1.get("/api/reports/financial/pdf")
    fin_doc = pymupdf.open(stream=fin_res.content, filetype="pdf")
    fin_txt = "\n".join(pg.get_text() for pg in fin_doc)

    prof_res = c1.get("/api/profit/pdf")
    prof_doc = pymupdf.open(stream=prof_res.content, filetype="pdf")
    prof_txt = "\n".join(pg.get_text() for pg in prof_doc)

    ok_pdfs = (
        all(pdf_checks.values())
        and fin_doc.page_count >= 2
        and "Page 1 of" in fin_txt
        and "Page 2 of" in fin_txt
        and "INV-PDF-001" in fin_txt
        and "INV-PDF-060" in fin_txt
        and "INR 45,000" in fin_txt
        and "Profit Analyzer Report" in prof_txt
        and "INR 5,000" in prof_txt
        and "INR 3,000" in prof_txt
    )
    record("DEF-011", "Multi-page genuine Reports & Profit Analyzer PDFs", ok_pdfs, f"all_types={pdf_checks}, fin_pages={fin_doc.page_count}, prof_magic={prof_res.content[:8]!r}")

    # CSV complete export (>50 rows) + formula injection neutralization + tenant isolation
    csv_fin = c1.get("/api/reports/financial/csv")
    csv_cust = c1.get("/api/reports/customers/csv")
    csv_prof = c1.get("/api/profit/csv")
    c2_pdf = c2.get("/api/reports/financial/pdf")
    c2_txt = "\n".join(pg.get_text() for pg in pymupdf.open(stream=c2_pdf.content, filetype="pdf"))

    fin_csv_txt = csv_fin.content.decode("utf-8-sig")
    cust_csv_txt = csv_cust.content.decode("utf-8-sig")
    prof_csv_txt = csv_prof.content.decode("utf-8-sig")
    ok_sec = (
        csv_fin.status_code == 200
        and "INV-PDF-001" in fin_csv_txt
        and "INV-PDF-060" in fin_csv_txt
        and "\"'=CMD|" in cust_csv_txt
        and "\"'+SUM(1,2)\"" in fin_csv_txt
        and "\"'@EVIL_FORMULA()\"" in prof_csv_txt
        and "INV-PDF-" not in c2_txt
        and "+SUM(1,2)" not in c2_txt
    )
    record("DEF-011", "Complete CSV exports, formula-injection defense & tenant isolation", ok_sec, f"c2_isolated={'INV-PDF-' not in c2_txt}, csv_lines={len(fin_csv_txt.splitlines())}")


def main():
    mode_lbl = f"MySQL isolated ({_iso_info.get('database')})" if MYSQL_ISOLATED_MODE else f"SQLite isolated ({os.environ['DB_PATH']})"
    print(f"=== Running Batch 2 Regression Suite in {mode_lbl} ===")
    try:
        run_def005_tests()
        run_def006_tests()
        run_def007_tests()
        run_def008_tests()
        run_def011_tests()
    finally:
        if MYSQL_ISOLATED_MODE:
            cleanup_isolated_users(db.mysql_engine, CREATED_USER_IDS)
            cleanup_new_rate_limit_keys(db.mysql_engine, PRE_RATE_LIMIT_KEYS)
        elif _sqlite_tmp_dir and _sqlite_tmp_dir.exists():
            shutil.rmtree(_sqlite_tmp_dir, ignore_errors=True)

    passed = sum(1 for r in RESULTS if r[2])
    failed = sum(1 for r in RESULTS if not r[2])
    print(f"\nBATCH 2 REGRESSION SUMMARY ({'MySQL' if MYSQL_ISOLATED_MODE else 'SQLite'}): {passed}/{len(RESULTS)} passed, {failed} failed.")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
