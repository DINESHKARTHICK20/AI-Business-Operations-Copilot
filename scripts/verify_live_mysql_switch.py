"""
End-to-End Verification of Isolated MySQL Mode via Isolated Frontend Proxy (NEVER localhost:5173)
"""

from __future__ import annotations

import http.cookiejar
import json
import secrets
import shutil
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    assert_isolated_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    isolated_frontend_server,
    sanitize_test_base_url,
    snapshot_rate_limit_keys,
)

activate_isolated_mysql_env(verify_live=True, verbose=True)

from sqlalchemy import text
from backend.database import mysql_engine
from scripts.db_baseline import capture_db_baseline, compare_db_baselines

assert_isolated_engine(mysql_engine)


def main() -> int:
    print("=" * 70)
    print("ISOLATED MYSQL END-TO-END WORKFLOW VERIFICATION")
    print("=" * 70)

    pre_baseline = capture_db_baseline(mysql_engine)
    pre_rate_keys = snapshot_rate_limit_keys(mysql_engine)
    created_user_ids: list[int] = []
    sq_tmp = Path(tempfile.mkdtemp(prefix="bizops_switch_sq_"))
    sq_db = sq_tmp / "isolated_shadow.db"
    sq_conn = sqlite3.connect(str(sq_db))
    sq_conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT);")
    sq_conn.commit()
    sq_conn.close()

    try:
        with isolated_frontend_server(frontend_port=5185, backend_port=8107) as raw_url:
            base_url = sanitize_test_base_url(raw_url)
            cj = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

            with opener.open(f"{base_url}/api/auth/csrf", timeout=5) as res:
                csrf_token = json.loads(res.read().decode())["csrf_token"]

            disp_email = f"live_switch_{secrets.token_hex(6)}@disposable.local"
            disp_pw = f"K9#vQ4${secrets.token_urlsafe(12)}!7"
            with opener.open(urllib.request.Request(
                f"{base_url}/api/auth/register",
                data=json.dumps({"name": "Switch Operator", "email": disp_email, "password": disp_pw, "company": "Zeta Ops"}).encode(),
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_token},
            ), timeout=5) as res:
                disp_uid = int(json.loads(res.read().decode())["user"]["id"])
                created_user_ids.append(disp_uid)

            for c in cj:
                if c.name == "csrf_token":
                    csrf_token = c.value

            with opener.open(urllib.request.Request(
                f"{base_url}/api/auth/login",
                data=json.dumps({"email": disp_email, "password": disp_pw}).encode(),
                headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_token},
            ), timeout=5) as res:
                assert res.status == 200

            for c in cj:
                if c.name == "csrf_token":
                    csrf_token = c.value
            headers_csrf = {"X-CSRF-Token": csrf_token, "Content-Type": "application/json"}

            # Create customer via HTTP proxy and prove MySQL persistence without touching SQLite shadow
            marker_email = f"switch_check_{secrets.token_hex(4)}@disposable.local"
            with opener.open(urllib.request.Request(
                f"{base_url}/api/customers",
                data=json.dumps({"name": "Switch Client", "email": marker_email, "company": "Switch Co"}).encode(),
                headers=headers_csrf,
            ), timeout=5) as res:
                cid = int(json.loads(res.read().decode())["id"])

            with mysql_engine.connect() as conn:
                my_row = conn.execute(text("SELECT email FROM customers WHERE id = :id"), {"id": cid}).fetchone()
            sq_conn = sqlite3.connect(str(sq_db))
            sq_cnt = sq_conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
            sq_conn.close()
            assert my_row and my_row[0] == marker_email and sq_cnt == 0, "Write did not route strictly to isolated MySQL"

            with opener.open(urllib.request.Request(f"{base_url}/api/auth/logout", data=b"{}", headers=headers_csrf), timeout=5) as res:
                assert res.status == 200
            me_code = 200
            try:
                opener.open(f"{base_url}/api/auth/me", timeout=5)
            except urllib.error.HTTPError as exc:
                me_code = exc.code
            assert me_code == 401, f"Expected 401 after logout, got {me_code}"
            print("[PASS] Isolated MySQL end-to-end proxy, persistence & session invalidation verified.")
            return 0
    finally:
        cleanup_isolated_users(mysql_engine, created_user_ids)
        cleanup_new_rate_limit_keys(mysql_engine, pre_rate_keys)
        shutil.rmtree(sq_tmp, ignore_errors=True)
        post = capture_db_baseline(mysql_engine)
        ok_clean, diff = compare_db_baselines(pre_baseline, post, ignore_tables=())
        print(f"Post-Cleanup Parity (bizops_test): ok={ok_clean}, diff={diff}")


if __name__ == "__main__":
    sys.exit(main())
