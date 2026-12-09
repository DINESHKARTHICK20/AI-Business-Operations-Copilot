#!/usr/bin/env python3
"""
Batch 1 Permanent Automated Regression Suite (DEF-001, DEF-002, DEF-004, DEF-009, DEF-012, DEF-013, DEF-014)
AI Business Operations Copilot

Isolation Guarantees (Section 8):
- Forces all write/destructive tests against an ephemeral SQLite DB in tempfile.gettempdir().
- Never mutates bizops_staging MySQL or backend/ai_bizops.db.
- Checks dedicated isolated MySQL test DB only when explicitly provisioned via BIZOPS_TEST_MYSQL_URL
  whose database name is strictly distinct from bizops_staging.
"""

import os
import re
import sys
import time
import shutil
import sqlite3
import tempfile
import traceback
import subprocess
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

MYSQL_ISOLATED_MODE = (
    "--mysql-isolated" in sys.argv
    or os.environ.get("BIZOPS_TEST_MODE", "").strip().lower() == "mysql_isolated"
)

# ---------------------------------------------------------------------------
# STRICT ISOLATION SETUP BEFORE IMPORTING APP MODULES
# ---------------------------------------------------------------------------
TMP_DIR = Path(tempfile.mkdtemp(prefix="bizops_batch1_reg_"))
ISO_DB = (TMP_DIR / "batch1_regression.db").resolve()
LIVE_SQLITE = (PROJECT_ROOT / "backend" / "ai_bizops.db").resolve()

if MYSQL_ISOLATED_MODE:
    from scripts.isolated_test_env import (
        activate_isolated_mysql_env,
        assert_isolated_engine,
        reset_test_mysql_tables,
    )

    activate_isolated_mysql_env(verify_live=True, verbose=True)
    READONLY_MYSQL_URL = ""
else:
    from dotenv import dotenv_values
    from scripts.isolated_test_env import activate_isolated_sqlite_env

    _prod_env_path = PROJECT_ROOT / ".env"
    READONLY_MYSQL_URL = ""
    if _prod_env_path.exists():
        _pv = dotenv_values(_prod_env_path)
        READONLY_MYSQL_URL = str(_pv.get("DATABASE_URL") or _pv.get("MYSQL_URL") or "").strip()

    activate_isolated_sqlite_env(ISO_DB, verbose=False)

import pymupdf
from sqlalchemy import create_engine, inspect, text
from starlette.testclient import TestClient

from backend.database import engine, is_mysql_mode
from backend.rate_limiter import (
    DistributedRateLimiter,
    LoginRateLimiter,
    RateLimitStorageError,
    _parse_utc_timestamp,
)
import backend.ai_backend as ai_backend

if MYSQL_ISOLATED_MODE:
    assert is_mysql_mode(), "ABORT: --mysql-isolated requires active MySQL mode on bizops_test!"
    assert_isolated_engine(engine)
    reset_test_mysql_tables(engine)
else:
    assert not is_mysql_mode(), "ABORT: Must execute write regressions in isolated SQLite mode, NOT bizops_staging!"
    assert Path(ai_backend.DB_PATH).resolve() == ISO_DB, f"ABORT: Unexpected DB_PATH={ai_backend.DB_PATH}"
    assert Path(ai_backend.DB_PATH).resolve() != LIVE_SQLITE, "ABORT: Pointing at live SQLite!"

RESULTS = []


def rec(defect: str, name: str, passed: bool, detail: str = "") -> None:
    status = "PASS" if passed else "FAIL"
    RESULTS.append({"defect": defect, "name": name, "passed": passed, "detail": detail})
    print(f"[{status}] [{defect}] {name}" + (f" :: {detail}" if detail else ""))


def register_and_login(client: TestClient, tag: str, email_override: str = None) -> dict:
    email = email_override or f"{tag}_{int(time.time() * 1000)}_{os.getpid()}@example.com"
    pw = "V3ryStr0ng#Vault!9921"
    csrf1 = client.get("/api/auth/csrf").json()["csrf_token"]
    reg = client.post(
        "/api/auth/register",
        json={"name": f"QA {tag}", "company": f"QA {tag} Pvt Ltd", "biz_type": "SaaS", "email": email, "password": pw},
        headers={"X-CSRF-Token": csrf1},
    )
    assert reg.status_code == 200, f"Register failed: {reg.status_code} {reg.text}"
    csrf2 = client.get("/api/auth/csrf").json()["csrf_token"]
    log = client.post(
        "/api/auth/login",
        json={"email": email, "password": pw},
        headers={"X-CSRF-Token": csrf2},
    )
    assert log.status_code == 200, f"Login failed: {log.status_code} {log.text}"
    csrf = client.cookies.get("csrf_token") or csrf2
    return {"email": email, "password": pw, "user_id": log.json()["user"]["id"], "csrf": csrf}


