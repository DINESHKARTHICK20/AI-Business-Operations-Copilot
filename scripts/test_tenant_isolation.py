"""
Tenant Isolation & Zero Data Seeding Test for New Users (Strictly Isolated)

Supports:
  default / --mysql-isolated : Runs against bizops_test + isolated_frontend_server()
  --sqlite-isolated          : Runs against an ephemeral temp SQLite DB + isolated Uvicorn worker
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import nullcontext
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

SQLITE_ISOLATED_MODE = "--sqlite-isolated" in sys.argv[1:]

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    activate_isolated_sqlite_env,
    assert_isolated_engine,
    assert_isolated_sqlite_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    isolated_frontend_server,
    sanitize_test_base_url,
    snapshot_rate_limit_keys,
)

if SQLITE_ISOLATED_MODE:
    _tmp_dir = Path(tempfile.mkdtemp(prefix="bizops_tenant_iso_"))
    _sqlite_db = (_tmp_dir / "tenant_isolation_test.db").resolve()
    activate_isolated_sqlite_env(_sqlite_db, verbose=True)
else:
    _tmp_dir = None
    _sqlite_db = None
    activate_isolated_mysql_env(verify_live=True, verbose=True)

from sqlalchemy import text
from backend.database import engine, is_mysql_mode
from backend.ai_backend import init_db

if SQLITE_ISOLATED_MODE:
    assert not is_mysql_mode(), "ISOLATION ABORT: SQLite mode cannot touch MySQL."
    assert_isolated_sqlite_engine(engine, _sqlite_db)
    init_db()
else:
    assert is_mysql_mode(), "ISOLATION ABORT: MySQL mode required on bizops_test."
    assert_isolated_engine(engine)


def _wait_health(base_url: str, timeout_s: float = 30.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=1.5) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Isolated server did not become healthy at {base_url}/health")


def run_tenant_isolation_verification() -> bool:
    created_user_ids: list[int] = []
    pre_rate_keys = snapshot_rate_limit_keys(engine) if not SQLITE_ISOLATED_MODE else set()
    sqlite_proc = None

    if SQLITE_ISOLATED_MODE:
        env = os.environ.copy()
        env["BIZOPS_DISABLE_DOTENV"] = "1"
        sqlite_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.ai_backend:app", "--host", "127.0.0.1", "--port", "8109", "--log-level", "error"],
            cwd=str(ROOT_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_health("http://127.0.0.1:8109")
        server_ctx = nullcontext("http://127.0.0.1:8109")
    else:
        server_ctx = isolated_frontend_server(frontend_port=5183, backend_port=8105)

    try:
        with server_ctx as raw_base_url:
            base_url = sanitize_test_base_url(raw_base_url)

            def register_and_login(tag: str) -> tuple[int, urllib.request.OpenerDirector, str]:
                cj = http.cookiejar.CookieJar()
                opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
                email = f"{tag}_{secrets.token_hex(6)}@disposable.local"
                password = f"IsoPass#{secrets.token_urlsafe(12)}!9"

                with opener.open(f"{base_url}/api/auth/csrf", timeout=5) as res:
                    csrf = json.loads(res.read().decode())["csrf_token"]

                reg_req = urllib.request.Request(
                    f"{base_url}/api/auth/register",
                    data=json.dumps({
                        "email": email,
                        "password": password,
                        "name": f"Isolation {tag}",
                        "company": f"Isolation {tag} Co",
                    }).encode(),
                    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
                )
                with opener.open(reg_req, timeout=5) as res:
                    uid = int(json.loads(res.read().decode())["user"]["id"])
                    created_user_ids.append(uid)

                for c in cj:
                    if c.name == "csrf_token":
                        csrf = c.value

                login_req = urllib.request.Request(
                    f"{base_url}/api/auth/login",
                    data=json.dumps({"email": email, "password": password}).encode(),
                    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
                )
                with opener.open(login_req, timeout=5) as res:
                    json.loads(res.read().decode())

                for c in cj:
                    if c.name == "csrf_token":
                        csrf = c.value
                return uid, opener, csrf

            uid_a, opener_a, csrf_a = register_and_login("tenant_a")

            # Verify Tenant A starts completely empty (zero dummy records)
            with opener_a.open(f"{base_url}/api/customers", timeout=5) as r:
                c_list = json.loads(r.read().decode())
            with opener_a.open(f"{base_url}/api/inventory", timeout=5) as r:
                p_list = json.loads(r.read().decode())
            with opener_a.open(f"{base_url}/api/invoices", timeout=5) as r:
                i_list = json.loads(r.read().decode())
            with opener_a.open(f"{base_url}/api/employees", timeout=5) as r:
                e_list = json.loads(r.read().decode())
            with opener_a.open(f"{base_url}/api/notifications", timeout=5) as r:
                n_list = json.loads(r.read().decode())
            with opener_a.open(f"{base_url}/api/dashboard/stats", timeout=5) as r:
                stats = json.loads(r.read().decode()).get("kpis", {})

            empty_ok = (
                len(c_list) == 0
                and len(p_list) == 0
                and len(i_list) == 0
                and len(e_list) == 0
                and len(n_list) == 1
                and "Welcome" in n_list[0].get("title", "")
            )

            # Tenant A creates private customer
            cust_req = urllib.request.Request(
                f"{base_url}/api/customers",
                data=json.dumps({
                    "name": "Private Client Alpha",
                    "email": "alpha@private-tenant.local",
                    "company": "Alpha Private LLC",
                    "status": "Active",
                }).encode(),
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_a},
            )
            with opener_a.open(cust_req, timeout=5) as r:
                cust_a_id = int(json.loads(r.read().decode())["id"])

            # Tenant B registers and must see 0 records + 404/403 on Tenant A's customer
            uid_b, opener_b, csrf_b = register_and_login("tenant_b")
            with opener_b.open(f"{base_url}/api/customers", timeout=5) as r:
                b_customers = json.loads(r.read().decode())
            cross_blocked = False
            try:
                opener_b.open(
                    urllib.request.Request(
                        f"{base_url}/api/customers/{cust_a_id}",
                        headers={"X-CSRF-Token": csrf_b},
                        method="DELETE",
                    ),
                    timeout=5,
                )
            except urllib.error.HTTPError as exc:
                cross_blocked = exc.code in (403, 404)

            print("\n--- TENANT ISOLATION & NO DUMMY DATA VERIFICATION (ISOLATED) ---")
            print(f"Customers count (new user): {len(c_list)} -> {'PASS' if len(c_list) == 0 else 'FAIL'}")
            print(f"Products count  (new user): {len(p_list)} -> {'PASS' if len(p_list) == 0 else 'FAIL'}")
            print(f"Invoices count  (new user): {len(i_list)} -> {'PASS' if len(i_list) == 0 else 'FAIL'}")
            print(f"Employees count (new user): {len(e_list)} -> {'PASS' if len(e_list) == 0 else 'FAIL'}")
            print(f"Dashboard Revenue (new)   : {stats.get('monthly_revenue')}")
            print(f"Tenant B sees 0 records   : {len(b_customers) == 0}")
            print(f"Cross-tenant DELETE denied: {cross_blocked}")

            ok = empty_ok and len(b_customers) == 0 and cross_blocked and uid_a != uid_b
            print(f"Final Isolation Status: {'ALL CHECKS PASSED' if ok else 'FAILED'}")
            return ok
    finally:
        if sqlite_proc is not None:
            sqlite_proc.terminate()
            try:
                sqlite_proc.wait(timeout=5)
            except Exception:
                sqlite_proc.kill()
        if not SQLITE_ISOLATED_MODE:
            assert_isolated_engine(engine)
            cleanup_isolated_users(engine, created_user_ids)
            cleanup_new_rate_limit_keys(engine, pre_rate_keys)
        else:
            assert_isolated_sqlite_engine(engine, _sqlite_db)
            with engine.begin() as conn:
                for uid in created_user_ids:
                    for tbl in ("customers", "user_sessions", "business_activities", "notifications"):
                        conn.execute(text(f"DELETE FROM {tbl} WHERE user_id = :uid"), {"uid": uid})
                    conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid})


if __name__ == "__main__":
    sys.exit(0 if run_tenant_isolation_verification() else 1)
