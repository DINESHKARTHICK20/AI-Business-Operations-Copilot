#!/usr/bin/env python3
"""
SEC-14 Verification Suite: Secret Key Security & Environment Configuration Hardening
AI Business Operations Copilot

Tests all 20 mandatory security & configuration scenarios on isolated disposable accounts
and temporary OS worker processes without modifying genuine business accounts or leaking secrets.
"""

import os
import sys
import time
import json
import secrets
import tempfile
import urllib.request
import urllib.error
import subprocess
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

SQLITE_ISOLATED_MODE = "--sqlite-isolated" in sys.argv[1:]

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    activate_isolated_sqlite_env,
    assert_isolated_engine,
    assert_isolated_sqlite_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    reset_test_mysql_tables,
    snapshot_rate_limit_keys,
)

if SQLITE_ISOLATED_MODE:
    _sec14_tmp_dir = Path(tempfile.mkdtemp(prefix="bizops_sec14_sqlite_"))
    _sec14_sqlite_db = (_sec14_tmp_dir / "sec14_test.db").resolve()
    activate_isolated_sqlite_env(_sec14_sqlite_db, verbose=True)
else:
    _sec14_tmp_dir = None
    _sec14_sqlite_db = None
    activate_isolated_mysql_env(verify_live=True, verbose=True)

from starlette.testclient import TestClient
from sqlalchemy import text
from backend.database import engine, is_mysql_mode, test_database_connection

if SQLITE_ISOLATED_MODE:
    assert not is_mysql_mode(), "ISOLATION ABORT: SQLite mode cannot target MySQL."
    assert_isolated_sqlite_engine(engine, _sec14_sqlite_db)
else:
    assert is_mysql_mode(), "ISOLATION ABORT: MySQL mode required on bizops_test."
    assert_isolated_engine(engine)

from backend.security_config import (
    check_secret_strength,
    sanitize_sensitive_text,
    get_configured_admin_api_key,
)
from backend.rate_limiter import login_limiter, hash_identifier, session_cleanup_limiter
from scripts.db_baseline import capture_db_baseline, compare_db_baselines
from backend.ai_backend import (
    app,
    init_db,
    SECRET_KEY,
    RATE_LIMIT_SALT,
    generate_session_csrf_token,
    verify_session_csrf_token,
)

if SQLITE_ISOLATED_MODE:
    init_db()