def auth_headers(csrf: str) -> dict:
    return {"X-CSRF-Token": csrf}


def extract_pdf_text(pdf_bytes: bytes) -> str:
    assert pdf_bytes.startswith(b"%PDF-"), "Expected valid %PDF- bytes"
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return " ".join("\n".join(page.get_text("text") for page in doc).split())
    finally:
        doc.close()


def run_def_012() -> tuple:
    ai_backend.init_db()
    tables = ["customers", "employees", "products", "invoices", "invoice_items", "profit_products"]
    insp = inspect(engine)
    has_default_1 = []
    missing_not_null = []
    for t in tables:
        for col in insp.get_columns(t):
            if col["name"] == "user_id":
                if col.get("nullable", True):
                    missing_not_null.append(t)
                default_val = str(col.get("default") or "").strip()
                if default_val == "1":
                    has_default_1.append(t)
    with engine.connect() as conn:
        counts = {t: int(conn.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar() or 0) for t in tables}
    rec(
        "DEF-012",
        "Fresh init_db has 0 dummy records and NOT NULL user_id (zero DEFAULT 1)",
        not has_default_1 and not missing_not_null and all(v == 0 for v in counts.values()),
        f"counts={counts}",
    )

    ai_backend.init_db()
    with engine.connect() as conn:
        restart_counts = {t: int(conn.execute(text(f"SELECT COUNT(*) FROM `{t}`")).scalar() or 0) for t in tables}
    rec("DEF-012", "Simulated restart init_db creates 0 dummy records", all(v == 0 for v in restart_counts.values()))

    c1, c2, c3 = TestClient(ai_backend.app), TestClient(ai_backend.app), TestClient(ai_backend.app)
    u1 = register_and_login(c1, "firstuser")
    u2 = register_and_login(c2, "seconduser")
    u3 = register_and_login(c3, "thirduser")
    for lbl, cl in [("user1", c1), ("user2", c2), ("user3", c3)]:
        kpis = cl.get("/api/dashboard/stats").json().get("kpis", {})
        ok = (
            kpis.get("active_customers") == "0"
            and kpis.get("monthly_revenue") == "₹0"
            and kpis.get("business_health") == "0/100"
            and cl.get("/api/customers").json() == []
            and cl.get("/api/inventory").json() == []
            and cl.get("/api/invoices").json() == []
            and cl.get("/api/employees").json() == []
            and cl.get("/api/reports/financial").json()["rows"] == []
        )
        rec("DEF-012", f"{lbl} starts with completely empty workspace & 0/100 health", ok)

    app_src = (PROJECT_ROOT / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
    rec(
        "DEF-012",
        "Frontend App.tsx removes all hardcoded fallback business arrays",
        not any(sym in app_src for sym in ["fallbackCustomers", "fallbackProducts", "fallbackInvoices", "fallbackEmployees"]),
    )
    return c1, u1, c2, u2


def run_def_009(c1: TestClient, u1: dict) -> None:
    app_src = (PROJECT_ROOT / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
    rec(
        "DEF-009",
        "Frontend removes dangerouslySetInnerHTML and implements safe JSX markdown/URL guards",
        "dangerouslySetInnerHTML" not in app_src
        and "function escapeHtml(" in app_src
        and "function isSafeLinkUrl(" in app_src
        and "function renderSafeInlineMarkdown(" in app_src,
    )

    xss_name = '<img src=x onerror="window.__xss=1"><svg onload="window.__svg=1">'
    e_res = c1.post(
        "/api/employees",
        json={"name": xss_name, "role": "SecQA", "dept": "Engineering", "salary": "₹50,000/mo", "status": "Active", "attendance": 99, "performance": 99},
        headers=auth_headers(u1["csrf"]),
    )
    assert e_res.status_code == 200
    emp_id = e_res.json()["id"]
    chat = c1.post("/api/copilot/chat", json={"message": "Show employee team performance"}, headers=auth_headers(u1["csrf"]))
    content = chat.json().get("content", "")
    rec("DEF-009", "Copilot returns markdown + entity text cleanly for safe React JSX escaping", chat.status_code == 200 and "<img src=x" in content and "**" in content)
    c1.delete(f"/api/employees/{emp_id}", headers=auth_headers(u1["csrf"]))


def run_def_001_and_def_014(c1: TestClient, u1: dict, c2: TestClient, u2: dict) -> tuple:
    # DEF-014 boundaries: Normal (> reorder), Reorder threshold (== reorder), Critical (<= 30% reorder), Out of Stock (0)
    p_norm = c1.post(
        "/api/inventory",
        json={"name": "Normal Stock Product", "sku": "SKU-ALPHA-01", "category": "Software", "stock": 20, "reorder": 10, "price": "₹5,000", "price_num": 5000.0},
        headers=auth_headers(u1["csrf"]),
    )
    assert p_norm.status_code == 200
    p_norm_j = p_norm.json()

    p_thresh = c1.post(
        "/api/inventory",
        json={"name": "Threshold Stock Product", "sku": "SKU-THRESH-02", "category": "Hardware", "stock": 10, "reorder": 10, "price": "₹2,000", "price_num": 2000.0},
        headers=auth_headers(u1["csrf"]),
    )
    assert p_thresh.status_code == 200
    p_thresh_j = p_thresh.json()

    # Transition p_thresh: 10 (Low Stock) -> 3 (Critical) -> 0 (Out of Stock) -> 25 (In Stock)
    upd_crit = c1.put(
        f"/api/inventory/{p_thresh_j['id']}",
        json={"name": "Threshold Stock Product", "sku": "SKU-THRESH-02", "category": "Hardware", "stock": 3, "reorder": 10, "price": "₹2,000", "price_num": 2000.0},
        headers=auth_headers(u1["csrf"]),
    ).json()
    upd_zero = c1.put(
        f"/api/inventory/{p_thresh_j['id']}",
        json={"name": "Threshold Stock Product", "sku": "SKU-THRESH-02", "category": "Hardware", "stock": 0, "reorder": 10, "price": "₹2,000", "price_num": 2000.0},
        headers=auth_headers(u1["csrf"]),
    ).json()

    dash_alerts_zero = [a["sku"] for a in c1.get("/api/dashboard/stats").json().get("low_stock_alerts", [])]
    notif_titles = [n["title"] for n in c1.get("/api/notifications").json()]

    # Restock / update back to In Stock (25 > 10) -> disappears from Dashboard low_stock_alerts
    upd_in = c1.put(
        f"/api/inventory/{p_thresh_j['id']}",
        json={"name": "Threshold Stock Product", "sku": "SKU-THRESH-02", "category": "Hardware", "stock": 25, "reorder": 10, "price": "₹2,000", "price_num": 2000.0},
        headers=auth_headers(u1["csrf"]),
    ).json()
    dash_alerts_after = [a["sku"] for a in c1.get("/api/dashboard/stats").json().get("low_stock_alerts", [])]

    def014_ok = (
        p_norm_j["status"] == "In Stock"
        and p_thresh_j["status"] == "Low Stock"
        and upd_crit["status"] == "Critical"
        and upd_zero["status"] == "Out of Stock"
        and "SKU-THRESH-02" in dash_alerts_zero
        and "Out of Stock: Threshold Stock Product" in notif_titles
        and "Critical: Threshold Stock Product" in notif_titles
        and "Low Stock: Threshold Stock Product" in notif_titles
        and upd_in["status"] == "In Stock"
        and "SKU-THRESH-02" not in dash_alerts_after
    )
    rec("DEF-014", "Stock thresholds (In Stock/Low Stock/Critical/Out of Stock), Dashboard alerts & Notifications match across create/update", def014_ok)

    # DEF-001 checks
    dup_create = c1.post(
        "/api/inventory",
        json={"name": "Clone SKU", "sku": "  sku-alpha-01 ", "category": "Software", "stock": 5, "reorder": 1, "price": "₹500", "price_num": 500.0},
        headers=auth_headers(u1["csrf"]),
    )
    dup_edit = c1.put(
        f"/api/inventory/{p_thresh_j['id']}",
        json={"name": "Threshold Stock Product", "sku": "sku-alpha-01", "category": "Hardware", "stock": 25, "reorder": 10, "price": "₹2,000", "price_num": 2000.0},
        headers=auth_headers(u1["csrf"]),
    )
    u2_same = c2.post(
        "/api/inventory",
        json={"name": "Tenant2 Alpha", "sku": "SKU-ALPHA-01", "category": "Software", "stock": 12, "reorder": 2, "price": "₹4,000", "price_num": 4000.0},
        headers=auth_headers(u2["csrf"]),
    )
    u2_dup = c2.post(
        "/api/inventory",
        json={"name": "Tenant2 Dup", "sku": "SKU-ALPHA-01", "category": "Software", "stock": 3, "reorder": 1, "price": "₹4,000", "price_num": 4000.0},
        headers=auth_headers(u2["csrf"]),
    )
    with ThreadPoolExecutor(max_workers=6) as ex:
        race = list(
            ex.map(
                lambda _: c1.post(
                    "/api/inventory",
                    json={"name": "Race Item", "sku": "SKU-RACE-777", "category": "Software", "stock": 5, "reorder": 1, "price": "₹500", "price_num": 500.0},
                    headers=auth_headers(u1["csrf"]),
                ).status_code,
                range(6),
            )
        )
    rec(
        "DEF-001",
        "Same-tenant duplicate SKU (create, edit, parallel race) returns 409 while cross-tenant identical SKU returns 200",
        dup_create.status_code == 409
        and dup_edit.status_code == 409
        and u2_same.status_code == 200
        and u2_dup.status_code == 409
        and race.count(200) == 1
        and race.count(409) == 5,
        f"race={race}",
    )
    # Remove race item so inventory totals stay predictable for DEF-013
    for prod in c1.get("/api/inventory").json():
        if prod["sku"] == "SKU-RACE-777":
            c1.delete(f"/api/inventory/{prod['id']}", headers=auth_headers(u1["csrf"]))
    return p_norm_j["id"], p_thresh_j["id"]


def run_def_004_and_def_013(c1: TestClient, u1: dict, c2: TestClient, u2: dict, p1_id: int, p2_id: int) -> None:
    cust = c1.post(
        "/api/customers",
        json={"name": "Meera Iyer", "email": "meera@iyer.example.com", "company": "Iyer Labs", "status": "Active", "orders": 2, "ltv": "₹50,000", "churn": 15},
        headers=auth_headers(u1["csrf"]),
    ).json()
    cid = cust["id"]
    c1.post(
        "/api/employees",
        json={"name": "Vikram Sethi", "role": "Ops Lead", "dept": "Operations", "salary": "₹80,000/mo", "status": "Active", "attendance": 95, "performance": 92},
        headers=auth_headers(u1["csrf"]),
    )

    # 0% tax invoice vs omitted tax (default 18%) + invoice stock deduction DEF-014 transition
    inv_zero = c1.post(
        "/api/invoices",
        json={"customer_id": cid, "client": "Iyer Labs", "status": "Paid", "tax": 0, "discount": 0, "line_items": [{"product_id": p1_id, "quantity": 1}]},
        headers=auth_headers(u1["csrf"]),
    ).json()
    txt_zero = extract_pdf_text(c1.get(f"/api/invoices/{inv_zero['id']}/pdf").content)
    rec(
        "DEF-004",
        "Explicit 0% tax invoice preserves 0% & INR 5,000.00 in UI/API/PDF (never defaults to 18%)",
        float(inv_zero["tax"]) == 0.0 and float(inv_zero["amount_num"]) == 5000.0 and "GST / Tax (0%):" in txt_zero and "+ INR 0.00" in txt_zero and "Grand Total: INR 5,000.00" in txt_zero and "GST / Tax (18%):" not in txt_zero,
    )

    # Multi-item + fractional 5.5% tax + discount (1*2000 + 3*19.99 = 2059.97; tax = 113.29835 -> 113.30; disc 0.27 => 2173.00)
    p_frac = c1.post(
        "/api/inventory",
        json={"name": "Precision Item", "sku": "SKU-PREC-01", "category": "Software", "stock": 40, "reorder": 5, "price": "₹19.99", "price_num": 19.99},
        headers=auth_headers(u1["csrf"]),
    ).json()
    inv_multi = c1.post(
        "/api/invoices",
        json={
            "customer_id": cid,
            "client": "Iyer Labs",
            "status": "Pending",
            "tax": 5.5,
            "discount": 0.27,
            "line_items": [
                {"product_id": p2_id, "quantity": 18},  # reduces p2 stock 25 -> 7 (<= reorder 10 -> Low Stock!)
                {"product_id": p_frac["id"], "quantity": 3},
            ],
        },
        headers=auth_headers(u1["csrf"]),
    ).json()
    # 18 * 2000 + 3 * 19.99 = 36000 + 59.97 = 36059.97; 5.5% = 1983.29835 -> 1983.30; - 0.27 = 38043.00
    txt_multi = extract_pdf_text(c1.get(f"/api/invoices/{inv_multi['id']}/pdf").content)
    rec(
        "DEF-004",
        "Multi-item 5.5% tax + discount computes exact Decimal ROUND_HALF_UP (38,043.00) across API & PDF",
        abs(float(inv_multi["subtotal"]) - 36059.97) < 1e-6 and abs(float(inv_multi["amount_num"]) - 38043.0) < 1e-6 and "GST / Tax (5.5%):" in txt_multi and "+ INR 1,983.30" in txt_multi and "- INR 0.27" in txt_multi and "Grand Total: INR 38,043.00" in txt_multi,
    )

    # Check DEF-014 invoice deduction triggered Low Stock + Dashboard alert + notification
    p2_after = [p for p in c1.get("/api/inventory").json() if p["id"] == p2_id][0]
    notifs_after = c1.get("/api/notifications").json()
    inv_notif_ok = any(inv_multi["invoice_number"] in n["desc"] and "Low Stock:" in n["title"] for n in notifs_after)
    dash_skus = [a["sku"] for a in c1.get("/api/dashboard/stats").json().get("low_stock_alerts", [])]
    restocked = c1.post(f"/api/inventory/{p2_id}/restock?quantity=50", headers=auth_headers(u1["csrf"])).json()
    dash_after_restock = [a["sku"] for a in c1.get("/api/dashboard/stats").json().get("low_stock_alerts", [])]
    rec(
        "DEF-014",
        "Invoice stock deduction updates status to Low Stock, adds Dashboard alert & notification, and Restock restores In Stock",
        p2_after["stock"] == 7 and p2_after["status"] == "Low Stock" and inv_notif_ok and "SKU-THRESH-02" in dash_skus and restocked["status"] == "In Stock" and "SKU-THRESH-02" not in dash_after_restock,
    )

    # Explicit None tax -> 0% cleanly (never fabricates 18%), DB NULL tax -> 0%, explicit 18% + discount -> 900.00
    inv_null_tax = c1.post(
        "/api/invoices",
        json={"customer_id": cid, "client": "Iyer Labs", "status": "Pending", "tax": None, "discount": 5000, "line_items": [{"product_id": p1_id, "quantity": 1}]},
        headers=auth_headers(u1["csrf"]),
    ).json()
    txt_null = extract_pdf_text(c1.get(f"/api/invoices/{inv_null_tax['id']}/pdf").content)

    inv_18 = c1.post(
        "/api/invoices",
        json={"customer_id": cid, "client": "Iyer Labs", "status": "Pending", "tax": 18, "discount": 5000, "line_items": [{"product_id": p1_id, "quantity": 1}]},
        headers=auth_headers(u1["csrf"]),
    ).json()
    txt_18 = extract_pdf_text(c1.get(f"/api/invoices/{inv_18['id']}/pdf").content)

    from sqlalchemy.exc import IntegrityError

    if MYSQL_ISOLATED_MODE:
        # MySQL Alembic schema enforces NOT NULL on invoices.tax; verify strict DDL rejection first
        null_tax_rejected = False
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        """INSERT INTO invoices (id, invoice_number, user_id, customer_id, client, items, subtotal, tax, discount, amount, amount_num, status, issued, due, idempotency_key)
                           VALUES (:id, :inv_num, :uid, :cid, :client, :items, :sub, NULL, :disc, :amt, :amt_num, :status, :issued, :due, NULL)"""
                    ),
                    {
                        "id": "inv_null_reject_probe",
                        "inv_num": "INV-NULL-REJ",
                        "uid": u1["user_id"],
                        "cid": cid,
                        "client": "NullTax Co",
                        "items": "Audit Service",
                        "sub": 1000.0,
                        "disc": 0.0,
                        "amt": "₹1,000",
                        "amt_num": 1000.0,
                        "status": "Pending",
                        "issued": "2026-01-01",
                        "due": "2026-01-31",
                    },
                )
        except IntegrityError:
            null_tax_rejected = True
        assert null_tax_rejected, "Expected MySQL NOT NULL constraint to reject NULL invoices.tax"

    with engine.begin() as conn:
        conn.execute(
            text(
                f"""INSERT INTO invoices (id, invoice_number, user_id, customer_id, client, items, subtotal, tax, discount, amount, amount_num, status, issued, due, idempotency_key)
                    VALUES (:id, :inv_num, :uid, :cid, :client, :items, :sub, {'0.0' if MYSQL_ISOLATED_MODE else 'NULL'}, :disc, :amt, :amt_num, :status, :issued, :due, NULL)"""
            ),
            {
                "id": "inv_null_db",
                "inv_num": "INV-NULL-DB",
                "uid": u1["user_id"],
                "cid": cid,
                "client": "NullTax Co",
                "items": "Audit Service",
                "sub": 1000.0,
                "disc": 0.0,
                "amt": "₹1,000",
                "amt_num": 1000.0,
                "status": "Pending",
                "issued": "2026-01-01",
                "due": "2026-01-31",
            },
        )
        conn.execute(
            text(
                """INSERT INTO invoices (id, invoice_number, user_id, customer_id, client, items, subtotal, tax, discount, amount, amount_num, status, issued, due, idempotency_key)
                   VALUES (:id, :inv_num, :uid, :cid, :client, :items, :sub, :tax, :disc, :amt, :amt_num, :status, :issued, :due, NULL)"""
            ),
            {
                "id": "inv_leg_0",
                "inv_num": "INV-LEG-0",
                "uid": u1["user_id"],
                "cid": cid,
                "client": "Legacy Co",
                "items": "Legacy Service",
                "sub": 0.0,
                "tax": 0.0,
                "disc": 0.0,
                "amt": "₹1,03,500",
                "amt_num": 103500.0,
                "status": "Paid",
                "issued": "2026-01-01",
                "due": "2026-01-31",
            },
        )

    txt_null_db = extract_pdf_text(c1.get("/api/invoices/inv_null_db/pdf").content)
    txt_leg = extract_pdf_text(c1.get("/api/invoices/inv_leg_0/pdf").content)

    rec(
        "DEF-004",
        "Null/missing tax defaults safely to 0% without fabricating 18%, while explicit 18% + discount computes 900.00",
        float(inv_null_tax["tax"]) == 0.0
        and float(inv_null_tax["amount_num"]) == 0.0
        and "GST / Tax (0%):" in txt_null
        and "GST / Tax (18%):" not in txt_null
        and "GST / Tax (0%):" in txt_null_db
        and "GST / Tax (18%):" not in txt_null_db
        and float(inv_18["tax"]) == 18.0
        and float(inv_18["amount_num"]) == 900.0
        and "GST / Tax (18%):" in txt_18
        and "Grand Total: INR 900.00" in txt_18,
    )
    rec("DEF-004", "Historical zero-subtotal zero-tax row renders INR 103,500.00 without phantom 18%", "Grand Total: INR 103,500.00" in txt_leg and "GST / Tax (18%):" not in txt_leg)

    # DEF-013: Verify all 6 canonical report types & independent fixture totals
    reports = {t: c1.get(f"/api/reports/{t}").json() for t in ["financial", "customers", "inventory", "employees", "sales", "insights"]}
    sum_map = lambda r: {x["label"]: x["value"] for x in r["summary"]}
    fin_s = sum_map(reports["financial"])
    inv_s = sum_map(reports["inventory"])
    emp_s = sum_map(reports["employees"])
    sales_s = sum_map(reports["sales"])

    # Independent calculation:
    # Invoices: Paid = 5000 + 103500 = 108,500; Billed = 108500 + 38043 + 0 + 900 + 1000 = 148,443
    # Inventory: p1 (17 * 5000 = 85000) + p2 (57 * 2000 = 114000) + p_frac (37 * 19.99 = 739.63) = 199,739.63; units = 17+57+37 = 111
    math_ok = (
        fin_s["Collected Revenue"] == "₹108,500"
        and fin_s["Total Billed"] == "₹148,443"
        and inv_s["Total SKUs"] == "3"
        and inv_s["Total Units on Hand"] == "111"
        and inv_s["Inventory Valuation"] == "₹199,739.63"
        and emp_s["Average Attendance"] == "95%"
        and emp_s["Average Performance"] == "92%"
        and sales_s["Total Billed Sales"] == "₹148,443"
        and sales_s["Collected Sales"] == "₹108,500"
        and len(reports["insights"]["rows"]) >= 4
    )
    rec("DEF-013", "All 6 canonical reports match independently computed fixture totals", math_ok, f"fin={fin_s}, inv={inv_s}")

    # Tenant isolation & validation on reports (2 rows in 2026-01-01..2026-01-02: inv_leg_0 & inv_null_db)
    fut = c1.get("/api/reports/financial?start_date=2099-01-01&end_date=2099-01-31")
    past = c1.get("/api/reports/financial?start_date=2026-01-01&end_date=2026-01-02")
    bad_t = c1.get("/api/reports/invalid_report")
    anon_res = TestClient(ai_backend.app).get("/api/reports/financial")
    u2_rep = c2.get("/api/reports/financial").json()
    rec(
        "DEF-013",
        "Report date filtering, 422 invalid type, 401 unauth & tenant isolation strictly enforced",
        fut.json()["rows"] == [] and len(past.json()["rows"]) == 2 and bad_t.status_code == 422 and anon_res.status_code == 401 and u2_rep["rows"] == [],
    )


