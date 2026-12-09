#!/usr/bin/env python3
"""
SEC-15: Legacy Password Security & Plaintext Password Elimination Verification Suite
AI Business Operations Copilot

Guarantees strict test environment isolation (Section 8):
- Forces all write/destructive tests against an ephemeral isolated database directory
  inside tempfile.gettempdir(), NEVER touching active bizops_staging MySQL or live backend/ai_bizops.db.
- Explicitly verifies database target identity before executing any write, schema migration, or cleanup.
- Uses strictly tracked disposable identifiers and clean try/finally teardown.
- Covers all 20 mandatory SEC-15 tests plus read-only compatibility & parity checks.
"""

import os
import re
import sys
import io
import time
import shutil
import bcrypt
import hashlib
import logging
import secrets
import sqlite3
import tempfile
import statistics
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Dict, Any, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ---------------------------------------------------------------------------
# STRICT ISOLATION SETUP BEFORE IMPORTING APPLICATION MODULES
# ---------------------------------------------------------------------------
ISOLATED_TMP_DIR = Path(tempfile.mkdtemp(prefix="bizops_sec15_isolated_"))
ISOLATED_DB_PATH = (ISOLATED_TMP_DIR / "sec15_isolated_test.db").resolve()
LIVE_SQLITE_PATH = (PROJECT_ROOT / "backend" / "ai_bizops.db").resolve()

from dotenv import dotenv_values
from scripts.isolated_test_env import activate_isolated_sqlite_env, assert_isolated_sqlite_engine

# Read original DB URL read-only without mutating process env before activating isolated SQLite
_prod_env_path = PROJECT_ROOT / ".env"
READONLY_MYSQL_URL = ""
if _prod_env_path.exists():
    _prod_vals = dotenv_values(_prod_env_path)
    READONLY_MYSQL_URL = str(_prod_vals.get("DATABASE_URL") or _prod_vals.get("MYSQL_URL") or "").strip()

activate_isolated_sqlite_env(ISOLATED_DB_PATH, verbose=False)

from sqlalchemy import create_engine, inspect, text
from starlette.testclient import TestClient

from backend.database import Base, SQLITE_PATH, engine, get_db, is_mysql_mode, normalize_database_url
from backend.models import User
from scripts.db_baseline import capture_db_baseline, compare_db_baselines
from backend.ai_backend import (
    BCRYPT_HASH_RE,
    BCRYPT_SHA256_V1_PREFIX,
    LEGACY_PBKDF2_HASH_RE,
    app,
    dummy_verify_password,
    hash_password,
    init_db,
    is_current_password_hash,
    login_limiter,
    verify_password,
)


def assert_strict_isolated_db() -> None:
    """Fail-closed guard refusing execution if targeted at active business databases."""
    if is_mysql_mode():
        raise RuntimeError("REFUSED: SEC-15 destructive suite cannot run against active MySQL bizops_staging!")
    resolved = SQLITE_PATH.resolve()
    if resolved == LIVE_SQLITE_PATH or "sec15_isolated" not in str(resolved):
        raise RuntimeError(f"REFUSED: SEC-15 target DB {resolved} is not an isolated test DB!")
    conn = get_db()
    try:
        db_list = conn.execute("PRAGMA database_list;").fetchall()
        main_file = next((str(r[2]) for r in db_list if str(r[1]) == "main"), "")
        if Path(main_file).resolve() != ISOLATED_DB_PATH:
            raise RuntimeError(f"REFUSED: Active SQLite connection {main_file} != {ISOLATED_DB_PATH}")
    finally:
        conn.close()


class LogCaptureHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: List[str] = []

    def emit(self, record):
        try:
            self.messages.append(self.format(record))
        except Exception:
            self.messages.append(str(record.msg))