class SEC14VerificationSuite:
    def __init__(self):
        if not SQLITE_ISOLATED_MODE:
            assert_isolated_engine(engine)
            reset_test_mysql_tables(engine)
        self.client = TestClient(app)
        self.results: Dict[str, Dict[str, Any]] = {}
        self.disposable_user_ids: List[int] = []
        self.disposable_tokens: List[str] = []
        self.disposable_emails: List[str] = []
        self.pre_rate_keys = snapshot_rate_limit_keys(engine) if not SQLITE_ISOLATED_MODE else set()
        self.pre_baseline = capture_db_baseline(engine)
        self.baseline_act = self.pre_baseline["counts"].get("business_activities", 0)

    def record(self, test_id: str, title: str, passed: bool, details: str):
        self.results[test_id] = {"title": title, "status": "PASS" if passed else "FAIL", "details": details}
        tag = "PASS" if passed else "FAIL"
        print(f"[{tag}] {test_id}: {title}")
        print(f"       Details: {details}")

    def create_disposable_user(self, prefix: str = "sec14") -> tuple[int, str, str]:
        email = f"{prefix}_{secrets.token_hex(6)}@disposable.local"
        pw = f"K9#vQ4${secrets.token_urlsafe(12)}!7"
        self.disposable_emails.append(email)
        csrf = self.client.get("/api/auth/csrf").json()["csrf_token"]
        res = self.client.post(
            "/api/auth/register",
            json={"name": "Operator Alpha", "email": email, "password": pw, "company": "Verify Operations"},
            headers={"x-csrf-token": csrf},
        )
        if res.status_code != 200:
            raise RuntimeError(f"Failed disposable registration ({res.status_code}): {res.text}")
        uid = int(res.json()["user"]["id"])
        self.disposable_user_ids.append(uid)
        return uid, email, pw

    def cleanup(self):
        if not SQLITE_ISOLATED_MODE:
            assert_isolated_engine(engine)
            with engine.begin() as conn:
                for tok in self.disposable_tokens:
                    conn.execute(text("DELETE FROM user_sessions WHERE token = :t"), {"t": tok})
            cleanup_isolated_users(engine, self.disposable_user_ids)
            cleanup_new_rate_limit_keys(engine, self.pre_rate_keys)
        else:
            assert_isolated_sqlite_engine(engine, _sec14_sqlite_db)
            with engine.begin() as conn:
                for tok in self.disposable_tokens:
                    conn.execute(text("DELETE FROM user_sessions WHERE token = :t"), {"t": tok})
                for uid in self.disposable_user_ids:
                    for tbl in ("user_sessions", "business_activities", "notifications", "invoice_sequences"):
                        conn.execute(text(f"DELETE FROM {tbl} WHERE user_id = :u"), {"u": uid})
                    conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
                for em in self.disposable_emails:
                    for rk in (
                        f"login:{hash_identifier(f'acc_global:{em}')}",
                        f"login:{hash_identifier(f'acc_ip:127.0.0.1:{em}')}",
                        f"login:{hash_identifier(f'acc_ip:testclient:{em}')}",
                    ):
                        conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :rk"), {"rk": rk})
                conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :rk"), {"rk": f"login:{hash_identifier('ip:127.0.0.1')}"})
                conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :rk"), {"rk": f"login:{hash_identifier('ip:testclient')}"})
                conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :rk"), {"rk": f"signup:{hash_identifier('ip:127.0.0.1')}"})
                conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :rk"), {"rk": f"signup:{hash_identifier('ip:testclient')}"})
                conn.execute(text("DELETE FROM rate_limits WHERE rate_key = :rk"), {"rk": session_cleanup_limiter._backend._make_key("uid:admin_maintenance")})
        self.disposable_tokens.clear()
        self.disposable_user_ids.clear()
        self.disposable_emails.clear()

    def _run_startup_probe(self, env_overrides: dict, unset_vars: list[str] | None = None) -> tuple[int, str]:
        env = os.environ.copy()
        env["BIZOPS_DISABLE_DOTENV"] = "1"
        for k in (unset_vars or []):
            env.pop(k, None)
        env.update(env_overrides)
        proc = subprocess.run(
            [sys.executable, "-c", "import backend.ai_backend"],
            cwd=str(ROOT_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
        )
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        return proc.returncode, combined

    def run_all(self) -> bool:
        print("=" * 74)
        print(" SEC-14 SECRET KEY SECURITY & ENVIRONMENT CONFIGURATION VERIFICATION")
        print("=" * 74)

        try:
            # 1. Valid secret configuration
            sk_ok = check_secret_strength(SECRET_KEY, "SECRET_KEY") is None
            rs_ok = check_secret_strength(RATE_LIMIT_SALT, "RATE_LIMIT_SALT") is None
            adm = get_configured_admin_api_key()
            adm_ok = adm is not None and check_secret_strength(adm, "ADMIN_API_KEY") is None
            sep_ok = (SECRET_KEY != RATE_LIMIT_SALT) and (adm != SECRET_KEY) and (adm != RATE_LIMIT_SALT)
            self.record(
                "TEST-01",
                "Valid Secret Configuration & Cryptographic Separation",
                sk_ok and rs_ok and adm_ok and sep_ok,
                f"SECRET_KEY>=32={sk_ok}(len={len(SECRET_KEY)}), RATE_LIMIT_SALT>=32={rs_ok}(len={len(RATE_LIMIT_SALT)}), ADMIN_API_KEY>=32={adm_ok}, distinct={sep_ok}",
            )

            # 2. Missing production SECRET_KEY
            rc2, out2 = self._run_startup_probe(
                {"ENVIRONMENT": "production", "RATE_LIMIT_SALT": secrets.token_urlsafe(48)},
                unset_vars=["SECRET_KEY"],
            )
            self.record(
                "TEST-02",
                "Missing Production SECRET_KEY Causes Safe Startup Failure",
                rc2 != 0 and "SECRET_KEY" in out2 and "bizops_prod" not in out2,
                f"exit_code={rc2}, rejected_cleanly={'SECRET_KEY' in out2}",
            )

            # 3. Empty secret values
            rc3a, out3a = self._run_startup_probe(
                {"ENVIRONMENT": "production", "SECRET_KEY": "", "RATE_LIMIT_SALT": secrets.token_urlsafe(48)}
            )
            rc3b, out3b = self._run_startup_probe(
                {"ENVIRONMENT": "production", "SECRET_KEY": secrets.token_urlsafe(48), "RATE_LIMIT_SALT": "   "}
            )
            self.record(
                "TEST-03",
                "Empty & Whitespace Secret Values Rejected",
                rc3a != 0 and rc3b != 0 and "SECRET_KEY" in out3a and "RATE_LIMIT_SALT" in out3b,
                f"empty_sk_exit={rc3a}, empty_salt_exit={rc3b}",
            )

            # 4. Weak or placeholder secrets
            weak_candidates = [
                "short_key",
                "a" * 64,
                "bizops_prod_secret_key_change_in_production_2026",
                "bizops_rate_limit_salt_sec08_v2",
                "changeme_1234567890123456789012345678",
                "<REPLACE_WITH_MIN_32_CHAR_RANDOM_SECRET>",
            ]
            weak_all_rejected = all(check_secret_strength(c, "TEST") is not None for c in weak_candidates)
            rc4, out4 = self._run_startup_probe(
                {
                    "ENVIRONMENT": "production",
                    "SECRET_KEY": "bizops_prod_secret_key_change_in_production_2026",
                    "RATE_LIMIT_SALT": "bizops_rate_limit_salt_sec08_v2",
                }
            )
            self.record(
                "TEST-04",
                "Weak, Low-Entropy & Legacy Placeholder Secrets Rejected",
                weak_all_rejected and rc4 != 0,
                f"weak_candidates_rejected={weak_all_rejected}, legacy_fallback_startup_exit={rc4}",
            )

            # 5, 6, 8, 9. Multi-worker & Restart Secret Consistency + Cross-Worker CSRF + Rate-Limit Consistency
            uid, disp_email, disp_pw = self.create_disposable_user("sec14_worker")
            rl_email = f"sec14_rl_{secrets.token_hex(5)}@disposable.local"
            self.disposable_emails.append(rl_email)

            worker_env = os.environ.copy()
            worker_env["BIZOPS_DISABLE_DOTENV"] = "1"
            assert "bizops_staging" not in str(worker_env.get("DATABASE_URL", "")).lower()

            p1 = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "backend.ai_backend:app", "--host", "127.0.0.1", "--port", "8031", "--log-level", "error"],
                cwd=str(ROOT_DIR),
                env=worker_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            p2 = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "backend.ai_backend:app", "--host", "127.0.0.1", "--port", "8032", "--log-level", "error"],
                cwd=str(ROOT_DIR),
                env=worker_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            w_csrf_match = False
            cross_worker_csrf_ok = False
            cross_worker_rl_ok = False
            restart_session_ok = False
            restart_rl_ok = False

            try:
                for port in (8031, 8032):
                    for _ in range(30):
                        time.sleep(0.35)
                        try:
                            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                                if r.status == 200:
                                    break
                        except Exception:
                            pass

                # Log in on Worker 1 (port 8031)
                import http.cookiejar
                cj = http.cookiejar.CookieJar()
                opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
                req_log = urllib.request.Request(
                    "http://127.0.0.1:8031/api/auth/login",
                    data=json.dumps({"email": disp_email, "password": disp_pw}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with opener.open(req_log, timeout=5) as r:
                    log_j = json.loads(r.read().decode())
                    csrf_w1 = log_j["csrf_token"]
                    sess_tok = next(c.value for c in cj if c.name == "session_token")
                    self.disposable_tokens.append(sess_tok)

                # Get CSRF on Worker 2 (8032) with Worker 1 session cookie -> must match (same SECRET_KEY)
                with opener.open("http://127.0.0.1:8032/api/auth/csrf", timeout=5) as r2:
                    csrf_w2 = json.loads(r2.read().decode())["csrf_token"]
                w_csrf_match = (csrf_w1 == csrf_w2 and len(csrf_w1) == 64)

                # Perform CSRF-protected state-changing POST on Worker 2 using token issued on Worker 1
                req_post_w2 = urllib.request.Request(
                    "http://127.0.0.1:8032/api/notifications/read-all",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_w1},
                    method="POST",
                )
                with opener.open(req_post_w2, timeout=5) as rw2:
                    cross_worker_csrf_ok = (rw2.status == 200)

                # Rate-limit consistency across Worker 1 and Worker 2
                for i in range(3):
                    try:
                        urllib.request.urlopen(urllib.request.Request(
                            "http://127.0.0.1:8031/api/auth/login",
                            data=json.dumps({"email": rl_email, "password": f"Wrong{i}"}).encode(),
                            headers={"Content-Type": "application/json"},
                        ))
                    except urllib.error.HTTPError:
                        pass
                for i in range(2):
                    try:
                        urllib.request.urlopen(urllib.request.Request(
                            "http://127.0.0.1:8032/api/auth/login",
                            data=json.dumps({"email": rl_email, "password": f"WrongB{i}"}).encode(),
                            headers={"Content-Type": "application/json"},
                        ))
                    except urllib.error.HTTPError:
                        pass
                w2_blocked_code = 0
                try:
                    urllib.request.urlopen(urllib.request.Request(
                        "http://127.0.0.1:8032/api/auth/login",
                        data=json.dumps({"email": rl_email, "password": "WrongFinal"}).encode(),
                        headers={"Content-Type": "application/json"},
                    ))
                except urllib.error.HTTPError as he:
                    w2_blocked_code = he.code
                cross_worker_rl_ok = (w2_blocked_code == 429)

            finally:
                for p in (p1, p2):
                    p.terminate()
                    p.wait(timeout=4)

            # Test persistence across fresh restart on Worker 3 (port 8033)
            p3 = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "backend.ai_backend:app", "--host", "127.0.0.1", "--port", "8033", "--log-level", "error"],
                cwd=str(ROOT_DIR),
                env=worker_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                for _ in range(30):
                    time.sleep(0.35)
                    try:
                        with urllib.request.urlopen("http://127.0.0.1:8033/health", timeout=1) as r:
                            if r.status == 200:
                                break
                    except Exception:
                        pass

                with opener.open("http://127.0.0.1:8033/api/auth/me", timeout=5) as rme:
                    restart_session_ok = (rme.status == 200)

                w3_code = 0
                try:
                    urllib.request.urlopen(urllib.request.Request(
                        "http://127.0.0.1:8033/api/auth/login",
                        data=json.dumps({"email": rl_email, "password": "AfterRestart"}).encode(),
                        headers={"Content-Type": "application/json"},
                    ))
                except urllib.error.HTTPError as he:
                    w3_code = he.code
                restart_rl_ok = (w3_code == 429)
            finally:
                p3.terminate()
                p3.wait(timeout=4)

            self.record("TEST-05", "Consistent Secret Configuration Across Separate OS Workers", w_csrf_match, f"Worker1==Worker2 CSRF digest match={w_csrf_match}")
            self.record("TEST-06", "Secret & Session Persistence Across Backend Restarts", restart_session_ok, f"Restarted worker validated prior session/CSRF={restart_session_ok}")
            self.record("TEST-08", "Cross-Worker CSRF Validation Succeeds Seamlessly", cross_worker_csrf_ok, f"Worker1 token POST to Worker2 HTTP 200={cross_worker_csrf_ok}")
            self.record("TEST-09", "Rate-Limit Secret Consistency Across OS Workers", cross_worker_rl_ok, f"Shared 429 enforced across ports 8031/8032={cross_worker_rl_ok}")
            self.record("TEST-10", "Existing Rate-Limit Counter Preserved After Restart", restart_rl_ok, f"Post-restart HTTP 429 preserved={restart_rl_ok}")

            # 7. Authentication & CSRF signing + controlled rotation behavior (SECRET_KEY_PREVIOUS vs hard rotation)
            old_secret = secrets.token_urlsafe(48)
            old_csrf = generate_session_csrf_token("tok_rot_123", signing_key=old_secret)
            # Without SECRET_KEY_PREVIOUS: hard rotation rejects old-key CSRF token
            hard_rot_blocked = not verify_session_csrf_token("tok_rot_123", old_csrf, old_csrf)
            # With SECRET_KEY_PREVIOUS: graceful rotation accepts existing session's old CSRF token
            orig_prev = os.environ.get("SECRET_KEY_PREVIOUS")
            try:
                os.environ["SECRET_KEY_PREVIOUS"] = old_secret
                grace_rot_ok = verify_session_csrf_token("tok_rot_123", old_csrf, old_csrf)
            finally:
                if orig_prev is None:
                    os.environ.pop("SECRET_KEY_PREVIOUS", None)
                else:
                    os.environ["SECRET_KEY_PREVIOUS"] = orig_prev
            self.record(
                "TEST-07",
                "Authentication & CSRF Signing + Controlled Secret Rotation Safety",
                hard_rot_blocked and grace_rot_ok,
                f"hard_rotation_blocks_old={hard_rot_blocked}, graceful_SECRET_KEY_PREVIOUS_allows={grace_rot_ok}",
            )

            # 11-14. Administrative API key security (/api/auth/session-cleanup)
            # TEST-11: Unauth -> 401; Ordinary user -> 403
            r11_unauth = self.client.post("/api/auth/session-cleanup")
            u_tok = f"sec14_ord_{secrets.token_hex(8)}"
            self.disposable_tokens.append(u_tok)
            now_utc = datetime.now(timezone.utc)
            with engine.begin() as conn:
                conn.execute(
                    text("INSERT INTO user_sessions (token, user_id, created_at, expires_at, last_activity, last_activity_at, csrf_token) VALUES (:t, :u, :n, :e, :n, :n, :c)"),
                    {"t": u_tok, "u": uid, "n": now_utc.strftime("%Y-%m-%d %H:%M:%S"), "e": (now_utc + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"), "c": generate_session_csrf_token(u_tok)},
                )
            r11_user = self.client.post("/api/auth/session-cleanup", cookies={"session_token": u_tok})
            self.record(
                "TEST-11",
                "Unauthorized Administrative Endpoint Access Blocked (401/403)",
                r11_unauth.status_code == 401 and r11_user.status_code == 403,
                f"unauth={r11_unauth.status_code}, ordinary_user={r11_user.status_code}",
            )

            # TEST-12: Invalid & legacy default X-Admin-Key rejected
            r12_bad = self.client.post("/api/auth/session-cleanup", headers={"X-Admin-Key": "invalid_key_0000"})
            r12_old_default = self.client.post("/api/auth/session-cleanup", headers={"X-Admin-Key": "bizops_prod_admin_secret_key_2026"})
            self.record(
                "TEST-12",
                "Invalid & Legacy Default Administrative API Keys Rejected (403)",
                r12_bad.status_code == 403 and r12_old_default.status_code == 403,
                f"wrong_key={r12_bad.status_code}, legacy_default={r12_old_default.status_code}",
            )

            # TEST-13: Missing / empty / placeholder ADMIN_API_KEY disables endpoint fail-closed
            orig_adm = os.environ.get("ADMIN_API_KEY")
            try:
                os.environ["ADMIN_API_KEY"] = ""
                r13_empty = self.client.post("/api/auth/session-cleanup", headers={"X-Admin-Key": ""})
                os.environ["ADMIN_API_KEY"] = "bizops_prod_admin_secret_key_2026"
                r13_placeholder = self.client.post("/api/auth/session-cleanup", headers={"X-Admin-Key": "bizops_prod_admin_secret_key_2026"})
            finally:
                if orig_adm is None:
                    os.environ.pop("ADMIN_API_KEY", None)
                else:
                    os.environ["ADMIN_API_KEY"] = orig_adm
            self.record(
                "TEST-13",
                "Missing or Placeholder ADMIN_API_KEY Disables Maintenance Endpoint (503)",
                r13_empty.status_code == 503 and r13_placeholder.status_code == 503,
                f"empty_env={r13_empty.status_code}, placeholder_env={r13_placeholder.status_code}",
            )

            # TEST-14: Authorized maintenance access & CSRF check when cookie attached
            valid_adm = get_configured_admin_api_key()
            r14_cookie_no_csrf = self.client.post(
                "/api/auth/session-cleanup",
                headers={"X-Admin-Key": valid_adm},
                cookies={"session_token": u_tok},
            )
            r14_valid = self.client.post("/api/auth/session-cleanup", headers={"X-Admin-Key": valid_adm})
            self.record(
                "TEST-14",
                "Authorized Maintenance Access Works & Enforces CSRF if Cookie Present",
                r14_cookie_no_csrf.status_code == 403 and r14_valid.status_code == 200,
                f"cookie_without_csrf={r14_cookie_no_csrf.status_code}, authorized={r14_valid.status_code}",
            )

            # TEST-15: Secret redaction in logs and error responses + /health isolation
            fake_err = f"Connection failed to mysql+pymysql://admin:TopSecretDB99!@localhost:3306/db with {SECRET_KEY} and Bearer abcdefgh12345"
            red = sanitize_sensitive_text(fake_err)
            db_fail_res = test_database_connection("mysql+pymysql://baduser:VerySecretPw99@127.0.0.1:3399/nonexistent")
            health_txt = self.client.get("/health").text
            redaction_ok = (
                "TopSecretDB99!" not in red
                and SECRET_KEY not in red
                and "abcdefgh12345" not in red
                and "VerySecretPw99" not in str(db_fail_res)
                and SECRET_KEY not in health_txt
                and RATE_LIMIT_SALT not in health_txt
            )
            self.record(
                "TEST-15",
                "Secrets & Credentials Strictly Redacted in Logs, Errors & /health",
                redaction_ok,
                f"sanitized_no_secrets={redaction_ok}",
            )

            # TEST-16: Secret exclusion from frontend production bundles (dist/ & src/)
            dist_files = list((ROOT_DIR / "dist" / "assets").glob("*.js")) if (ROOT_DIR / "dist" / "assets").exists() else []
            bundle_clean = len(dist_files) > 0
            for df in dist_files:
                content = df.read_text(encoding="utf-8", errors="ignore")
                if any(s in content for s in (SECRET_KEY, RATE_LIMIT_SALT, valid_adm or "__none__", "ADMIN_API_KEY", "RATE_LIMIT_SALT", "DATABASE_URL", "SMTP_PASSWORD")):
                    bundle_clean = False
                    break
            self.record(
                "TEST-16",
                "Secrets Strictly Excluded From Built Frontend Bundle (dist/assets)",
                bundle_clean,
                f"js_bundles_scanned={len(dist_files)}, clean={bundle_clean}",
            )

            # TEST-17: Git tracking and .gitignore verification
            tracked = subprocess.check_output(["git", "ls-files"], cwd=str(ROOT_DIR), text=True).splitlines()
            ign = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=str(ROOT_DIR))
            ex_blob = (ROOT_DIR / ".env.example").read_text(encoding="utf-8")
            ex_clean = all(
                x not in ex_blob
                for x in ("bizops_prod_secret_key", "bizops_rate_limit_salt", SECRET_KEY, RATE_LIMIT_SALT)
            )
            self.record(
                "TEST-17",
                "Git Exclusion of .env & Placeholder-Only .env.example Verified",
                (".env" not in tracked) and (ign.returncode == 0) and ex_clean,
                f"env_tracked={'.env' in tracked}, gitignore_rc={ign.returncode}, env_example_safe={ex_clean}",
            )

            # TEST-18: Production startup rejection on key equality & missing DB config
            rc18a, _ = self._run_startup_probe(
                {"ENVIRONMENT": "production", "SECRET_KEY": SECRET_KEY, "RATE_LIMIT_SALT": SECRET_KEY}
            )
            rc18b, _ = self._run_startup_probe(
                {"ENVIRONMENT": "production", "SECRET_KEY": SECRET_KEY, "RATE_LIMIT_SALT": RATE_LIMIT_SALT, "USE_MYSQL": "true"},
                unset_vars=["DATABASE_URL", "MYSQL_URL", "MYSQL_DATABASE_URL"],
            )
            self.record(
                "TEST-18",
                "Production Startup Rejects Shared Key/Salt & Missing DB Config",
                rc18a != 0 and rc18b != 0,
                f"same_key_salt_exit={rc18a}, prod_mysql_no_url_exit={rc18b}",
            )

            # TEST-19: Local development compatibility (http://localhost:5173/)
            dev_ok = False
            dev_detail = ""
            try:
                with urllib.request.urlopen("http://127.0.0.1:5173/health", timeout=4) as r:
                    dev_data = json.loads(r.read().decode())
                    dev_ok = r.status == 200 and dev_data.get("status") == "healthy"
                    dev_detail = f"http_status={r.status}, db={dev_data.get('database')}"
            except Exception as e:
                dev_detail = sanitize_sensitive_text(str(e))
            self.record(
                "TEST-19",
                "Local Development Server Compatible & Healthy at http://localhost:5173/",
                dev_ok,
                dev_detail,
            )

        finally:
            self.cleanup()

        # TEST-20: Existing business & security data integrity after cleanup (zero excluded tables)
        post_baseline = capture_db_baseline(engine)
        intact, parity_diff = compare_db_baselines(
            self.pre_baseline,
            post_baseline,
            ignore_tables=(),
        )
        c_pre = self.pre_baseline["counts"]
        c_post = post_baseline["counts"]
        inv_sum = Decimal(post_baseline["financial"]["sum_amount_num"])
        paid_sum = Decimal(post_baseline["financial"]["paid_revenue"])

        self.record(
            "TEST-20",
            "Existing Business & Financial Data Integrity Intact (Zero Drift)",
            intact,
            (
                f"Users={c_post.get('users')}/{c_pre.get('users')}, Cust={c_post.get('customers')}/{c_pre.get('customers')}, "
                f"Prod={c_post.get('products')}/{c_pre.get('products')}, Inv={c_post.get('invoices')}/{c_pre.get('invoices')}, "
                f"Items={c_post.get('invoice_items')}/{c_pre.get('invoice_items')}, Emp={c_post.get('employees')}/{c_pre.get('employees')}, "
                f"Arch={c_post.get('legacy_orphans_archive')}/{c_pre.get('legacy_orphans_archive')}, "
                f"Act={c_post.get('business_activities')}/{c_pre.get('business_activities')}(drift={c_post.get('business_activities', 0) - self.baseline_act}), "
                f"Sum=₹{inv_sum:,.2f}, Paid=₹{paid_sum:,.2f}, Diff={parity_diff}"
            ),
        )

        passed = sum(1 for r in self.results.values() if r["status"] == "PASS")
        total = len(self.results)
        print("=" * 74)
        print(f" SEC-14 Verification Complete: {passed} / {total} Passed ({passed/total*100:.1f}%)")
        print("=" * 74)
        return passed == total


if __name__ == "__main__":
    ok = SEC14VerificationSuite().run_all()
    sys.exit(0 if ok else 1)