def run_def_002() -> None:
    # Malformed + offset timestamp tests + multi-worker subprocess enforcement + registration/login 429 + 503 outage
    dt_ist = _parse_utc_timestamp("2026-12-04T15:30:00+05:30")
    dt_bad = _parse_utc_timestamp("bad-ts")
    rec("DEF-002", "_parse_utc_timestamp normalizes offsets to naive UTC and returns None cleanly on malformed strings", dt_ist == datetime(2026, 12, 4, 10, 0, 0) and dt_bad is None)

    lim = DistributedRateLimiter(prefix="regd2", max_attempts=3, window_seconds=120)
    if not MYSQL_ISOLATED_MODE:
        conn = sqlite3.connect(ISO_DB)
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT OR REPLACE INTO rate_limits (rate_key, attempts, first_attempt_at, last_attempt_at, expires_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (lim._make_key("corrupt_res"), 5, "x", "y", "not-a-ts", now_iso, now_iso),
        )
        conn.commit()
        conn.close()
    else:
        past_dt = (datetime.now(timezone.utc) - timedelta(seconds=5)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        with engine.begin() as conn:
            conn.execute(
                text(
                    "REPLACE INTO rate_limits (rate_key, attempts, first_attempt_at, last_attempt_at, expires_at, created_at, updated_at) "
                    "VALUES (:k, 5, :p, :p, :p, :p, :p)"
                ),
                {"k": lim._make_key("corrupt_res"), "p": past_dt},
            )
    ok_res, att_res, _ = lim.reserve("corrupt_res", max_attempts=3, window_seconds=120, cost=1)
    rec("DEF-002", "Expired/malformed expires_at resets safely in reserve without HTTP 503", ok_res is True and att_res == 1)

    # Multi-worker enforcement across 2 separate OS Python processes sharing active isolated DB
    worker_env_setup = (
        "from scripts.isolated_test_env import activate_isolated_mysql_env\nactivate_isolated_mysql_env(verify_live=False, verbose=False)\n"
        if MYSQL_ISOLATED_MODE
        else f"import backend.security_config\nos.environ['USE_MYSQL'] = 'false'\nos.environ['DB_BACKEND'] = 'sqlite'\nos.environ['DB_PATH'] = {repr(str(ISO_DB))}\nos.environ['DATABASE_URL'] = {repr(f'sqlite:///{ISO_DB.as_posix()}')}\n"
    )
    worker_script = TMP_DIR / "rl_worker.py"
    worker_script.write_text(
        f"""
import os, sys
sys.path.insert(0, {repr(str(PROJECT_ROOT))})
{worker_env_setup}from backend.rate_limiter import LoginRateLimiter
rl = LoginRateLimiter()
cmd = sys.argv[1]
key = '198.51.100.77:multiworker@example.com'
if cmd == 'inc':
    n = int(sys.argv[2])
    for _ in range(n):
        rl.record_failure(key)
    print(rl.is_rate_limited_key(key))
elif cmd == 'chk':
    print(f"{{rl.is_rate_limited_key(key)}}:{{rl.get_remaining_seconds(key)}}")
""",
        encoding="utf-8",
    )
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limits"))
    p1_out = subprocess.run([sys.executable, str(worker_script), "inc", "3"], capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    p2_out = subprocess.run([sys.executable, str(worker_script), "inc", "2"], capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    chk_out = subprocess.run([sys.executable, str(worker_script), "chk"], capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    lim_flag, rem_s = chk_out.split(":")
    rec(
        "DEF-002",
        "Multi-worker subprocess rate-limit sharing enforces cumulative 5-failure threshold across separate OS processes",
        p1_out.endswith("False") and p2_out.endswith("True") and lim_flag == "True" and int(rem_s) > 0,
        f"p1={p1_out}, p2={p2_out}, chk={chk_out}",
    )

    # Live registration 15 -> 429 & login 5 -> 429 + cooldown expiration recovery + 503 DB failure
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limits"))
    reg_client = TestClient(ai_backend.app)
    csrf_s = reg_client.get("/api/auth/csrf").json()["csrf_token"]
    s_codes = []
    for i in range(16):
        rs = reg_client.post(
            "/api/auth/register",
            json={"name": "RL Probe", "company": "RL Corp", "biz_type": "SaaS", "email": f"reg_rl_{i}_{int(time.time()*1000)}@example.com", "password": "ValidStrongPassword!2026"},
            headers={"X-CSRF-Token": csrf_s},
        )
        s_codes.append((rs.status_code, rs.headers.get("Retry-After")))

    target_email = f"lock_rec_{int(time.time()*1000)}@example.com"
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limits"))
    u_lock = register_and_login(TestClient(ai_backend.app), "lockrec", email_override=target_email)
    l_cli = TestClient(ai_backend.app)
    csrf_l = l_cli.get("/api/auth/csrf").json()["csrf_token"]
    l_codes = []
    for i in range(6):
        r = l_cli.post("/api/auth/login", json={"email": target_email, "password": f"BadPass!_{i}"}, headers={"X-CSRF-Token": csrf_l})
        l_codes.append((r.status_code, r.headers.get("Retry-After")))

    expired = (datetime.now(timezone.utc) - timedelta(seconds=10)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
    with engine.begin() as conn:
        conn.execute(text("UPDATE rate_limits SET expires_at = :exp"), {"exp": expired})
    rec_login = l_cli.post("/api/auth/login", json={"email": target_email, "password": u_lock["password"]}, headers={"X-CSRF-Token": csrf_l})

    # Genuine storage outage protection: missing rate_limits table -> HTTP 503 fail-closed & clean recovery
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE rate_limits RENAME TO rate_limits_bak"))
    try:
        outage_res = l_cli.post("/api/auth/login", json={"email": target_email, "password": u_lock["password"]}, headers={"X-CSRF-Token": csrf_l})
    finally:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE rate_limits_bak RENAME TO rate_limits"))

    rec(
        "DEF-002",
        "Signup/Login rate limits enforce 429 + Retry-After, recover post-cooldown, and fail closed (503) on storage outage",
        all(c == 200 for c, _ in s_codes[:15])
        and s_codes[15][0] == 429 and int(s_codes[15][1] or 0) > 0
        and [c for c, _ in l_codes[:5]] == [401] * 5
        and l_codes[5][0] == 429 and int(l_codes[5][1] or 0) > 0
        and rec_login.status_code == 200
        and outage_res.status_code == 503,
    )


def check_isolated_mysql_gate() -> None:
    """Safely verifies isolated MySQL schema, indexes, foreign keys & cleanup."""
    if MYSQL_ISOLATED_MODE:
        db_name = assert_isolated_engine(engine)
        insp = inspect(engine)
        indexes = insp.get_indexes("products")
        uniq = insp.get_unique_constraints("products")
        fks = insp.get_foreign_keys("invoices")
        print(f"[INFO] [MYSQL-ISO] Verified isolated MySQL '{db_name}': indexes={len(indexes)}, unique={len(uniq)}, invoice_fks={len(fks)}")
        reset_test_mysql_tables(engine)
        return
    test_url = os.environ.get("BIZOPS_TEST_MYSQL_URL", "").strip()
    if not test_url or "bizops_staging" in test_url.lower():
        print("[INFO] [MYSQL-ISO] Running in SQLite mode; pass --mysql-isolated to execute directly against bizops_test.")
        return
    eng = create_engine(test_url)
    with eng.connect() as conn:
        db_name = conn.execute(text("SELECT DATABASE()")).scalar()
        assert db_name and db_name.lower() != "bizops_staging", "ABORT: Isolated MySQL URL resolved to bizops_staging!"
    insp = inspect(eng)
    indexes = insp.get_indexes("products")
    uniq = insp.get_unique_constraints("products")
    print(f"[INFO] [MYSQL-ISO] Connected safely to isolated MySQL DB '{db_name}': indexes={len(indexes)}, unique={len(uniq)}")


def main() -> int:
    try:
        c1, u1, c2, u2 = run_def_012()
        run_def_009(c1, u1)
        p1_id, p2_id = run_def_001_and_def_014(c1, u1, c2, u2)
        run_def_004_and_def_013(c1, u1, c2, u2, p1_id, p2_id)
        run_def_002()
        check_isolated_mysql_gate()
    except Exception:
        traceback.print_exc()
        return 2
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    failed = [r for r in RESULTS if not r["passed"]]
    print(f"\nBATCH 1 REGRESSION SUITE SUMMARY: {len(RESULTS) - len(failed)}/{len(RESULTS)} passed.")
    if failed:
        print("FAILED:", failed)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