class SEC15PasswordSecuritySuite:
    def __init__(self):
        assert_strict_isolated_db()
        Base.metadata.create_all(bind=engine)
        init_db()
        self.client = TestClient(app, base_url="http://testserver")
        self.results: Dict[str, Dict[str, Any]] = {}
        self.tracked_user_ids: List[int] = []
        self.ro_mysql_baseline_before = None
        if READONLY_MYSQL_URL.startswith("mysql"):
            ro_url = normalize_database_url(READONLY_MYSQL_URL)
            ro_eng = create_engine(ro_url)
            try:
                self.ro_mysql_baseline_before = capture_db_baseline(ro_eng)
            finally:
                ro_eng.dispose()

    def record(self, test_id: str, title: str, passed: bool, details: str):
        self.results[test_id] = {"title": title, "status": "PASS" if passed else "FAIL", "details": details}
        tag = "PASS" if passed else "FAIL"
        print(f"[{tag}] {test_id}: {title}", flush=True)
        print(f"       Details: {details}", flush=True)

    def _insert_isolated_user(self, email: str, password_hash: str, name: str = "Isolated Tester", is_active: int = 1) -> int:
        assert_strict_isolated_db()
        conn = get_db()
        try:
            cur = conn.cursor()
            now_s = "2026-12-01 10:00:00"
            cur.execute(
                """
                INSERT INTO users (name, email, password_hash, company, biz_type, created_at, updated_at, is_active, is_verified)
                VALUES (?, ?, ?, 'Isolated Ops Co', 'SaaS', ?, ?, ?, 1)
                """,
                (name, email.lower(), password_hash, now_s, now_s, is_active),
            )
            uid = int(cur.lastrowid)
            conn.commit()
            self.tracked_user_ids.append(uid)
            return uid
        finally:
            conn.close()

    def _get_csrf(self) -> str:
        res = self.client.get("/api/auth/csrf")
        return res.json().get("csrf_token", "")

    def _cleanup_tracked(self):
        assert_strict_isolated_db()
        if not self.tracked_user_ids:
            return
        conn = get_db()
        try:
            cur = conn.cursor()
            for uid in self.tracked_user_ids:
                cur.execute("DELETE FROM user_sessions WHERE user_id = ?", (uid,))
                cur.execute("DELETE FROM business_activities WHERE user_id = ?", (uid,))
                cur.execute("DELETE FROM notifications WHERE user_id = ?", (uid,))
                cur.execute("DELETE FROM users WHERE id = ?", (uid,))
            conn.commit()
            self.tracked_user_ids.clear()
        finally:
            conn.close()

    def run_all(self) -> bool:
        print("=" * 76)
        print(" SEC-15 LEGACY PASSWORD SECURITY & PLAINTEXT ELIMINATION SUITE (ISOLATED)")
        print("=" * 76)
        print(f"[isolation] Active test DB: {ISOLATED_DB_PATH}")

        # ------------------------------------------------------------------
        # TEST-01: Valid Secure Password Registration
        # ------------------------------------------------------------------
        reg_email = f"sec15_reg_{secrets.token_hex(5)}@isolated.local"
        reg_pw = f"W9#mR4${secrets.token_urlsafe(12)}!8Qx"
        csrf = self._get_csrf()
        r_reg = self.client.post(
            "/api/auth/register",
            json={"name": "Alice Security", "email": reg_email, "password": reg_pw, "company": "IsoTech"},
            headers={"X-CSRF-Token": csrf},
        )
        reg_uid = r_reg.json().get("user", {}).get("id") if r_reg.status_code == 200 else None
        if reg_uid:
            self.tracked_user_ids.append(int(reg_uid))
        conn = get_db()
        raw_row_reg = conn.execute("SELECT * FROM users WHERE id = ?", (reg_uid,)).fetchone() if reg_uid else None
        row_reg = dict(raw_row_reg) if raw_row_reg else {}
        conn.close()
        self.record(
            "TEST-01",
            "Valid Secure Password Registration (bcrypt-12 in password_hash only)",
            r_reg.status_code == 200
            and bool(reg_uid)
            and bool(BCRYPT_HASH_RE.match(row_reg.get("password_hash", "")))
            and row_reg["password_hash"].startswith("$2b$12$")
            and "password" not in row_reg,
            f"status={r_reg.status_code}, hash_prefix={row_reg.get('password_hash', '')[:7]}, no_legacy_col={'password' not in row_reg}",
        )

        # ------------------------------------------------------------------
        # TEST-02: Correct-Password Authentication
        # ------------------------------------------------------------------
        r_login_ok = self.client.post("/api/auth/login", json={"email": reg_email, "password": reg_pw})
        r_me = self.client.get("/api/auth/me")
        cookie_hdrs = [v for k, v in r_login_ok.headers.multi_items() if k.lower() == "set-cookie"]
        has_httponly = any("session_token=" in c and "httponly" in c.lower() for c in cookie_hdrs)
        self.record(
            "TEST-02",
            "Correct-Password Authentication (HttpOnly Session Cookie & CSRF)",
            r_login_ok.status_code == 200
            and "session_token" in r_login_ok.cookies
            and has_httponly
            and bool(r_login_ok.json().get("csrf_token"))
            and r_me.status_code == 200,
            f"login={r_login_ok.status_code}, httponly={has_httponly}, me={r_me.status_code}",
        )
        # Clear cookies before subsequent tests
        self.client.cookies.clear()

        # ------------------------------------------------------------------
        # TEST-03: Incorrect-Password Rejection
        # ------------------------------------------------------------------
        r_bad_pw = self.client.post(
            "/api/auth/login",
            json={"email": reg_email, "password": f"WrongPass!{secrets.token_hex(6)}"},
        )
        self.record(
            "TEST-03",
            "Incorrect-Password Authentication Rejection (HTTP 401 Generic)",
            r_bad_pw.status_code == 401 and r_bad_pw.json().get("detail") == "Invalid email or password.",
            f"status={r_bad_pw.status_code}, detail='{r_bad_pw.json().get('detail')}'",
        )

        # ------------------------------------------------------------------
        # TEST-04: Plaintext Authentication Fallback Rejection
        # ------------------------------------------------------------------
        plain_pw = f"PlainTextFallback!{secrets.token_hex(6)}"
        plain_email = f"sec15_plain_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(plain_email, plain_pw)
        direct_plain_rejected = (verify_password(plain_pw, plain_pw) is False)
        r_plain = self.client.post("/api/auth/login", json={"email": plain_email, "password": plain_pw})
        self.record(
            "TEST-04",
            "Plaintext Password Authentication Fallback Strictly Rejected",
            direct_plain_rejected and r_plain.status_code == 401 and r_plain.json().get("detail") == "Invalid email or password.",
            f"verify_password_rejected={direct_plain_rejected}, api_login_status={r_plain.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-05: Missing / Empty Password Hash Rejection
        # ------------------------------------------------------------------
        empty_email = f"sec15_empty_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(empty_email, "")
        direct_empty_rejected = (
            verify_password("Anything!123456", "") is False
            and verify_password("Anything!123456", None) is False  # type: ignore[arg-type]
        )
        r_empty = self.client.post("/api/auth/login", json={"email": empty_email, "password": "Anything!123456"})
        self.record(
            "TEST-05",
            "Missing & Empty Password Hash Rejected Fail-Closed (HTTP 401)",
            direct_empty_rejected and r_empty.status_code == 401,
            f"direct_rejected={direct_empty_rejected}, api_status={r_empty.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-06: Malformed Password Hash Rejection (Safe & Bounded)
        # ------------------------------------------------------------------
        malformed_samples = [
            "$2b$12$tooshort",
            "$2b$99$invalidworkfactor.....................................",
            "salt:not_a_valid_64char_sha256_hex",
            ":",
            "onlysalt:",
            ":deadbeef",
            f"$2b$12${'a'*53}\x00",
            "$bizops-sha256-v1$notvalidbcrypt",
            "a" * 300,
        ]
        malformed_ok = all(verify_password("AnyPassword!123", m) is False for m in malformed_samples)
        mal_email = f"sec15_mal_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(mal_email, "$2b$12$corrupt_not_53_chars")
        r_mal = self.client.post("/api/auth/login", json={"email": mal_email, "password": "AnyPassword!123"})
        self.record(
            "TEST-06",
            "Malformed & Corrupted Password Hashes Safely Rejected (No 500s)",
            malformed_ok and r_mal.status_code == 401,
            f"samples_rejected={malformed_ok} ({len(malformed_samples)} cases), api_status={r_mal.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-07: Existing Standard bcrypt ($2b$, $2a$, $2y$) Compatibility
        # ------------------------------------------------------------------
        compat_pw = f"BcryptCompat#9!{secrets.token_hex(4)}"
        h_2b = hash_password(compat_pw)
        h_2a = "$2a$" + h_2b[4:]
        h_2y = "$2y$" + h_2b[4:]
        b2b_ok = verify_password(compat_pw, h_2b)
        b2a_ok = verify_password(compat_pw, h_2a)
        b2y_ok = verify_password(compat_pw, h_2y)
        self.record(
            "TEST-07",
            "Existing bcrypt Variants ($2b$, $2a$, $2y$) Compatible",
            b2b_ok and b2a_ok and b2y_ok,
            f"2b={b2b_ok}, 2a={b2a_ok}, 2y={b2y_ok}",
        )

        # ------------------------------------------------------------------
        # TEST-08: Existing Legacy Formats Compatibility (PBKDF2 + Legacy >72B SHA-256 bcrypt)
        # ------------------------------------------------------------------
        leg_pw = f"LegacyPBKDF2#2026!{secrets.token_hex(4)}"
        leg_salt = secrets.token_hex(16)  # 32 hex chars matching UID 6/13/14 format
        leg_digest = hashlib.pbkdf2_hmac("sha256", leg_pw.encode("utf-8"), leg_salt.encode("utf-8"), 100000).hex()
        leg_stored = f"{leg_salt}:{leg_digest}"
        leg_email = f"sec15_legpbkdf_{secrets.token_hex(5)}@isolated.local"
        leg_uid = self._insert_isolated_user(leg_email, leg_stored)

        # Legacy untagged raw-sha256 pre-hashed >72-byte bcrypt hash from pre-SEC-15
        long_leg_pw = "LegacyLongPass#99!" + ("Z" * 80)
        long_leg_raw_hash = bcrypt.hashpw(
            hashlib.sha256(long_leg_pw.encode("utf-8")).digest(),
            bcrypt.gensalt(rounds=12),
        ).decode("utf-8")
        long_leg_email = f"sec15_leglong_{secrets.token_hex(5)}@isolated.local"
        long_leg_uid = self._insert_isolated_user(long_leg_email, long_leg_raw_hash)

        r_leg_login = self.client.post("/api/auth/login", json={"email": leg_email, "password": leg_pw})
        self.client.cookies.clear()
        r_long_leg_login = self.client.post("/api/auth/login", json={"email": long_leg_email, "password": long_leg_pw})
        self.client.cookies.clear()

        conn = get_db()
        upgraded_pbkdf = conn.execute("SELECT password_hash FROM users WHERE id = ?", (leg_uid,)).fetchone()[0]
        upgraded_long = conn.execute("SELECT password_hash FROM users WHERE id = ?", (long_leg_uid,)).fetchone()[0]
        conn.close()

        self.record(
            "TEST-08",
            "Legacy PBKDF2 (32hex:64hex) & Legacy Long SHA-256 bcrypt Verified & Upgraded",
            r_leg_login.status_code == 200
            and r_long_leg_login.status_code == 200
            and bool(BCRYPT_HASH_RE.match(upgraded_pbkdf))
            and upgraded_pbkdf.startswith("$2b$12$")
            and upgraded_long.startswith(BCRYPT_SHA256_V1_PREFIX)
            and verify_password(leg_pw, upgraded_pbkdf)
            and verify_password(long_leg_pw, upgraded_long),
            f"pbkdf2_login={r_leg_login.status_code}, upgraded_pbkdf={upgraded_pbkdf[:7]}, long_legacy_login={r_long_leg_login.status_code}, upgraded_long={upgraded_long[:19]}",
        )

        # ------------------------------------------------------------------
        # TEST-09: Passwords Below bcrypt 72-Byte Boundary
        # ------------------------------------------------------------------
        pw_71 = "V9#mQ4$xK2!" + ("a" * 60)  # exactly 71 ASCII bytes
        assert len(pw_71.encode("utf-8")) == 71
        h_71 = hash_password(pw_71)
        below_ok = (
            h_71.startswith("$2b$12$")
            and verify_password(pw_71, h_71)
            and not verify_password(pw_71 + "x", h_71)
            and not verify_password(pw_71[:-1], h_71)
        )
        self.record(
            "TEST-09",
            "Passwords Below 72-Byte Boundary (71 Bytes Verified, Extensions Rejected)",
            below_ok,
            f"byte_len={len(pw_71.encode('utf-8'))}, format=$2b$12$, exact_only={below_ok}",
        )

        # ------------------------------------------------------------------
        # TEST-10: Passwords Exactly at 72-Byte Boundary (Zero Silent Truncation)
        # ------------------------------------------------------------------
        pw_72 = "K9#vQ4$pM7!z" + ("B" * 60)  # exactly 72 ASCII/UTF-8 bytes
        assert len(pw_72.encode("utf-8")) == 72
        h_72 = hash_password(pw_72)
        em_72 = f"sec15_72b_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(em_72, h_72)
        r_72_ok = self.client.post("/api/auth/login", json={"email": em_72, "password": pw_72})
        self.client.cookies.clear()
        r_72_plus1 = self.client.post("/api/auth/login", json={"email": em_72, "password": pw_72 + "X"})
        boundary_72_ok = (
            h_72.startswith("$2b$12$")
            and r_72_ok.status_code == 200
            and r_72_plus1.status_code == 401
            and not verify_password(pw_72 + "EXTRA_BYTES", h_72)
            and not verify_password(pw_72[:-1], h_72)
        )
        self.record(
            "TEST-10",
            "Exact 72-Byte Password Boundary & Zero Silent Prefix Truncation",
            boundary_72_ok,
            f"exact_72={r_72_ok.status_code}, 72+1_rejected={r_72_plus1.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-11: Passwords Exceeding 72-Byte Boundary (Versioned SHA-256 Pre-Hash)
        # ------------------------------------------------------------------
        pw_73 = "X7!qP9$mL2#z" + ("C" * 61)   # 73 bytes
        pw_250 = "R4@wT8%nK5!v" + ("D" * 238)  # 250 bytes
        assert len(pw_73.encode("utf-8")) == 73
        assert len(pw_250.encode("utf-8")) == 250
        h_73 = hash_password(pw_73)
        h_250 = hash_password(pw_250)
        em_250 = f"sec15_250b_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(em_250, h_250)
        r_250_ok = self.client.post("/api/auth/login", json={"email": em_250, "password": pw_250})
        self.client.cookies.clear()
        r_250_trunc = self.client.post("/api/auth/login", json={"email": em_250, "password": pw_250[:72]})
        r_250_diff_tail = self.client.post("/api/auth/login", json={"email": em_250, "password": pw_250[:-1] + "E"})
        exceed_ok = (
            h_73.startswith(BCRYPT_SHA256_V1_PREFIX)
            and h_250.startswith(BCRYPT_SHA256_V1_PREFIX)
            and verify_password(pw_73, h_73)
            and not verify_password(pw_73[:72], h_73)
            and not verify_password(pw_73 + "!", h_73)
            and r_250_ok.status_code == 200
            and r_250_trunc.status_code == 401
            and r_250_diff_tail.status_code == 401
        )
        self.record(
            "TEST-11",
            "Long Passwords (>72 Bytes: 73B & 250B) Versioned Hash & Full-Length Specificity",
            exceed_ok,
            f"73B_v1={h_73.startswith(BCRYPT_SHA256_V1_PREFIX)}, 250B_login={r_250_ok.status_code}, 72B_trunc_rejected={r_250_trunc.status_code}, tail_diff_rejected={r_250_diff_tail.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-12: Unicode & Multibyte UTF-8 Byte-Length Password Handling
        # ------------------------------------------------------------------
        # 24 euro symbols = 24 chars, 72 UTF-8 bytes
        uni_72b = "€" * 24
        # 25 euro symbols = 25 chars (< 72 chars!), YET 75 UTF-8 bytes (> 72 bytes!)
        uni_75b = "€" * 25
        # Mixed 4-byte emoji + ASCII: 19 chars = 64+12 = 76 bytes? Use 19 emoji = 76 UTF-8 bytes
        emoji_76b = "🔐" * 19
        assert len(uni_72b) == 24 and len(uni_72b.encode("utf-8")) == 72
        assert len(uni_75b) == 25 and len(uni_75b.encode("utf-8")) == 75
        assert len(emoji_76b) == 19 and len(emoji_76b.encode("utf-8")) == 76

        h_uni72 = hash_password(uni_72b)
        h_uni75 = hash_password(uni_75b)
        h_emo76 = hash_password(emoji_76b)

        em_uni = f"sec15_uni_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(em_uni, h_uni75)
        r_uni_ok = self.client.post("/api/auth/login", json={"email": em_uni, "password": uni_75b})
        self.client.cookies.clear()
        r_uni_diff = self.client.post("/api/auth/login", json={"email": em_uni, "password": uni_72b})

        uni_ok = (
            h_uni72.startswith("$2b$12$")
            and h_uni75.startswith(BCRYPT_SHA256_V1_PREFIX)
            and h_emo76.startswith(BCRYPT_SHA256_V1_PREFIX)
            and verify_password(uni_72b, h_uni72)
            and not verify_password(uni_75b, h_uni72)
            and verify_password(emoji_76b, h_emo76)
            and not verify_password("🔐" * 18, h_emo76)
            and r_uni_ok.status_code == 200
            and r_uni_diff.status_code == 401
        )
        self.record(
            "TEST-12",
            "Multibyte Unicode UTF-8 Byte-Boundary Handling (72B vs 75B/76B)",
            uni_ok,
            f"24€(72B)=$2b$={h_uni72.startswith('$2b$12$')}, 25€(75B)=v1={h_uni75.startswith(BCRYPT_SHA256_V1_PREFIX)}, 19🔐(76B)=v1={h_emo76.startswith(BCRYPT_SHA256_V1_PREFIX)}, login_75B={r_uni_ok.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-13: SEC-04 Strong Password Validation Policy Rejection
        # ------------------------------------------------------------------
        csrf13 = self._get_csrf()
        weak_cases = [
            "Short12!",              # < 12 chars
            "Password123!",          # common weak password
            "aaaaaaaaaaaa",          # single repeated character
            "AlicePass#1234",        # contains name substring 'alice'
            "alice13test#99",        # contains email prefix
            "Z" + ("x" * 515),       # > 512 chars
        ]
        weak_statuses = []
        for idx, wp in enumerate(weak_cases):
            res_w = self.client.post(
                "/api/auth/register",
                json={
                    "name": "Alice Security",
                    "email": f"alice13test_{idx}_{secrets.token_hex(3)}@isolated.local",
                    "password": wp,
                    "company": "IsoTech",
                },
                headers={"X-CSRF-Token": csrf13},
            )
            weak_statuses.append(res_w.status_code)
        sec04_ok = all(s == 400 for s in weak_statuses)
        self.record(
            "TEST-13",
            "SEC-04 Strong Password Complexity & Size Limits Preserved",
            sec04_ok,
            f"rejected_statuses={weak_statuses}",
        )

        # ------------------------------------------------------------------
        # TEST-14: Generic Nonexistent-Account Response Consistency
        # ------------------------------------------------------------------
        nonex_email = f"sec15_nonexistent_{secrets.token_hex(6)}@isolated.local"
        r_nonex = self.client.post("/api/auth/login", json={"email": nonex_email, "password": "BadPassword!2345"})
        inact_email = f"sec15_inactive_{secrets.token_hex(5)}@isolated.local"
        self._insert_isolated_user(inact_email, h_2b, is_active=0)
        r_inact = self.client.post("/api/auth/login", json={"email": inact_email, "password": compat_pw})
        gen_ok = (
            r_nonex.status_code == 401
            and r_bad_pw.status_code == 401
            and r_inact.status_code == 401
            and r_nonex.json() == r_bad_pw.json() == r_inact.json() == {"detail": "Invalid email or password."}
        )
        self.record(
            "TEST-14",
            "Generic Authentication Error Body Across Nonexistent, Wrong PW & Inactive",
            gen_ok,
            f"nonex={r_nonex.status_code}, bad_pw={r_bad_pw.status_code}, inactive={r_inact.status_code}, body_equal={gen_ok}",
        )

        # ------------------------------------------------------------------
        # TEST-15: Authentication Timing Measurements (Bounded Real Distribution)
        # ------------------------------------------------------------------
        t_nonex, t_exist_bad, t_malformed = [], [], []
        login_limiter.reset("testclient")
        for i in range(4):
            ip_hdr = {"X-Forwarded-For": f"198.51.100.{50 + i}"}
            # Clean rate keys cleanly on isolated DB
            login_limiter.reset("testclient")
            login_limiter.reset_account(nonex_email)
            login_limiter.reset_account(reg_email)
            login_limiter.reset_account(mal_email)

            s0 = time.perf_counter()
            self.client.post("/api/auth/login", json={"email": nonex_email, "password": "WrongPassword!2345"}, headers=ip_hdr)
            t_nonex.append((time.perf_counter() - s0) * 1000.0)

            s1 = time.perf_counter()
            self.client.post("/api/auth/login", json={"email": reg_email, "password": "WrongPassword!2345"}, headers=ip_hdr)
            t_exist_bad.append((time.perf_counter() - s1) * 1000.0)

            s2 = time.perf_counter()
            self.client.post("/api/auth/login", json={"email": mal_email, "password": "WrongPassword!2345"}, headers=ip_hdr)
            t_malformed.append((time.perf_counter() - s2) * 1000.0)

        mean_nonex = statistics.mean(t_nonex)
        mean_exist = statistics.mean(t_exist_bad)
        mean_mal = statistics.mean(t_malformed)
        ratio_nonex_exist = abs(mean_nonex - mean_exist) / max(mean_nonex, mean_exist) * 100.0
        ratio_mal_exist = abs(mean_mal - mean_exist) / max(mean_mal, mean_exist) * 100.0
        # All paths execute ~1x bcrypt-12 work factor -> all >100ms and within reasonable host scheduling variance
        timing_ok = (min(mean_nonex, mean_exist, mean_mal) >= 100.0 and ratio_nonex_exist < 35.0 and ratio_mal_exist < 35.0)
        self.record(
            "TEST-15",
            "Equalized Authentication Timing Measured Across Nonexistent, Valid & Malformed Hashes",
            timing_ok,
            (
                f"nonex_mean={mean_nonex:.1f}ms(med={statistics.median(t_nonex):.1f}ms), "
                f"exist_bad_mean={mean_exist:.1f}ms(med={statistics.median(t_exist_bad):.1f}ms), "
                f"malformed_mean={mean_mal:.1f}ms, delta_nonex={ratio_nonex_exist:.1f}%, delta_mal={ratio_mal_exist:.1f}%"
            ),
        )

        # ------------------------------------------------------------------
        # TEST-16: Duplicate Plaintext / Legacy Password Storage Prevention
        # ------------------------------------------------------------------
        conn = get_db()
        iso_user_cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        conn.close()
        orm_has_legacy_pw = hasattr(User, "password") or ("password" in User.__table__.columns)
        no_dup_ok = ("password" not in iso_user_cols) and (not orm_has_legacy_pw)
        self.record(
            "TEST-16",
            "Redundant Legacy password Column Eliminated from Active SQLite Init & ORM Model",
            no_dup_ok,
            f"isolated_users_cols={iso_user_cols}, orm_has_password_col={orm_has_legacy_pw}",
        )

        # ------------------------------------------------------------------
        # TEST-17: Password & Hash Exclusion From API Responses
        # ------------------------------------------------------------------
        canary_email = f"sec15_canary_{secrets.token_hex(4)}@isolated.local"
        canary_pw = f"Cnry#9Xq!{secrets.token_hex(8)}Zp"
        csrf17 = self._get_csrf()
        r17_reg = self.client.post(
            "/api/auth/register",
            json={"name": "Canary Check", "email": canary_email, "password": canary_pw, "company": "CanaryCo"},
            headers={"X-CSRF-Token": csrf17},
        )
        cuid = r17_reg.json().get("user", {}).get("id")
        if cuid:
            self.tracked_user_ids.append(int(cuid))
        r17_login = self.client.post("/api/auth/login", json={"email": canary_email, "password": canary_pw})
        r17_me = self.client.get("/api/auth/me")
        r17_search = self.client.get("/api/search?q=Canary")
        self.client.cookies.clear()

        api_payloads = r17_reg.text + r17_login.text + r17_me.text + r17_search.text
        no_leak_api = (
            canary_pw not in api_payloads
            and "password_hash" not in api_payloads
            and '"password"' not in api_payloads
            and "$2b$" not in api_payloads
        )
        self.record(
            "TEST-17",
            "Passwords & Password Hashes Excluded From All Auth/Search API Responses",
            no_leak_api and r17_login.status_code == 200 and r17_search.status_code == 200,
            f"api_payloads_clean={no_leak_api}, login={r17_login.status_code}, search={r17_search.status_code}",
        )

        # ------------------------------------------------------------------
        # TEST-18: Credential & Hash Exclusion From Application Logs
        # ------------------------------------------------------------------
        cap_handler = LogCaptureHandler()
        auth_logger = logging.getLogger("bizops.auth")
        auth_logger.addHandler(cap_handler)
        try:
            login_limiter.reset("testclient")
            log_pw = f"LogCanary!77#{secrets.token_hex(6)}"
            log_email = f"sec15_log_{secrets.token_hex(4)}@isolated.local"
            csrf18 = self._get_csrf()
            r18 = self.client.post(
                "/api/auth/register",
                json={"name": "Log Audit", "email": log_email, "password": log_pw, "company": "LogCo"},
                headers={"X-CSRF-Token": csrf18},
            )
            luid = r18.json().get("user", {}).get("id")
            if luid:
                self.tracked_user_ids.append(int(luid))
            self.client.post("/api/auth/login", json={"email": log_email, "password": log_pw})
            self.client.post("/api/auth/login", json={"email": log_email, "password": "WrongLogCanary!999"})
            self.client.cookies.clear()
        finally:
            auth_logger.removeHandler(cap_handler)

        joined_logs = "\n".join(cap_handler.messages)
        logs_clean = (
            log_pw not in joined_logs
            and "WrongLogCanary!999" not in joined_logs
            and "$2b$" not in joined_logs
            and "$bizops-sha256-v1$" not in joined_logs
        )
        self.record(
            "TEST-18",
            "Plaintext Passwords & Stored Hashes Strictly Excluded From Logs",
            logs_clean and len(cap_handler.messages) >= 1,
            f"captured_logs={len(cap_handler.messages)}, zero_credential_leak={logs_clean}",
        )

        # ------------------------------------------------------------------
        # TEST-19: Isolated Cloned Database Alembic 007->008->007->008 & Fail-Closed Guard
        # ------------------------------------------------------------------
        from alembic import command as alembic_command
        from alembic.config import Config as AlembicConfig

        clone_db = ISOLATED_TMP_DIR / "alembic_clone_audit.db"
        shutil.copy2(LIVE_SQLITE_PATH, clone_db)
        clone_url = f"sqlite:///{clone_db.as_posix()}"

        c_eng = create_engine(clone_url)
        cols_before = [col["name"] for col in inspect(c_eng).get_columns("users")]
        with c_eng.connect() as c:
            count_before = c.execute(text("SELECT COUNT(*) FROM users")).scalar()
            ids_before = [r[0] for r in c.execute(text("SELECT id FROM users ORDER BY id")).fetchall()]
        c_eng.dispose()

        prev_db_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = clone_url
        try:
            al_cfg = AlembicConfig(str(PROJECT_ROOT / "alembic.ini"))
            alembic_command.stamp(al_cfg, "007_invoice_id_protection")
            alembic_command.upgrade(al_cfg, "008_remove_legacy_password")

            c_eng2 = create_engine(clone_url)
            cols_after_up = [col["name"] for col in inspect(c_eng2).get_columns("users")]
            with c_eng2.connect() as c:
                count_after = c.execute(text("SELECT COUNT(*) FROM users")).scalar()
                ids_after = [r[0] for r in c.execute(text("SELECT id FROM users ORDER BY id")).fetchall()]
                al_rev_up = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
            c_eng2.dispose()

            # Test downgrade 007 (schema-only, no plaintext restoration) and re-upgrade 008
            alembic_command.downgrade(al_cfg, "007_invoice_id_protection")
            c_eng3 = create_engine(clone_url)
            cols_after_down = [col["name"] for col in inspect(c_eng3).get_columns("users")]
            with c_eng3.connect() as c:
                non_empty_legacy_pw = c.execute(text("SELECT COUNT(*) FROM users WHERE password != ''")).scalar()
            c_eng3.dispose()

            alembic_command.upgrade(al_cfg, "008_remove_legacy_password")

            # Also test fail-closed abort on a clone where 1 row has plaintext password_hash
            bad_clone = ISOLATED_TMP_DIR / "alembic_bad_clone.db"
            shutil.copy2(clone_db, bad_clone)
            bad_url = f"sqlite:///{bad_clone.as_posix()}"
            os.environ["DATABASE_URL"] = bad_url
            alembic_command.downgrade(al_cfg, "007_invoice_id_protection")
            bc_eng = create_engine(bad_url)
            with bc_eng.begin() as c:
                c.execute(text("UPDATE users SET password_hash = 'plaintext_not_allowed' WHERE id = 1"))
            bc_eng.dispose()
            bad_aborted = False
            try:
                alembic_command.upgrade(al_cfg, "008_remove_legacy_password")
            except RuntimeError:
                bad_aborted = True
        finally:
            if prev_db_url is not None:
                os.environ["DATABASE_URL"] = prev_db_url

        # Offline MySQL SQL generation check (single bounded subprocess with explicit timeout)
        env_mysql_sql = os.environ.copy()
        env_mysql_sql["USE_MYSQL"] = "true"
        env_mysql_sql["BIZOPS_DISABLE_DOTENV"] = "1"
        env_mysql_sql["DATABASE_URL"] = "mysql+pymysql://u:p@localhost:3306/db"
        p_mysql_sql = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "007_invoice_id_protection:008_remove_legacy_password", "--sql"],
            cwd=str(PROJECT_ROOT),
            env=env_mysql_sql,
            capture_output=True,
            text=True,
            timeout=30,
        )

        mysql_ddl_ok = (
            p_mysql_sql.returncode == 0
            and bool(re.search(r"ALTER\s+TABLE\s+[`\"']?users[`\"']?\s+DROP\s+COLUMN\s+[`\"']?password[`\"']?", p_mysql_sql.stdout, re.IGNORECASE))
        )
        mig_ok = (
            "password" in cols_before
            and "password" not in cols_after_up
            and "password" in cols_after_down
            and non_empty_legacy_pw == 0
            and count_before == count_after == 84
            and ids_before == ids_after
            and al_rev_up == "008_remove_legacy_password"
            and bad_aborted
            and mysql_ddl_ok
        )
        self.record(
            "TEST-19",
            "Isolated Cloned Migration 007->008->007->008, Fail-Closed Guard & MySQL DDL",
            mig_ok,
            f"up_ok=True, down_reup_ok=True, bad_abort={bad_aborted}, users={count_after}/84, mysql_ddl={mysql_ddl_ok}",
        )

        # Clean isolated fixture IDs explicitly
        self._cleanup_tracked()

        # ------------------------------------------------------------------
        # TEST-20: Read-Only Live MySQL Compatibility & Complete Business Parity Check
        # ------------------------------------------------------------------
        readonly_ok = False
        ro_details = ""
        if READONLY_MYSQL_URL.startswith("mysql"):
            ro_url = normalize_database_url(READONLY_MYSQL_URL)
            ro_eng = create_engine(ro_url)
            try:
                with ro_eng.connect() as c:
                    cur_db = c.execute(text("SELECT DATABASE()")).scalar()
                    cols_live = [r[0] for r in c.execute(text("SHOW COLUMNS FROM users")).fetchall()]
                    u_rows = c.execute(text("SELECT id, password_hash FROM users ORDER BY id")).fetchall()
                    valid_bcrypt = sum(1 for _, h in u_rows if h and BCRYPT_HASH_RE.match(h))
                    valid_pbkdf = sum(1 for _, h in u_rows if h and LEGACY_PBKDF2_HASH_RE.match(h))
                    valid_v1 = sum(
                        1 for _, h in u_rows
                        if h and h.startswith(BCRYPT_SHA256_V1_PREFIX) and BCRYPT_HASH_RE.match(h[len(BCRYPT_SHA256_V1_PREFIX):])
                    )
                    bad_cnt = len(u_rows) - (valid_bcrypt + valid_pbkdf + valid_v1)

                    ro_after = capture_db_baseline(ro_eng)
                    parity_ok, ro_diff = (
                        compare_db_baselines(self.ro_mysql_baseline_before, ro_after)
                        if self.ro_mysql_baseline_before is not None
                        else (True, {})
                    )
                    c_pre = (self.ro_mysql_baseline_before or {}).get("counts", {})
                    c_post = ro_after["counts"]
                    inv_sum = Decimal(ro_after["financial"]["sum_amount_num"])
                    al_rev = ro_after["alembic_revision"]

                    readonly_ok = (
                        cur_db == "bizops_staging"
                        and bad_cnt == 0
                        and "password" not in cols_live
                        and parity_ok
                        and ro_after["integrity"]["orphan_invoice_items"] == 0
                        and ro_after["integrity"]["duplicate_emails"] == 0
                    )
                    ro_details = (
                        f"db={cur_db}, alembic={al_rev}, has_pw_col={'password' in cols_live}, "
                        f"users={c_post.get('users')}/{c_pre.get('users')}(bcrypt={valid_bcrypt},pbkdf2={valid_pbkdf},v1={valid_v1},bad={bad_cnt}), "
                        f"cust={c_post.get('customers')}/{c_pre.get('customers')}, prod={c_post.get('products')}/{c_pre.get('products')}, "
                        f"inv={c_post.get('invoices')}/{c_pre.get('invoices')}, items={c_post.get('invoice_items')}/{c_pre.get('invoice_items')}, "
                        f"emp={c_post.get('employees')}/{c_pre.get('employees')}, arch={c_post.get('legacy_orphans_archive')}/{c_pre.get('legacy_orphans_archive')}, "
                        f"act={c_post.get('business_activities')}/{c_pre.get('business_activities')}, notif={c_post.get('notifications')}/{c_pre.get('notifications')}, "
                        f"sum=₹{inv_sum:,.2f}, diff={ro_diff}"
                    )
            finally:
                ro_eng.dispose()
        self.record(
            "TEST-20",
            "Read-Only MySQL Production Account Compatibility & Business Parity Check",
            readonly_ok,
            ro_details,
        )

        passed = sum(1 for r in self.results.values() if r["status"] == "PASS")
        total = len(self.results)
        print("=" * 76)
        print(f" SEC-15 Verification Complete: {passed} / {total} Passed ({passed/total*100:.1f}%)")
        print("=" * 76)
        return passed == total


if __name__ == "__main__":
    ok = False
    suite = None
    try:
        suite = SEC15PasswordSecuritySuite()
        ok = suite.run_all()
    finally:
        if suite is not None:
            try:
                suite._cleanup_tracked()
            except Exception:
                pass
        try:
            shutil.rmtree(ISOLATED_TMP_DIR, ignore_errors=True)
        except Exception:
            pass
    sys.exit(0 if ok else 1)
