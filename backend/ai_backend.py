import os
import time
import uuid
import asyncio
from pathlib import Path
import sys
import math
import random
import sqlite3
import csv
import io
import json
import hashlib
import hmac
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional, List, Dict, Any

import re
import bcrypt
import joblib
import pandas as pd
# Load centralized security config & .env cleanly first
import backend.security_config  # noqa: F401

import math
import threading
from fastapi import FastAPI, HTTPException, Query, Header, Depends, Request, Response
from fastapi.responses import JSONResponse, FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, validator
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import (
    accuracy_score, mean_absolute_error, mean_squared_error, r2_score,
    precision_score, recall_score, f1_score, roc_auc_score
)
from sklearn.model_selection import train_test_split
import pymupdf
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("bizops.auth")


# ============================================================
# SECURITY & ENVIRONMENT CONFIGURATION (SEC-14 HARDENED)
# ============================================================

from backend.security_config import (
    validate_all_required_secrets,
    validate_production_configuration,
    get_previous_secret_keys,
    get_configured_admin_api_key,
    sanitize_sensitive_text,
)

validate_production_configuration()
SECRET_KEY, RATE_LIMIT_SALT = validate_all_required_secrets()
ADMIN_API_KEY = get_configured_admin_api_key()
ENVIRONMENT = os.environ.get("ENVIRONMENT", "development").strip().lower()
IS_PRODUCTION = ENVIRONMENT == "production"

def is_session_cookie_secure(request: Optional[Request] = None) -> bool:
    sec_env = os.environ.get("SESSION_COOKIE_SECURE", "").strip().lower()
    if sec_env in ("false", "0", "no"):
        return False
    if sec_env in ("true", "1", "yes"):
        return True
    env = os.environ.get("ENVIRONMENT", "development").strip().lower()
    if env == "production":
        if request is not None:
            return is_request_https(request)
        return True
    return False

class _SessionCookieSecureProxy:
    def __bool__(self):
        return is_session_cookie_secure()
    def __repr__(self):
        return str(is_session_cookie_secure())

SESSION_COOKIE_SECURE = _SessionCookieSecureProxy()

# ============================================================
# SESSION TIMEOUT & INACTIVITY POLICIES (SEC-11)
# ============================================================
SESSION_IDLE_TIMEOUT_SECONDS = int(os.environ.get("SESSION_IDLE_TIMEOUT_SECONDS", "1800"))       # 30 mins
SESSION_ABSOLUTE_TIMEOUT_SECONDS = int(os.environ.get("SESSION_ABSOLUTE_TIMEOUT_SECONDS", "604800")) # 7 days
SESSION_WARNING_SECONDS = int(os.environ.get("SESSION_WARNING_SECONDS", "120"))                 # 2 mins
SESSION_TOUCH_INTERVAL_SECONDS = int(os.environ.get("SESSION_TOUCH_INTERVAL_SECONDS", "60"))    # Throttle DB writes

DEV_DEFAULT_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000"
]

def get_allowed_origins() -> List[str]:
    """
    Get allowed CORS origins based on environment (SEC-10).
    - In Development: only explicitly required local origins are permitted.
    - In Production: requires explicit CORS_ALLOWED_ORIGINS or ALLOWED_ORIGINS allowlist.
      Wildcard '*' is forbidden with credentialed requests in production.
      'null' origin is forbidden.
      Localhost origins are NOT automatically trusted in production.
      If unconfigured or empty in production, returns [] (fail safe / reject all cross-origin).
    """
    env = os.environ.get("ENVIRONMENT", "development").strip().lower()
    is_prod = env == "production"
    env_origins_str = os.environ.get("CORS_ALLOWED_ORIGINS", os.environ.get("ALLOWED_ORIGINS", "")).strip()

    if is_prod:
        if not env_origins_str:
            return []
        origins = []
        for o in env_origins_str.split(","):
            cleaned = o.strip()
            if not cleaned or cleaned == "*" or cleaned.lower() == "null":
                continue
            origins.append(cleaned)
        return origins
    else:
        if env_origins_str:
            custom_dev = [
                o.strip() for o in env_origins_str.split(",")
                if o.strip() and o.strip() != "*" and o.strip().lower() != "null"
            ]
            if custom_dev:
                return custom_dev
        return list(DEV_DEFAULT_ORIGINS)

ALLOWED_ORIGINS = get_allowed_origins()


# ============================================================
# PROJECT PATHS & DATABASE SETUP
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

PROJECT_ROOT = BASE_DIR.parent
DIST_DIR = PROJECT_ROOT / "dist"
DIST_ASSETS_DIR = DIST_DIR / "assets"
DIST_INDEX_FILE = DIST_DIR / "index.html"

MODEL_DIR = BASE_DIR / "models"
MODEL_DIR.mkdir(exist_ok=True)

CHURN_MODEL = MODEL_DIR / "churn_model.pkl"
SALES_MODEL = MODEL_DIR / "sales_model.pkl"
INVENTORY_MODEL = MODEL_DIR / "inventory_model.pkl"

DB_PATH = Path(os.environ.get("DB_PATH", str(BASE_DIR / "ai_bizops.db")))

# Import database abstraction layer supporting MySQL with SQLite fallback
from backend.database import get_db, is_mysql_mode, get_safe_db_info


def init_db():
    if is_mysql_mode():
        logger.info("Running in MySQL mode. Schema, migrations, and DDL managed by Alembic.")
        try:
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute("SELECT 1;")
            conn.close()
        except Exception as e:
            logger.warning("MySQL connection check during init_db: %s", sanitize_sensitive_text(str(e)))
        return

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
    except Exception as e:
        logger.warning("Could not set WAL or synchronous pragmas during init_db: %s", e)

    # Customers Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        company TEXT NOT NULL,
        status TEXT NOT NULL,
        ltv TEXT NOT NULL,
        total_spend REAL DEFAULT 0.0,
        orders INTEGER DEFAULT 0,
        joined TEXT NOT NULL,
        churn INTEGER DEFAULT 0,
        days_since_last_purchase INTEGER DEFAULT 30,
        support_tickets INTEGER DEFAULT 0,
        complaints INTEGER DEFAULT 0,
        average_order_value REAL DEFAULT 0.0
    )
    """)

    # Employees Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS employees (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        role TEXT NOT NULL,
        dept TEXT NOT NULL,
        salary TEXT NOT NULL,
        status TEXT NOT NULL,
        attendance INTEGER DEFAULT 95,
        performance INTEGER DEFAULT 90,
        joined TEXT NOT NULL
    )
    """)

    # Products Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        sku TEXT NOT NULL,
        category TEXT NOT NULL,
        stock INTEGER NOT NULL,
        reorder INTEGER NOT NULL,
        price TEXT NOT NULL,
        price_num REAL DEFAULT 0.0,
        status TEXT NOT NULL,
        trend TEXT NOT NULL,
        avg_daily_demand REAL DEFAULT 1.0,
        trend_factor REAL DEFAULT 0.0,
        promotion_factor REAL DEFAULT 0.0
    )
    """)

    # Invoices Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS invoices (
        id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        customer_id INTEGER,
        invoice_number TEXT,
        idempotency_key TEXT,
        idempotency_payload_hash TEXT,
        client TEXT NOT NULL,
        amount TEXT NOT NULL,
        amount_num REAL DEFAULT 0.0,
        due TEXT NOT NULL,
        issued TEXT NOT NULL,
        status TEXT NOT NULL,
        items TEXT DEFAULT '',
        subtotal REAL DEFAULT 0.0,
        tax REAL DEFAULT 0.0,
        discount REAL DEFAULT 0.0,
        total REAL DEFAULT 0.0,
        created_at TEXT,
        FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE RESTRICT
    )
    """)

    # Invoice Sequences Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS invoice_sequences (
        user_id INTEGER PRIMARY KEY,
        last_number INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT
    )
    """)

    # Invoice Line Items Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS invoice_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        invoice_id TEXT NOT NULL,
        product_id INTEGER NOT NULL,
        product_name TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        line_total REAL NOT NULL,
        FOREIGN KEY(invoice_id) REFERENCES invoices(id) ON DELETE CASCADE,
        FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE RESTRICT
    )
    """)

    # Profit Products Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS profit_products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        buy REAL NOT NULL,
        sell REAL NOT NULL,
        qty INTEGER NOT NULL
    )
    """)

    # Business Activities Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS business_activities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        icon TEXT DEFAULT 'Activity',
        text TEXT NOT NULL,
        category TEXT DEFAULT 'general',
        color TEXT DEFAULT 'text-indigo-500',
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """)

    # Notifications Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        type TEXT NOT NULL,
        title TEXT NOT NULL,
        desc TEXT NOT NULL,
        read INTEGER DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """)

    # Expenses Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        category TEXT NOT NULL,
        amount REAL NOT NULL,
        description TEXT,
        date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """)

    # Verify explicit user_id ownership column exists on all tenant tables (no default user_id=1 assignment)
    for tbl in ["customers", "employees", "products", "invoices", "invoice_items", "profit_products"]:
        cursor.execute(f"PRAGMA table_info({tbl})")
        t_cols = [r[1] for r in cursor.fetchall()]
        if "user_id" not in t_cols and len(t_cols) > 0:
            raise RuntimeError(f"Table '{tbl}' is missing required multi-tenant 'user_id' column.")

    # Migration for invoices columns if DB already exists
    cursor.execute("PRAGMA table_info(invoices)")
    inv_cols = [row[1] for row in cursor.fetchall()]
    if "subtotal" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN subtotal REAL DEFAULT 0.0")
    if "tax" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN tax REAL DEFAULT 0.0")
    if "discount" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN discount REAL DEFAULT 0.0")
    if "total" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN total REAL DEFAULT 0.0")
    if "customer_id" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN customer_id INTEGER")
    if "invoice_number" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN invoice_number TEXT")
        cursor.execute("UPDATE invoices SET invoice_number = id WHERE invoice_number IS NULL")
    if "idempotency_key" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN idempotency_key TEXT")
    if "idempotency_payload_hash" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN idempotency_payload_hash TEXT")
    if "created_at" not in inv_cols:
        cursor.execute("ALTER TABLE invoices ADD COLUMN created_at TEXT")

    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_invoices_user_number ON invoices(user_id, invoice_number)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_invoices_user_idempotency ON invoices(user_id, idempotency_key)")
    try:
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_products_user_sku ON products(user_id, LOWER(sku))")
    except Exception:
        pass

    # Rate Limits Table (SQLite schema parity with Alembic 004/005)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS rate_limits (
        rate_key TEXT PRIMARY KEY,
        attempts INTEGER NOT NULL DEFAULT 1,
        first_attempt_at TEXT NOT NULL,
        last_attempt_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS ix_rate_limits_expires_at ON rate_limits(expires_at)")

    # Concurrency Leases Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS concurrency_leases (
        lease_id TEXT PRIMARY KEY,
        resource_type TEXT NOT NULL,
        user_id INTEGER NOT NULL DEFAULT 0,
        worker_pid INTEGER NOT NULL DEFAULT 0,
        worker_host TEXT NOT NULL DEFAULT 'localhost',
        acquired_at TIMESTAMP NOT NULL,
        expires_at TIMESTAMP NOT NULL,
        created_at TIMESTAMP NOT NULL
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_conc_res_user ON concurrency_leases(resource_type, user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_conc_expires ON concurrency_leases(expires_at)")

    # Create indexes for multi-tenant isolation performance
    indexes = [
        ("idx_customers_user_id", "customers(user_id)"),
        ("idx_employees_user_id", "employees(user_id)"),
        ("idx_products_user_id", "products(user_id)"),
        ("idx_invoices_user_id", "invoices(user_id)"),
        ("idx_invoice_items_user_id", "invoice_items(user_id)"),
        ("idx_profit_user_id", "profit_products(user_id)"),
        ("idx_activities_user_id", "business_activities(user_id)"),
        ("idx_notifications_user_id", "notifications(user_id)"),
        ("idx_expenses_user_id", "expenses(user_id)")
    ]
    for idx_name, idx_target in indexes:
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {idx_target}")

    # Users Table for Auth & Session Persistence
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        company TEXT DEFAULT '',
        biz_type TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT '',
        is_active INTEGER DEFAULT 1,
        is_verified INTEGER DEFAULT 1
    )
    """)

    # Migration for users table columns if existing DB had different schema
    cursor.execute("PRAGMA table_info(users)")
    user_cols = [row[1] for row in cursor.fetchall()]
    if "password_hash" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN password_hash TEXT DEFAULT ''")
    if "company" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN company TEXT DEFAULT ''")
    if "biz_type" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN biz_type TEXT DEFAULT ''")
    if "created_at" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN created_at TEXT DEFAULT ''")
    if "updated_at" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN updated_at TEXT DEFAULT ''")
    if "is_active" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1")
    if "is_verified" not in user_cols and len(user_cols) > 0:
        cursor.execute("ALTER TABLE users ADD COLUMN is_verified INTEGER DEFAULT 1")

    # Drop obsolete pending_registrations table (OTP verification removed)
    try:
        cursor.execute("DROP TABLE IF EXISTS pending_registrations")
    except Exception:
        pass

    # User Sessions Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        last_activity TEXT NOT NULL DEFAULT '',
        last_activity_at TEXT NOT NULL DEFAULT '',
        revoked_at TEXT DEFAULT NULL,
        csrf_token TEXT DEFAULT '',
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("PRAGMA table_info(user_sessions)")
    sess_cols = [row[1] for row in cursor.fetchall()]
    if "last_activity" not in sess_cols and len(sess_cols) > 0:
        cursor.execute("ALTER TABLE user_sessions ADD COLUMN last_activity TEXT DEFAULT ''")
    if "last_activity_at" not in sess_cols and len(sess_cols) > 0:
        cursor.execute("ALTER TABLE user_sessions ADD COLUMN last_activity_at TEXT DEFAULT ''")
        cursor.execute("UPDATE user_sessions SET last_activity_at = COALESCE(last_activity, created_at)")
    if "revoked_at" not in sess_cols and len(sess_cols) > 0:
        cursor.execute("ALTER TABLE user_sessions ADD COLUMN revoked_at TEXT DEFAULT NULL")
    if "csrf_token" not in sess_cols and len(sess_cols) > 0:
        cursor.execute("ALTER TABLE user_sessions ADD COLUMN csrf_token TEXT DEFAULT ''")

    # Ensure indexes on user_sessions for fast lookup, expiration checks & pruning
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_expires_at ON user_sessions(expires_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_last_activity ON user_sessions(last_activity)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_last_activity_at ON user_sessions(last_activity_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_revoked_at ON user_sessions(revoked_at)")

    # Prune orphaned legacy sessions
    try:
        cursor.execute("DELETE FROM user_sessions WHERE user_id NOT IN (SELECT id FROM users)")
    except Exception:
        pass

    # Prune expired sessions at startup to keep the table lean
    try:
        now_startup = __import__('datetime').datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("DELETE FROM user_sessions WHERE expires_at < ?", (now_startup,))
        pruned = cursor.rowcount
        if pruned > 0:
            print(f"[startup] Pruned {pruned} expired session(s) from user_sessions")
    except Exception:
        pass


    # User Settings Table (DEF-003 persistent per-tenant workspace & UI preferences)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS user_settings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL UNIQUE,
        website TEXT DEFAULT '',
        country TEXT DEFAULT 'India',
        phone TEXT DEFAULT '',
        job_title TEXT DEFAULT '',
        theme TEXT DEFAULT 'light',
        accent_color TEXT DEFAULT '#4f46e5',
        compact_mode INTEGER DEFAULT 0,
        notify_inventory_alerts INTEGER DEFAULT 1,
        notify_invoice_events INTEGER DEFAULT 1,
        notify_ai_insights INTEGER DEFAULT 1,
        ai_proactive_insights INTEGER DEFAULT 1,
        ai_action_suggestions INTEGER DEFAULT 1,
        default_page_size INTEGER DEFAULT 10,
        updated_at TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_settings_user_id ON user_settings(user_id)")

    # Schema initialized without automatic historical/demo sample seeding.
    # Every newly registered user starts with a clean empty workspace and grows dynamically.
    conn.commit()
    conn.close()


init_db()


def log_activity(conn, user_id: int, icon: str, text: str, category: str = "general", color: str = "text-indigo-500"):
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
        INSERT INTO business_activities (user_id, icon, text, category, color, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, icon, text, category, color, now_str))
        conn.commit()
    except Exception as e:
        logger.warning("Failed to log activity for user %s: %s", user_id, e)


_SETTINGS_ALLOWED_THEMES = {"light", "dark", "system"}
_SETTINGS_ALLOWED_ACCENTS = {"#4f46e5", "#8b5cf6", "#06b6d4", "#10b981", "#f59e0b", "#ef4444"}
_SETTINGS_ALLOWED_PAGE_SIZES = {10, 25, 50, 100}
_SETTINGS_PHONE_RE = re.compile(r"^[0-9+\-() .]{5,30}$")
_SETTINGS_WEBSITE_RE = re.compile(r"^(?:https?://)?[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}(?:/[^\s<>\"']*)?$")

_SETTINGS_EXTENDED_FIELDS = (
    "website",
    "country",
    "phone",
    "job_title",
    "theme",
    "accent_color",
    "compact_mode",
    "notify_inventory_alerts",
    "notify_invoice_events",
    "notify_ai_insights",
    "ai_proactive_insights",
    "ai_action_suggestions",
    "default_page_size",
)


def _table_exists(cursor, table_name: str) -> bool:
    """Safely check whether a table exists across MySQL and SQLite without raising errors."""
    try:
        if is_mysql_mode():
            cursor.execute("SHOW TABLES LIKE ?", (table_name,))
        else:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (table_name,))
        return cursor.fetchone() is not None
    except Exception:
        return False


def _default_user_settings(user_row: dict) -> dict:
    return {
        "user_id": user_row.get("id"),
        "name": user_row.get("name") or "",
        "email": user_row.get("email") or "",
        "company": user_row.get("company") or "",
        "biz_type": user_row.get("biz_type") or "Business Operations",
        "website": "",
        "country": "India",
        "phone": "",
        "job_title": "",
        "theme": "light",
        "accent_color": "#4f46e5",
        "compact_mode": False,
        "notify_inventory_alerts": True,
        "notify_invoice_events": True,
        "notify_ai_insights": True,
        "ai_proactive_insights": True,
        "ai_action_suggestions": True,
        "default_page_size": 10,
        "updated_at": None,
    }


def _load_user_settings_bundle(cursor, user_id: int) -> Tuple[dict, bool]:
    """Load merged user + extended settings dict alongside schema readiness flag."""
    cursor.execute(
        "SELECT id, name, email, company, biz_type FROM users WHERE id = ?",
        (user_id,),
    )
    u_row = cursor.fetchone()
    user_dict = dict(u_row) if u_row else {"id": user_id, "name": "", "email": "", "company": "", "biz_type": ""}
    merged = _default_user_settings(user_dict)
    schema_ready = _table_exists(cursor, "user_settings")
    if not schema_ready:
        return merged, False

    cursor.execute("""
        SELECT website, country, phone, job_title, theme, accent_color, compact_mode,
               notify_inventory_alerts, notify_invoice_events, notify_ai_insights,
               ai_proactive_insights, ai_action_suggestions, default_page_size, updated_at
        FROM user_settings
        WHERE user_id = ?
    """, (user_id,))
    s_row = cursor.fetchone()
    if s_row:
        sd = dict(s_row)
        merged["website"] = sd.get("website") or ""
        merged["country"] = sd.get("country") or "India"
        merged["phone"] = sd.get("phone") or ""
        merged["job_title"] = sd.get("job_title") or ""
        raw_theme = str(sd.get("theme") or "light").strip().lower()
        merged["theme"] = raw_theme if raw_theme in _SETTINGS_ALLOWED_THEMES else "light"
        raw_accent = str(sd.get("accent_color") or "#4f46e5").strip().lower()
        merged["accent_color"] = raw_accent if raw_accent in _SETTINGS_ALLOWED_ACCENTS else "#4f46e5"
        merged["compact_mode"] = bool(sd.get("compact_mode"))
        merged["notify_inventory_alerts"] = bool(sd.get("notify_inventory_alerts", True))
        merged["notify_invoice_events"] = bool(sd.get("notify_invoice_events", True))
        merged["notify_ai_insights"] = bool(sd.get("notify_ai_insights", True))
        merged["ai_proactive_insights"] = bool(sd.get("ai_proactive_insights", True))
        merged["ai_action_suggestions"] = bool(sd.get("ai_action_suggestions", True))
        ps = int(sd.get("default_page_size") or 10)
        merged["default_page_size"] = ps if ps in _SETTINGS_ALLOWED_PAGE_SIZES else 10
        merged["updated_at"] = str(sd.get("updated_at")) if sd.get("updated_at") else None
    return merged, True


def _should_emit_notification(conn, user_id: int, notif_type: str) -> bool:
    """Respect persisted notification preferences when user_settings table is present."""
    try:
        cur = conn.cursor()
        if not _table_exists(cur, "user_settings"):
            return True
        cur.execute("""
            SELECT notify_inventory_alerts, notify_invoice_events, notify_ai_insights
            FROM user_settings WHERE user_id = ?
        """, (user_id,))
        row = cur.fetchone()
        if not row:
            return True
        rd = dict(row)
        nt = (notif_type or "").strip().lower()
        if nt == "inventory":
            return bool(rd.get("notify_inventory_alerts", True))
        if nt in ("payment", "revenue", "invoice"):
            return bool(rd.get("notify_invoice_events", True))
        if nt in ("ai", "customer", "employee"):
            return bool(rd.get("notify_ai_insights", True))
        return True
    except Exception:
        return True


def add_notification(conn, user_id: int, notif_type: str, title: str, desc: str):
    if not _should_emit_notification(conn, user_id, notif_type):
        return
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
        INSERT INTO notifications (user_id, type, title, `desc`, `read`, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """, (user_id, notif_type, title, desc, now_str))
        conn.commit()
    except Exception as e:
        logger.warning("Failed to add notification for user %s: %s", user_id, e)


# ============================================================
# FASTAPI BACKEND SETUP
# ============================================================

# Configure API documentation URLs: disabled in production for security (SEC-03)
docs_url = None if IS_PRODUCTION else "/docs"
redoc_url = None if IS_PRODUCTION else "/redoc"
openapi_url = None if IS_PRODUCTION else "/openapi.json"

app = FastAPI(
    title="AI Business Operations Copilot",
    version="1.0.0",
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=openapi_url
)

class HardenedCORSMiddleware(CORSMiddleware):
    """
    Environment-aware hardened CORS middleware (SEC-10).
    - Dynamically queries get_allowed_origins() to support environment configuration.
    - Strictly rejects 'null', '*', and unallowed origins.
    - Fails safely in production when no allowlist is configured.
    """
    def is_allowed_origin(self, origin: str) -> bool:
        if not origin or origin.lower() == "null" or origin == "*":
            return False
        return origin in get_allowed_origins()

app.add_middleware(
    HardenedCORSMiddleware,
    allow_origins=[] if IS_PRODUCTION else DEV_DEFAULT_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-XSRF-Token", "Authorization", "Accept", "X-Requested-With", "X-Passive-Polling", "X-Admin-Key", "X-Idempotency-Key", "Idempotency-Key"],
    expose_headers=["Retry-After", "Content-Disposition", "X-CSRF-Token"]
)


# ============================================================
# HTTP SECURITY HEADERS & CONTENT SECURITY POLICY (SEC-10)
# ============================================================

def is_request_https(request: Request) -> bool:
    """
    Safely determine if the request is over HTTPS (SEC-10).
    1. Direct connection scheme is https.
    2. Direct connection originates from an explicitly trusted reverse proxy (e.g. 127.0.0.1, Nginx)
       AND the X-Forwarded-Proto header is 'https'.
    Direct connections from untrusted clients are never permitted to spoof X-Forwarded-Proto.
    """
    if request.url.scheme == "https":
        return True
    direct_ip = request.client.host if request.client else "127.0.0.1"
    try:
        from backend.rate_limiter import get_trusted_proxies
        trusted = get_trusted_proxies()
    except Exception:
        trusted = {"127.0.0.1", "::1"}
    if direct_ip in trusted or direct_ip in ("127.0.0.1", "::1", "localhost", "testclient"):
        proto = request.headers.get("x-forwarded-proto", "").strip().lower()
        if proto == "https":
            return True
    return False


def should_enable_hsts(request: Request) -> bool:
    """
    HSTS (Strict-Transport-Security) MUST ONLY be emitted when:
    1. In production OR ENABLE_HSTS is explicitly enabled, AND
    2. The actual request is genuinely HTTPS (RFC 6797 requirement).
    Never send HSTS over plain HTTP or on local development.
    """
    env = os.environ.get("ENVIRONMENT", "development").strip().lower()
    enable_hsts = (env == "production" or os.environ.get("ENABLE_HSTS", "false").lower() == "true")
    if not enable_hsts:
        return False
    return is_request_https(request)


def get_csp_header(request: Request) -> str:
    """
    Generate environment-appropriate Content-Security-Policy (SEC-10).
    Audited resource requirements:
    - Scripts: React, Vite, Lucide icons, Recharts
    - Styles: Tailwind CSS, Google Fonts (fonts.googleapis.com), inline styles for UI state
    - Fonts: Google Fonts (fonts.gstatic.com), local fonts, data:
    - Images: Local assets, data:, blob: (PDF/canvas), https:
    - Connect: API endpoints, and in dev Vite HMR WebSocket (ws://localhost:5173, etc.)
    - Objects: 'none' (PDFs rendered/downloaded via PyMuPDF binary blob)
    - Frames: 'none' (DENY clickjacking)
    - Base URI: 'self'
    - Form action: 'self'
    """
    env = os.environ.get("ENVIRONMENT", "development").strip().lower()
    is_prod = env == "production"

    if is_prod:
        # Strict production CSP: no unsafe-inline or unsafe-eval for scripts, no external font CDNs
        allowed_origins = get_allowed_origins()
        connect_extra = " ".join([o for o in allowed_origins if o.startswith("http")])
        connect_src = f"'self' {connect_extra}".strip()
        return (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; "
            "img-src 'self' data: blob:; "
            f"connect-src {connect_src}; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'; "
            "form-action 'self';"
        )
    else:
        # Development CSP: allows Vite HMR WebSockets and local dev servers without external font CDNs
        return (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; "
            "img-src 'self' data: blob:; "
            "connect-src 'self' ws://localhost:5173 ws://127.0.0.1:5173 http://localhost:5173 http://127.0.0.1:5173 http://localhost:8000 http://127.0.0.1:8000; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'; "
            "form-action 'self';"
        )


def apply_cache_control_headers(response: Response, request: Request) -> None:
    """
    Apply appropriate Cache-Control headers based on request route (SEC-10).
    - API endpoints (/api/*): must never be stored by shared or public caches.
      Cache-Control: no-store, no-cache, must-revalidate, private
      Pragma: no-cache
    - Static hashed assets (/assets/*): long-term immutable caching.
      Cache-Control: public, max-age=31536000, immutable
    - HTML SPA documents (/, index.html): must revalidate.
      Cache-Control: no-cache, must-revalidate
    """
    path = request.url.path
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
    elif path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path in ("/", "/index.html") or response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"


def apply_security_headers(response: Response, request: Request) -> Response:
    """Apply complete suite of HTTP security headers to any Response (SEC-10)."""
    response.headers["Content-Security-Policy"] = get_csp_header(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"

    if should_enable_hsts(request):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    elif "Strict-Transport-Security" in response.headers:
        del response.headers["Strict-Transport-Security"]

    apply_cache_control_headers(response, request)
    return response


# ============================================================
# RESOURCE PROTECTION & CONCURRENCY LIMITING (SEC-09)
# ============================================================

MAX_REQUEST_BODY_SIZE = int(os.environ.get("MAX_REQUEST_BODY_SIZE", str(1024 * 1024))) # 1MB
BODY_RECEIVE_TIMEOUT = float(os.environ.get("BODY_RECEIVE_TIMEOUT", "15.0"))
MAX_CONCURRENT_BODY_BUFFERS = int(os.environ.get("MAX_CONCURRENT_BODY_BUFFERS", "32"))
body_buffer_semaphore = asyncio.Semaphore(MAX_CONCURRENT_BODY_BUFFERS)

from backend.concurrency import (
    DistributedConcurrencyGuard,
    local_process_semaphore,
    run_with_execution_timeout,
)

ConcurrencyGuard = DistributedConcurrencyGuard
expensive_operation_semaphore = local_process_semaphore


@app.middleware("http")
async def enforce_payload_size_limit(request: Request, call_next):
    # Enforce request payload size limit to prevent memory exhaustion (SEC-09)
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            cl_bytes = int(content_length)
            if cl_bytes > MAX_REQUEST_BODY_SIZE:
                logger.warning(
                    "Payload size limit exceeded: %d bytes (max %d bytes) on %s %s",
                    cl_bytes, MAX_REQUEST_BODY_SIZE, request.method, request.url.path
                )
                err_resp = JSONResponse(
                    status_code=413,
                    content={
                        "status": "error",
                        "detail": f"Request payload exceeds maximum permitted size of {MAX_REQUEST_BODY_SIZE // (1024*1024)}MB.",
                        "message": f"Request payload exceeds maximum permitted size of {MAX_REQUEST_BODY_SIZE // (1024*1024)}MB."
                    }
                )
                return apply_security_headers(err_resp, request)
        except ValueError:
            pass
    
    if request.method in ("POST", "PUT", "PATCH"):
        # Bounded concurrent body buffers
        try:
            await asyncio.wait_for(body_buffer_semaphore.acquire(), timeout=5.0)
        except asyncio.TimeoutError:
            err_resp = JSONResponse(
                status_code=503,
                content={
                    "status": "error",
                    "detail": "Server is currently experiencing high load buffering request uploads. Please retry shortly.",
                    "message": "Server is currently experiencing high load buffering request uploads. Please retry shortly."
                },
                headers={"Retry-After": "5"}
            )
            return apply_security_headers(err_resp, request)

        try:
            body_chunks = []

            async def read_stream():
                total_read = 0
                async for chunk in request.stream():
                    total_read += len(chunk)
                    if total_read > MAX_REQUEST_BODY_SIZE:
                        # Free accumulated chunks immediately upon exceeding 1 MB limit
                        body_chunks.clear()
                        return None, True
                    body_chunks.append(chunk)
                return b"".join(body_chunks), False

            try:
                raw_body, exceeded = await asyncio.wait_for(read_stream(), timeout=BODY_RECEIVE_TIMEOUT)
            except asyncio.TimeoutError:
                body_chunks.clear()
                logger.warning(
                    "Slow request body delivery timed out (> %.1fs) on %s %s",
                    BODY_RECEIVE_TIMEOUT, request.method, request.url.path
                )
                err_resp = JSONResponse(
                    status_code=408,
                    content={
                        "status": "error",
                        "detail": f"Request Timeout: Request body delivery exceeded deadline of {BODY_RECEIVE_TIMEOUT}s.",
                        "message": f"Request Timeout: Request body delivery exceeded deadline of {BODY_RECEIVE_TIMEOUT}s."
                    },
                    headers={"Connection": "close"}
                )
                return apply_security_headers(err_resp, request)

            if exceeded:
                body_chunks.clear()
                err_resp = JSONResponse(
                    status_code=413,
                    content={
                        "status": "error",
                        "detail": f"Request payload exceeds maximum permitted size of {MAX_REQUEST_BODY_SIZE // (1024*1024)}MB.",
                        "message": f"Request payload exceeds maximum permitted size of {MAX_REQUEST_BODY_SIZE // (1024*1024)}MB."
                    },
                    headers={"Connection": "close"}
                )
                return apply_security_headers(err_resp, request)

            request._body = raw_body or b""
            body_chunks.clear()
        finally:
            body_buffer_semaphore.release()

    return await call_next(request)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    force_https = os.environ.get("FORCE_HTTPS_REDIRECT", "false").strip().lower() in ("1", "true", "yes")
    if force_https and not is_request_https(request) and request.url.path != "/health":
        raw_host = (request.headers.get("host") or request.url.netloc or "").strip()
        if raw_host and not any(ch in raw_host for ch in ("\r", "\n", " ", "@", "/", "\\")):
            https_url = str(request.url.replace(scheme="https", netloc=raw_host))
            return RedirectResponse(url=https_url, status_code=307)
    try:
        response = await call_next(request)
    except HTTPException as http_exc:
        response = JSONResponse(
            status_code=http_exc.status_code,
            content={"detail": http_exc.detail, "message": http_exc.detail},
            headers=getattr(http_exc, "headers", None)
        )
    except Exception as exc:
        logger.error(
            "Unhandled server exception on %s %s: %s",
            request.method,
            request.url.path,
            sanitize_sensitive_text(str(exc)),
            exc_info=False
        )
        response = JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "message": "An unexpected server error occurred. Please try again.",
                "detail": "An unexpected server error occurred. Please try again."
            }
        )
    return apply_security_headers(response, request)


@app.exception_handler(Exception)
async def global_unhandled_exception_handler(request: Request, exc: Exception):
    logger.error(
        "Unhandled server exception on %s %s: %s",
        request.method,
        request.url.path,
        sanitize_sensitive_text(str(exc)),
        exc_info=False
    )
    resp = JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "message": "An unexpected server error occurred. Please try again later.",
            "detail": "An unexpected server error occurred. Please try again later."
        }
    )
    return apply_security_headers(resp, request)


# Static Assets Mount for Built Frontend (Vite)
DIST_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=str(DIST_ASSETS_DIR)), name="static_assets")


# ============================================================
# ML TRAINING & DATA GENERATION FUNCTIONS
# ============================================================

def create_customer_data(rows=3000):
    random.seed(42)
    data = []
    for customer_id in range(1, rows + 1):
        total_orders = max(1, int(random.lognormvariate(3.0, 0.7)))
        average_order_value = round(random.uniform(15000, 65000), 2)
        total_spend = round(total_orders * average_order_value, 2)
        days_since_last_purchase = max(1, int(random.gauss(35, 25)))
        support_tickets = max(0, int(random.expovariate(0.5)))
        complaints = min(support_tickets, max(0, int(random.expovariate(1.0)) - 1))
        churn_score = (
            0.025 * days_since_last_purchase
            + 0.55 * complaints
            + 0.20 * support_tickets
            - 0.018 * total_orders
            - 0.00000003 * total_spend
            + random.uniform(-0.8, 0.8)
        )
        churned = 1 if churn_score > 1.5 else 0
        data.append({
            "customer_id": customer_id,
            "total_orders": total_orders,
            "total_spend": total_spend,
            "days_since_last_purchase": days_since_last_purchase,
            "support_tickets": support_tickets,
            "complaints": complaints,
            "average_order_value": average_order_value,
            "churned": churned
        })
    return pd.DataFrame(data)


def create_sales_data(rows=120):
    random.seed(42)
    data = []
    for month in range(1, rows + 1):
        base_revenue = 4000000 + month * 50000
        seasonal_factor = 1 + 0.10 * math.sin(month / 12 * 2 * math.pi)
        revenue = max(500000, base_revenue * seasonal_factor + random.gauss(0, 100000))
        orders = max(50, round(revenue / random.uniform(5200, 6200)))
        marketing_spend = round(revenue * random.uniform(0.07, 0.11), 2)
        data.append({
            "month_index": month,
            "revenue": round(revenue, 2),
            "orders": orders,
            "marketing_spend": marketing_spend
        })
    return pd.DataFrame(data)


def create_inventory_data(rows=3000):
    random.seed(42)
    data = []
    for product_id in range(1, rows + 1):
        avg_daily_demand = max(0.2, random.lognormvariate(2.0, 0.65))
        trend = random.uniform(-0.20, 0.40)
        promotion_factor = random.uniform(0, 0.35)
        demand_30_days = (
            avg_daily_demand * 30 * (1 + trend + promotion_factor)
            + random.gauss(0, avg_daily_demand * 2)
        )
        demand_30_days = max(1, demand_30_days)
        data.append({
            "product_id": product_id,
            "avg_daily_demand": avg_daily_demand,
            "trend": trend,
            "promotion_factor": promotion_factor,
            "demand_next_30_days": demand_30_days
        })
    return pd.DataFrame(data)


def train_churn_model():
    data = create_customer_data()
    features = [
        "total_orders", "total_spend", "days_since_last_purchase",
        "support_tickets", "complaints", "average_order_value"
    ]
    X = data[features]
    y = data["churned"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y
    )
    model = RandomForestClassifier(
        n_estimators=300, max_depth=10, min_samples_leaf=3,
        class_weight="balanced", random_state=42
    )
    model.fit(X_train, y_train)
    y_pred = model.predict(X_test)
    y_proba = model.predict_proba(X_test)[:, 1]

    acc = round(float(accuracy_score(y_test, y_pred)), 4)
    prec = round(float(precision_score(y_test, y_pred, zero_division=0)), 4)
    rec = round(float(recall_score(y_test, y_pred, zero_division=0)), 4)
    f1 = round(float(f1_score(y_test, y_pred, zero_division=0)), 4)
    auc = round(float(roc_auc_score(y_test, y_proba)), 4)

    metrics = {
        "accuracy": acc,
        "precision": prec,
        "recall": rec,
        "f1_score": f1,
        "roc_auc": auc,
        "test_samples": len(y_test),
        "train_samples": len(X_train),
        "model_type": "RandomForestClassifier(n_estimators=300, max_depth=10)"
    }
    joblib.dump({"model": model, "features": features, "metrics": metrics}, CHURN_MODEL)
    logger.info("Trained Churn Model: Accuracy=%.2f%% F1=%.4f ROC-AUC=%.4f", acc * 100, f1, auc)


def train_sales_model():
    data = create_sales_data(rows=120)
    features = ["month_index", "orders", "marketing_spend"]
    X = data[features]
    y = data["revenue"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42
    )
    model = RandomForestRegressor(
        n_estimators=250, max_depth=12, min_samples_leaf=2, random_state=42
    )
    model.fit(X_train, y_train)
    y_pred = model.predict(X_test)
    mae = round(float(mean_absolute_error(y_test, y_pred)), 2)
    rmse = round(float(math.sqrt(mean_squared_error(y_test, y_pred))), 2)
    r2 = round(float(r2_score(y_test, y_pred)), 4)

    metrics = {
        "mae": mae,
        "rmse": rmse,
        "r2_score": r2,
        "test_samples": len(y_test),
        "train_samples": len(X_train),
        "model_type": "RandomForestRegressor(n_estimators=250, max_depth=12)"
    }
    joblib.dump({"model": model, "features": features, "metrics": metrics}, SALES_MODEL)
    logger.info("Trained Sales Model: MAE=%.2f RMSE=%.2f R2=%.4f", mae, rmse, r2)


def train_inventory_model():
    data = create_inventory_data()
    features = ["avg_daily_demand", "trend", "promotion_factor"]
    X = data[features]
    y = data["demand_next_30_days"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42
    )
    model = RandomForestRegressor(
        n_estimators=300, max_depth=12, min_samples_leaf=2, random_state=42
    )
    model.fit(X_train, y_train)
    y_pred = model.predict(X_test)
    mae = round(float(mean_absolute_error(y_test, y_pred)), 2)
    rmse = round(float(math.sqrt(mean_squared_error(y_test, y_pred))), 2)
    r2 = round(float(r2_score(y_test, y_pred)), 4)

    metrics = {
        "mae": mae,
        "rmse": rmse,
        "r2_score": r2,
        "test_samples": len(y_test),
        "train_samples": len(X_train),
        "model_type": "RandomForestRegressor(n_estimators=300, max_depth=12)"
    }
    joblib.dump({"model": model, "features": features, "metrics": metrics}, INVENTORY_MODEL)
    logger.info("Trained Inventory Model: MAE=%.2f RMSE=%.2f R2=%.4f", mae, rmse, r2)


# Ensure models are trained
if not CHURN_MODEL.exists():
    train_churn_model()
if not SALES_MODEL.exists():
    train_sales_model()
if not INVENTORY_MODEL.exists():
    train_inventory_model()

churn_bundle = joblib.load(CHURN_MODEL)
sales_bundle = joblib.load(SALES_MODEL)
inventory_bundle = joblib.load(INVENTORY_MODEL)

if "metrics" not in churn_bundle:
    train_churn_model()
    churn_bundle = joblib.load(CHURN_MODEL)
if "metrics" not in sales_bundle:
    train_sales_model()
    sales_bundle = joblib.load(SALES_MODEL)
if "metrics" not in inventory_bundle:
    train_inventory_model()
    inventory_bundle = joblib.load(INVENTORY_MODEL)


# ============================================================
# SCHEMAS & REQUEST MODELS
# ============================================================

class ChurnRequest(BaseModel):
    total_orders: int = Field(ge=0, le=1000000)
    total_spend: float = Field(ge=0, le=1000000000.0)
    days_since_last_purchase: int = Field(ge=0, le=36500)
    support_tickets: int = Field(ge=0, le=10000)
    complaints: int = Field(ge=0, le=10000)
    average_order_value: float = Field(ge=0, le=100000000.0)

    @validator("total_spend", "average_order_value")
    def validate_finite_churn_floats(cls, v):
        if not math.isfinite(v):
            raise ValueError("Financial amounts must be finite numbers")
        return v


class SalesRequest(BaseModel):
    month_index: int = Field(ge=1, le=1200)
    orders: int = Field(ge=0, le=1000000)
    marketing_spend: float = Field(ge=0, le=1000000000.0)

    @validator("marketing_spend")
    def validate_finite_sales_floats(cls, v):
        if not math.isfinite(v):
            raise ValueError("Marketing spend must be a finite number")
        return v


class InventoryRequest(BaseModel):
    avg_daily_demand: float = Field(gt=0, le=1000000.0)
    trend: float = Field(ge=-10.0, le=10.0)
    promotion_factor: float = Field(ge=0, le=100.0)
    current_stock: float = Field(ge=0, le=10000000.0)
    reorder_level: float = Field(ge=0, le=10000000.0)

    @validator("avg_daily_demand", "trend", "promotion_factor", "current_stock", "reorder_level")
    def validate_finite_inv_floats(cls, v):
        if not math.isfinite(v):
            raise ValueError("Inventory metrics must be finite numbers")
        return v


class CustomerCreate(BaseModel):
    name: str
    email: str
    company: str
    status: str = "Active"
    ltv: str = "₹0"
    total_spend: float = 0.0
    orders: int = 0
    joined: Optional[str] = None
    days_since_last_purchase: int = 15
    support_tickets: int = 0
    complaints: int = 0
    average_order_value: float = 0.0


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    company: Optional[str] = None
    status: Optional[str] = None
    ltv: Optional[str] = None
    total_spend: Optional[float] = None
    orders: Optional[int] = None
    days_since_last_purchase: Optional[int] = None
    support_tickets: Optional[int] = None
    complaints: Optional[int] = None
    average_order_value: Optional[float] = None


class EmployeeCreate(BaseModel):
    name: str
    role: str
    dept: str
    salary: str
    status: str = "Active"
    attendance: int = 95
    performance: int = 90
    joined: Optional[str] = None


class EmployeeUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    dept: Optional[str] = None
    salary: Optional[str] = None
    status: Optional[str] = None
    attendance: Optional[int] = None
    performance: Optional[int] = None


class ProductCreate(BaseModel):
    name: str
    sku: str
    category: str
    stock: int
    reorder: int
    price: str
    price_num: float = 0.0
    status: str = "In Stock"
    trend: str = "+0%"
    avg_daily_demand: float = 2.0
    trend_factor: float = 0.0
    promotion_factor: float = 0.0


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    sku: Optional[str] = None
    category: Optional[str] = None
    stock: Optional[int] = None
    reorder: Optional[int] = None
    price: Optional[str] = None
    price_num: Optional[float] = None
    status: Optional[str] = None
    trend: Optional[str] = None
    avg_daily_demand: Optional[float] = None
    trend_factor: Optional[float] = None
    promotion_factor: Optional[float] = None


class InvoiceItemInput(BaseModel):
    product_id: int = Field(gt=0, description="Product ID must be greater than 0")
    quantity: int = Field(gt=0, le=1000000, description="Quantity must be greater than 0")
    unit_price: Optional[float] = Field(default=None, ge=0.0)
    product_name: Optional[str] = Field(default=None, max_length=255)


class InvoiceCreate(BaseModel):
    id: Optional[str] = None
    invoice_number: Optional[str] = Field(default=None, max_length=128)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    customer_id: Optional[int] = Field(default=None, gt=0)
    client: Optional[str] = Field(default="", max_length=255)
    amount: Optional[str] = Field(default=None, max_length=64)
    amount_num: Optional[float] = Field(default=None, ge=0.0)
    due: Optional[str] = Field(default=None, max_length=64)
    issued: Optional[str] = Field(default=None, max_length=64)
    status: Optional[str] = Field(default="Pending", max_length=32)
    items: Optional[str] = Field(default="", max_length=2000)
    subtotal: Optional[float] = Field(default=None, ge=0.0)
    tax: Optional[float] = Field(default=0.0, ge=0.0, le=100.0)
    discount: Optional[float] = Field(default=0.0, ge=0.0)
    total: Optional[float] = Field(default=None, ge=0.0)
    line_items: Optional[List[InvoiceItemInput]] = None


class InvoiceUpdate(BaseModel):
    invoice_number: Optional[str] = Field(default=None, max_length=128)
    due: Optional[str] = Field(default=None, max_length=64)
    issued: Optional[str] = Field(default=None, max_length=64)
    status: Optional[str] = Field(default=None, max_length=32)


class InvoiceStatusUpdate(BaseModel):
    status: str = Field(min_length=1, max_length=32)


class CopilotChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000, description="Chat message must be between 1 and 2000 characters")


class UserRegisterRequest(BaseModel):
    name: str
    email: str
    password: Optional[str] = ""
    company: Optional[str] = ""
    biz_type: Optional[str] = ""


class UserLoginRequest(BaseModel):
    email: str
    password: Optional[str] = ""


class UserSettingsUpdateRequest(BaseModel):
    section: Optional[str] = Field(default="all", max_length=32)
    name: Optional[str] = Field(default=None, max_length=120)
    company: Optional[str] = Field(default=None, max_length=255)
    biz_type: Optional[str] = Field(default=None, max_length=100)
    website: Optional[str] = Field(default=None, max_length=255)
    country: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=50)
    job_title: Optional[str] = Field(default=None, max_length=120)
    theme: Optional[str] = Field(default=None, max_length=20)
    accent_color: Optional[str] = Field(default=None, max_length=20)
    compact_mode: Optional[bool] = None
    notify_inventory_alerts: Optional[bool] = None
    notify_invoice_events: Optional[bool] = None
    notify_ai_insights: Optional[bool] = None
    ai_proactive_insights: Optional[bool] = None
    ai_action_suggestions: Optional[bool] = None
    default_page_size: Optional[int] = None


# ============================================================
# SYSTEM HEALTH & INFO
# ============================================================

@app.get("/")
def home():
    if DIST_INDEX_FILE.exists():
        return FileResponse(str(DIST_INDEX_FILE))
    return {
        "project": "AI Business Operations Copilot",
        "status": "Backend running",
        "database": "SQLite (ai_bizops.db) connected",
        "machine_learning": [
            "Customer Churn Prediction",
            "Sales Forecasting",
            "Inventory Demand Prediction"
        ],
        "notice": "Frontend build (dist/index.html) not found. Run 'npm run build' to generate static assets."
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "database": "connected",
        "models": {
            "customer_churn": True,
            "sales_forecast": True,
            "inventory_demand": True
        }
    }


EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")



# ============================================================
# RATE LIMITING & SECURITY UTILITIES (SEC-08 PERSISTENT & DISTRIBUTED)
# ============================================================

from backend.rate_limiter import (
    get_client_ip,
    login_limiter,
    signup_limiter,
    LoginRateLimiter,
    SignupRateLimiter,
    DistributedRateLimiter,
    RateLimitStorageError,
    copilot_limiter,
    churn_limiter,
    sales_limiter,
    inventory_limiter,
    health_limiter,
    action_center_limiter,
    pdf_limiter,
    report_limiter,
    search_limiter,
    analytics_limiter,
    session_extend_limiter,
    session_cleanup_limiter,
)



def generate_session_csrf_token(session_token: str, signing_key: Optional[str] = None) -> str:
    """Derive a cryptographically secure, unguessable CSRF token bound to the authenticated session."""
    if not session_token:
        return ""
    key = signing_key or SECRET_KEY
    return hmac.new(
        key.encode("utf-8"),
        f"bizops_csrf_session:{session_token}".encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


def verify_session_csrf_token(session_token: str, supplied_csrf: str, stored_csrf: Optional[str] = None) -> bool:
    """
    Verify a CSRF token in constant time against current SECRET_KEY and any configured
    valid SECRET_KEY_PREVIOUS rotation keys.
    If stored_csrf is present, ensures both cryptographic verification and session-record alignment.
    """
    if not session_token or not supplied_csrf:
        return False
    clean_tok = session_token.strip()
    clean_supplied = supplied_csrf.strip()

    # Check current primary SECRET_KEY HMAC
    expected_current = generate_session_csrf_token(clean_tok, SECRET_KEY)
    if hmac.compare_digest(clean_supplied, expected_current):
        if stored_csrf and not hmac.compare_digest(stored_csrf, expected_current):
            # Stored CSRF may come from a previous rotation key; check if valid prior key
            prev_keys = get_previous_secret_keys()
            if not any(hmac.compare_digest(stored_csrf, generate_session_csrf_token(clean_tok, pk)) for pk in prev_keys):
                return False
        return True

    # Check configured rotation fallback keys (SECRET_KEY_PREVIOUS)
    for prev_key in get_previous_secret_keys():
        expected_prev = generate_session_csrf_token(clean_tok, prev_key)
        if hmac.compare_digest(clean_supplied, expected_prev):
            if stored_csrf and not hmac.compare_digest(stored_csrf, expected_prev):
                return False
            return True

    return False


def generate_preauth_csrf_token() -> str:
    """Generate a random cryptographic CSRF token for pre-authenticated sessions."""
    return secrets.token_urlsafe(32)


def generate_csrf_token(session_token: Optional[str] = None) -> str:
    """Generate a session-bound or pre-auth CSRF token."""
    if session_token:
        return generate_session_csrf_token(session_token)
    return generate_preauth_csrf_token()


# ============================================================
# STRONG PASSWORD POLICY & VALIDATION (SEC-04)
# ============================================================

COMMON_WEAK_PASSWORDS = {
    # Numerical sequences
    "123456", "1234567", "12345678", "123456789", "1234567890", "123456789012", "012345678901",
    "111111", "111111111111", "000000000000", "987654321098", "654321",
    # Classic weak passwords
    "password", "password123", "password1234", "password12345", "password123456",
    "password!@#$", "p@ssword1234", "p@ssw0rd1234", "admin1234567", "administrator",
    "qwerty", "qwerty123456", "qwertyuiopas", "asdfghjklzxc", "zxcvbnmasdfg",
    "welcome12345", "welcome123456", "welcome2026!", "letmein12345", "iloveyou1234",
    "changeme1234", "default12345", "business1234", "company12345", "secret123456",
    "trustnoone12", "dragon123456", "monkey123456", "football1234", "baseball1234",
    "master123456", "access123456", "superman1234", "sunshine1234", "princess1234"
}

COMMON_ROOTS = [
    "password", "123456", "qwerty", "admin", "welcome", "letmein", "changeme",
    "default", "iloveyou", "secret", "master", "access", "testing"
]


def validate_strong_password(
    password: str,
    email: Optional[str] = None,
    name: Optional[str] = None
) -> None:
    """Validates password strength according to SEC-04 production requirements and NIST guidelines.
    Enforces minimum 12 characters, rejects common/compromised passwords, eliminates obvious user
    account patterns, and accommodates long passphrases without arbitrary complexity barriers.
    """
    if not password:
        raise HTTPException(status_code=400, detail="Password is required.")

    # 1. Minimum Length Requirement (>= 12 characters)
    if len(password) < 12:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 12 characters long."
        )

    # 2. Maximum reasonable length to protect against DoS
    if len(password) > 512:
        raise HTTPException(
            status_code=400,
            detail="Password cannot exceed 512 characters."
        )

    pwd_lower = password.strip().lower()

    # 3. Reject Known Common / Compromised Passwords
    if pwd_lower in COMMON_WEAK_PASSWORDS:
        raise HTTPException(
            status_code=400,
            detail="Password is too common or easily guessed. Please choose a more secure password."
        )

    # Check for root word with trivial numeric/symbol extensions
    for root in COMMON_ROOTS:
        for suffix in ["", "1", "12", "123", "1234", "12345", "123456", "!", "123!", "2026", "2026!"]:
            if pwd_lower == root + suffix:
                raise HTTPException(
                    status_code=400,
                    detail="Password is based on a common easily guessed phrase. Please choose a stronger password."
                )

    # 4. Reject Single-Character Repetition and Simple Repetitive Sequences
    if len(set(password)) <= 1:
        raise HTTPException(
            status_code=400,
            detail="Password cannot consist of a single repeated character."
        )

    if len(set(password)) <= 2 and len(password) >= 12:
        raise HTTPException(
            status_code=400,
            detail="Password contains too much repetition. Please choose a more varied password or passphrase."
        )

    # 5. Prevent Obvious Account-Specific Information (Email / Name)
    if name:
        clean_name = name.strip().lower()
        for token in re.split(r"\s+", clean_name):
            if len(token) >= 4 and token in pwd_lower:
                raise HTTPException(
                    status_code=400,
                    detail="Password must not contain your name."
                )

    if email:
        clean_email = email.strip().lower()
        local_part = clean_email.split("@")[0] if "@" in clean_email else clean_email
        if len(local_part) >= 3 and local_part in pwd_lower:
            raise HTTPException(
                status_code=400,
                detail="Password must not contain your email address or username."
            )
        # Check sub-tokens of email (e.g. john.doe -> john, doe)
        for token in re.split(r"[\._\-\+0-9]+", local_part):
            if len(token) >= 4 and token in pwd_lower:
                raise HTTPException(
                    status_code=400,
                    detail="Password must not contain parts of your email address."
                )


# Strict hash format constraints and explicit versioning (SEC-15)
MAX_STORED_HASH_LENGTH = 255
BCRYPT_MIN_WORK_FACTOR = 12
BCRYPT_HASH_RE = re.compile(r"^\$2[aby]\$(0[4-9]|[12]\d|3[01])\$[./A-Za-z0-9]{53}$")
BCRYPT_SHA256_V1_PREFIX = "$bizops-sha256-v1$"
LEGACY_PBKDF2_HASH_RE = re.compile(r"^[0-9a-fA-F]{16,64}:[0-9a-fA-F]{64}$")


def hash_password(plain_password: str) -> str:
    """Securely hash a plain text password using bcrypt (cost 12).
    For passwords exceeding bcrypt's 72-byte UTF-8 input limit, uses an explicit
    domain-separated versioned SHA-256 pre-hash ($bizops-sha256-v1$<bcrypt>)
    without silent truncation.
    """
    if not isinstance(plain_password, str) or not plain_password:
        raise ValueError("Password must be a non-empty string.")
    salt = bcrypt.gensalt(rounds=BCRYPT_MIN_WORK_FACTOR)
    pw_bytes = plain_password.encode("utf-8")
    if len(pw_bytes) <= 72:
        return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")
    digest_hex = hashlib.sha256(b"bizops-pw-v1:" + pw_bytes).hexdigest().encode("ascii")
    inner_bcrypt = bcrypt.hashpw(digest_hex, salt).decode("utf-8")
    return f"{BCRYPT_SHA256_V1_PREFIX}{inner_bcrypt}"


def is_bcrypt_timing_equivalent_hash(hashed_password: str) -> bool:
    """Return True if stored_hash invokes a real bcrypt verification work factor."""
    if not isinstance(hashed_password, str) or not hashed_password or len(hashed_password) > MAX_STORED_HASH_LENGTH:
        return False
    if hashed_password.startswith(BCRYPT_SHA256_V1_PREFIX):
        return bool(BCRYPT_HASH_RE.match(hashed_password[len(BCRYPT_SHA256_V1_PREFIX):]))
    return bool(BCRYPT_HASH_RE.match(hashed_password))


def is_current_password_hash(hashed_password: str, plain_password: str = "") -> bool:
    """Return True if stored_hash already matches current SEC-15 hashing policy."""
    if not isinstance(hashed_password, str) or not hashed_password or len(hashed_password) > MAX_STORED_HASH_LENGTH:
        return False
    pw_bytes = plain_password.encode("utf-8") if plain_password else b""
    if len(pw_bytes) > 72:
        if not hashed_password.startswith(BCRYPT_SHA256_V1_PREFIX):
            return False
        inner = hashed_password[len(BCRYPT_SHA256_V1_PREFIX):]
        m = BCRYPT_HASH_RE.match(inner)
        return bool(m and int(m.group(1)) >= BCRYPT_MIN_WORK_FACTOR)
    m = BCRYPT_HASH_RE.match(hashed_password)
    return bool(m and int(m.group(1)) >= BCRYPT_MIN_WORK_FACTOR)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain text password against an approved stored hash cleanly and safely.
    - Never performs plaintext string equality fallback.
    - Never performs silent 72-byte truncation fallback.
    - Supports:
      1) $bizops-sha256-v1$<bcrypt> (explicit versioned long-passphrase format)
      2) Standard bcrypt ($2b$, $2a$, $2y$) and legacy raw-SHA256 pre-hashed bcrypt (>72 UTF-8 bytes)
      3) Strict legacy PBKDF2-HMAC-SHA256 (<16..64 hex salt>:<64 hex sha256>, 100k iterations)
    """
    if (
        not isinstance(plain_password, str)
        or not isinstance(hashed_password, str)
        or not plain_password
        or not hashed_password
        or len(hashed_password) > MAX_STORED_HASH_LENGTH
        or "\x00" in hashed_password
    ):
        return False
    try:
        pw_bytes = plain_password.encode("utf-8")

        # 1. Explicit versioned bcrypt-sha256 format (v1)
        if hashed_password.startswith(BCRYPT_SHA256_V1_PREFIX):
            inner_hash = hashed_password[len(BCRYPT_SHA256_V1_PREFIX):]
            if not BCRYPT_HASH_RE.match(inner_hash):
                return False
            digest_hex = hashlib.sha256(b"bizops-pw-v1:" + pw_bytes).hexdigest().encode("ascii")
            return bcrypt.checkpw(digest_hex, inner_hash.encode("utf-8"))

        # 2. Standard bcrypt ($2b$, $2a$, $2y$)
        if BCRYPT_HASH_RE.match(hashed_password):
            hashed_bytes = hashed_password.encode("utf-8")
            if len(pw_bytes) <= 72:
                return bcrypt.checkpw(pw_bytes, hashed_bytes)
            # Legacy >72-byte UTF-8 passphrases pre-hashed via raw SHA-256 digest
            prehashed = hashlib.sha256(pw_bytes).digest()
            return bcrypt.checkpw(prehashed, hashed_bytes)

        # 3. Strict legacy PBKDF2-HMAC-SHA256 format (verified present in historical user records)
        if LEGACY_PBKDF2_HASH_RE.match(hashed_password):
            salt, h = hashed_password.split(":", 1)
            calc = hashlib.pbkdf2_hmac(
                "sha256",
                pw_bytes,
                salt.encode("utf-8"),
                100000,
            ).hex()
            return hmac.compare_digest(calc.lower(), h.lower())

        return False
    except Exception:
        return False


# Constant bcrypt-12 hash used to equalize execution timing on authentication failure
# for nonexistent accounts or accounts without valid stored hashes (SEC-12).
DUMMY_BCRYPT_HASH = "$2b$12$Iw/dDnjia7OS3RC9CzOIZeH0YvbUZdZtVSBd/v5JF7IorTZ8a/83a"

def dummy_verify_password(plain_password: str) -> bool:
    """Execute dummy bcrypt-12 verification to equalize timing for nonexistent accounts."""
    try:
        pw_bytes = plain_password.encode("utf-8")
        if len(pw_bytes) > 72:
            pw_bytes = hashlib.sha256(pw_bytes).digest()
        bcrypt.checkpw(pw_bytes, DUMMY_BCRYPT_HASH.encode("utf-8"))
    except Exception:
        pass
    return False


PASSIVE_POLLING_PATHS = {
    "/api/notifications",
    "/api/auth/csrf",
    "/api/auth/session-status",
    "/health",
}

def is_passive_request(request: Request) -> bool:
    """Determine if a request is passive background polling or status monitoring.
    Passive requests must NOT extend server-side session inactivity deadlines.
    """
    path = request.url.path
    if path in PASSIVE_POLLING_PATHS:
        return True
    if request.headers.get("X-Passive-Polling", "").lower() in ("true", "1", "yes"):
        return True
    if request.headers.get("X-Background-Request", "").lower() in ("true", "1", "yes"):
        return True
    return False


def parse_session_timestamp(raw_val) -> Optional[datetime]:
    """Parse session timestamp from string or datetime object into UTC datetime."""
    if not raw_val:
        return None
    if isinstance(raw_val, datetime):
        if raw_val.tzinfo is None:
            return raw_val.replace(tzinfo=timezone.utc)
        return raw_val.astimezone(timezone.utc)
    raw_str = str(raw_val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            dt = datetime.strptime(raw_str, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def prune_expired_sessions(limit: int = 1000) -> int:
    """Safe, bounded cleanup of expired and revoked session records from user_sessions.
    Deletes sessions where:
    - Absolute expiration has passed: expires_at < NOW(UTC)
    - Session was created longer ago than absolute lifetime: created_at < (NOW(UTC) - SESSION_ABSOLUTE_TIMEOUT_SECONDS)
    - Inactivity timeout has passed: COALESCE(last_activity_at, last_activity, created_at) < (NOW(UTC) - SESSION_IDLE_TIMEOUT_SECONDS)
    - Session was revoked more than 24 hours ago: revoked_at < (NOW(UTC) - 86400s)
    Preserves all active sessions for all tenants.
    Uses indexes and bounds deletion with LIMIT to avoid lock contention.
    """
    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%d %H:%M:%S")
    idle_cutoff = (now_utc - timedelta(seconds=SESSION_IDLE_TIMEOUT_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")
    abs_cutoff = (now_utc - timedelta(seconds=SESSION_ABSOLUTE_TIMEOUT_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")
    revoked_cutoff = (now_utc - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    cursor = conn.cursor()
    total_deleted = 0
    try:
        is_mysql = os.environ.get("USE_MYSQL", "false").lower() in ("true", "1")
        if is_mysql:
            cursor.execute("""
                DELETE FROM user_sessions 
                WHERE (expires_at < %s)
                   OR (created_at < %s)
                   OR (COALESCE(last_activity_at, last_activity, created_at) < %s)
                   OR (revoked_at IS NOT NULL AND revoked_at < %s)
                LIMIT %s
            """, (now_str, abs_cutoff, idle_cutoff, revoked_cutoff, limit))
        else:
            cursor.execute("""
                DELETE FROM user_sessions 
                WHERE token IN (
                    SELECT token FROM user_sessions
                    WHERE (expires_at < ?)
                       OR (created_at < ?)
                       OR (COALESCE(last_activity_at, last_activity, created_at) < ?)
                       OR (revoked_at IS NOT NULL AND revoked_at < ?)
                    LIMIT ?
                )
            """, (now_str, abs_cutoff, idle_cutoff, revoked_cutoff, limit))
        total_deleted = cursor.rowcount
        conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.warning("Error pruning expired sessions: %s", e)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return max(0, total_deleted)


def create_user_session(cursor, user_id: int) -> str:
    """Generate a cryptographically secure session token and store in user_sessions.
    Initializes UTC timestamps for created_at, expires_at (absolute timeout: 7 days),
    last_activity, and last_activity_at (idle timeout baseline: 30 minutes).
    """
    now_dt = datetime.now(timezone.utc)
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    expires_at = (now_dt + timedelta(seconds=SESSION_ABSOLUTE_TIMEOUT_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")
    last_activity = now_str
    last_activity_at = now_str

    token = secrets.token_urlsafe(32)
    csrf_tok = generate_session_csrf_token(token)
    cursor.execute("""
    INSERT INTO user_sessions (token, user_id, created_at, expires_at, last_activity, last_activity_at, revoked_at, csrf_token)
    VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
    """, (token, user_id, now_str, expires_at, last_activity, last_activity_at, csrf_tok))
    return token


def get_authenticated_user(request: Request) -> dict:
    """Dependency: Extract session token from cookie (or fallback Bearer header), validate and return user.
    Enforces strict server-side session inactivity timeout (SESSION_IDLE_TIMEOUT_SECONDS)
    and absolute session timeout (SESSION_ABSOLUTE_TIMEOUT_SECONDS) stored in MySQL.
    Enforces strict CSRF token validation on all state-changing requests authenticated via cookies.
    Fails closed (HTTP 503) if database connection is unavailable.
    """
    cookie_token = request.cookies.get("session_token")
    auth_via_cookie = bool(cookie_token)
    token = cookie_token

    if not token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split("Bearer ", 1)[1].strip()
            auth_via_cookie = False

    if not token:
        raise HTTPException(status_code=401, detail="Unauthorized - authentication required")

    try:
        conn = get_db()
    except Exception as e:
        logger.critical("Database failure connecting for session authentication: %s", sanitize_sensitive_text(str(e)))
        raise HTTPException(
            status_code=503,
            detail="Authentication service is temporarily unavailable due to database maintenance. Please try again shortly.",
            headers={"Retry-After": "30"}
        )

    cursor = conn.cursor()
    try:
        cursor.execute("""
        SELECT s.token, s.user_id, s.created_at, s.expires_at, s.last_activity, s.last_activity_at, s.revoked_at, s.csrf_token,
               u.id, u.name, u.email, u.company, u.biz_type, u.is_active
        FROM user_sessions s
        JOIN users u ON s.user_id = u.id
        WHERE s.token = ?
        """, (token.strip(),))
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=401, detail="Unauthorized - invalid session")

        row_dict = dict(row)

        # 1. Check revoked status
        if row_dict.get("revoked_at"):
            raise HTTPException(status_code=401, detail="Unauthorized - session has been revoked")

        # 2. Check account active status
        if row_dict.get("is_active") == 0:
            raise HTTPException(status_code=401, detail="Unauthorized - account disabled")

        # 3. Check absolute session expiration
        now_utc = datetime.now(timezone.utc)
        now_str = now_utc.strftime("%Y-%m-%d %H:%M:%S")
        idle_cutoff_utc = now_utc - timedelta(seconds=SESSION_IDLE_TIMEOUT_SECONDS)
        idle_cutoff_str = idle_cutoff_utc.strftime("%Y-%m-%d %H:%M:%S")
        absolute_cutoff_utc = now_utc - timedelta(seconds=SESSION_ABSOLUTE_TIMEOUT_SECONDS)
        absolute_cutoff_str = absolute_cutoff_utc.strftime("%Y-%m-%d %H:%M:%S")

        expires_at_dt = parse_session_timestamp(row_dict.get("expires_at"))
        created_at_dt = parse_session_timestamp(row_dict.get("created_at"))

        if expires_at_dt and now_utc >= expires_at_dt:
            logger.warning("Session reached absolute expiration date (user_id=%s, expires_at=%s)", row_dict["id"], expires_at_dt)
            try:
                cursor.execute("UPDATE user_sessions SET revoked_at = ? WHERE token = ? AND revoked_at IS NULL", (now_str, token.strip()))
                conn.commit()
            except Exception:
                pass
            raise HTTPException(status_code=401, detail="Unauthorized - session has reached maximum absolute lifetime")

        if created_at_dt and created_at_dt < absolute_cutoff_utc:
            logger.warning("Session reached absolute timeout from created_at (user_id=%s, elapsed=%.1fs, max=%ds)",
                           row_dict["id"], (now_utc - created_at_dt).total_seconds(), SESSION_ABSOLUTE_TIMEOUT_SECONDS)
            try:
                cursor.execute("UPDATE user_sessions SET revoked_at = ? WHERE token = ? AND revoked_at IS NULL", (now_str, token.strip()))
                conn.commit()
            except Exception:
                pass
            raise HTTPException(status_code=401, detail="Unauthorized - session has reached maximum absolute lifetime")

        # 4. Check inactivity / idle expiration
        last_act_raw = row_dict.get("last_activity_at") or row_dict.get("last_activity") or row_dict.get("created_at")
        last_act_dt = parse_session_timestamp(last_act_raw)
        if last_act_dt and last_act_dt < idle_cutoff_utc:
            logger.warning("Session expired due to inactivity (user_id=%s, idle=%.1fs, max=%ds)",
                           row_dict["id"], (now_utc - last_act_dt).total_seconds(), SESSION_IDLE_TIMEOUT_SECONDS)
            try:
                cursor.execute("UPDATE user_sessions SET revoked_at = ? WHERE token = ? AND revoked_at IS NULL", (now_str, token.strip()))
                conn.commit()
            except Exception:
                pass
            raise HTTPException(status_code=401, detail="Unauthorized - session expired due to inactivity")

        # 5. Secure CSRF token bound to this specific session (supports safe rotation via SECRET_KEY_PREVIOUS)
        stored_csrf = row_dict.get("csrf_token") or ""
        expected_csrf = stored_csrf or generate_session_csrf_token(token.strip())

        # Enforce CSRF protection on state-changing requests authenticated through cookies
        if auth_via_cookie and request.method in ("POST", "PUT", "DELETE", "PATCH"):
            csrf_header = request.headers.get("X-CSRF-Token") or request.headers.get("X-XSRF-Token")
            if not csrf_header or not csrf_header.strip():
                logger.warning(
                    "CSRF validation failed: missing X-CSRF-Token header on %s %s (user_id=%s)",
                    request.method, request.url.path, row_dict["id"]
                )
                raise HTTPException(
                    status_code=403,
                    detail="CSRF token missing. A valid X-CSRF-Token request header is required for cookie-authenticated state-changing requests."
                )

            if not verify_session_csrf_token(token.strip(), csrf_header.strip(), stored_csrf or None):
                logger.warning(
                    "CSRF validation failed: mismatched X-CSRF-Token header on %s %s (user_id=%s)",
                    request.method, request.url.path, row_dict["id"]
                )
                raise HTTPException(
                    status_code=403,
                    detail="Invalid or mismatched CSRF token. Request rejected."
                )

        # 6. Genuine User Activity Tracking (SEC-11)
        # Background polling, health checks, and passive endpoints MUST NOT extend idle deadlines.
        if not is_passive_request(request):
            should_update = False
            if not last_act_dt:
                should_update = True
            elif (now_utc - last_act_dt).total_seconds() >= SESSION_TOUCH_INTERVAL_SECONDS:
                should_update = True

            if should_update:
                try:
                    # Race-safe atomic update in MySQL:
                    # 1. Session must be active (revoked_at IS NULL)
                    # 2. Absolute expiration must not have passed (expires_at > now_str)
                    # 3. Creation must be within absolute lifetime (created_at >= absolute_cutoff_str)
                    # 4. Most recent activity must NOT be older than idle timeout (idle_cutoff_str)
                    # 5. Monotonic update: last_activity_at must be NULL or strictly older than now_str
                    cursor.execute("""
                        UPDATE user_sessions
                        SET last_activity = ?, last_activity_at = ?
                        WHERE token = ?
                          AND revoked_at IS NULL
                          AND expires_at > ?
                          AND created_at >= ?
                          AND COALESCE(last_activity_at, last_activity, created_at) >= ?
                          AND (last_activity_at IS NULL OR last_activity_at < ?)
                    """, (now_str, now_str, token.strip(), now_str, absolute_cutoff_str, idle_cutoff_str, now_str))
                    conn.commit()

                    if cursor.rowcount == 0:
                        # Row was not updated. Verify whether it was due to benign concurrency
                        # (another concurrent worker already touched with a newer/equal timestamp)
                        # or because the session expired/revoked concurrently.
                        cursor.execute("""
                            SELECT revoked_at, expires_at, created_at, last_activity, last_activity_at
                            FROM user_sessions WHERE token = ?
                        """, (token.strip(),))
                        chk = cursor.fetchone()
                        if not chk:
                            raise HTTPException(status_code=401, detail="Unauthorized - invalid session")
                        chk_dict = dict(chk)
                        if chk_dict.get("revoked_at"):
                            raise HTTPException(status_code=401, detail="Unauthorized - session has been revoked")

                        chk_exp = parse_session_timestamp(chk_dict.get("expires_at"))
                        chk_created = parse_session_timestamp(chk_dict.get("created_at"))
                        if (chk_exp and now_utc >= chk_exp) or (chk_created and chk_created < absolute_cutoff_utc):
                            raise HTTPException(status_code=401, detail="Unauthorized - session has reached maximum absolute lifetime")

                        chk_last = parse_session_timestamp(chk_dict.get("last_activity_at") or chk_dict.get("last_activity") or chk_dict.get("created_at"))
                        if chk_last and chk_last < idle_cutoff_utc:
                            raise HTTPException(status_code=401, detail="Unauthorized - session expired due to inactivity")
                except HTTPException:
                    raise
                except Exception as e:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    logger.warning("Failed to persist session activity update: %s", e)

        return {
            "id": row_dict["id"],
            "name": row_dict["name"],
            "email": row_dict["email"],
            "company": row_dict["company"] or "",
            "biz_type": row_dict["biz_type"] or "E-commerce",
            "session_token": token.strip(),
            "csrf_token": expected_csrf,
            "auth_via_cookie": auth_via_cookie
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.critical("Database failure during session authentication: %s", sanitize_sensitive_text(str(e)))
        raise HTTPException(
            status_code=503,
            detail="Authentication service is temporarily unavailable due to database maintenance. Please try again shortly.",
            headers={"Retry-After": "30"}
        )
    finally:
        try:
            conn.close()
        except Exception:
            pass


class LogoutRequest(BaseModel):
    token: Optional[str] = None


# ============================================================
# AUTHENTICATION & USER MANAGEMENT APIS
# ============================================================

@app.get("/api/auth/csrf")
def get_csrf_token(request: Request, response: Response):
    """Issue a fresh CSRF token stored in a readable cookie and JSON response."""
    session_token = request.cookies.get("session_token")
    if session_token:
        clean_tok = session_token.strip()
        token = generate_session_csrf_token(clean_tok)
        # Preserve an active session's rotation-bound CSRF token when rotating keys smoothly
        prev_keys = get_previous_secret_keys()
        if prev_keys:
            try:
                conn = get_db()
                cur = conn.cursor()
                cur.execute(
                    "SELECT csrf_token FROM user_sessions WHERE token = ? AND revoked_at IS NULL",
                    (clean_tok,)
                )
                row = cur.fetchone()
                conn.close()
                stored_c = (dict(row).get("csrf_token") or "") if row else ""
                if stored_c and any(
                    hmac.compare_digest(stored_c, generate_session_csrf_token(clean_tok, pk))
                    for pk in prev_keys
                ):
                    token = stored_c
            except Exception:
                pass
    else:
        token = generate_preauth_csrf_token()

    response.set_cookie(
        key="csrf_token",
        value=token,
        httponly=False,
        samesite="lax",
        path="/",
        secure=SESSION_COOKIE_SECURE,
        max_age=7 * 86400
    )
    return {"csrf_token": token}


@app.get("/api/auth/rate-limit-status")
def get_rate_limit_status(
    request: Request,
    response: Response,
    email: Optional[str] = Query(default=None),
    user: dict = Depends(get_authenticated_user)
):
    """Secure, privacy-hardened rate-limit status endpoint (SEC-12).
    - Requires genuine authentication (HTTP 401 Unauthorized for unauthenticated callers).
    - Cross-account probing is strictly prohibited: callers can only inspect their own account.
    - If ?email= is supplied and does not match the authenticated user, returns HTTP 403 Forbidden.
    - Exposes only safe client-facing tier information without revealing internal counters,
      lockout states of other accounts, or brute-force tracking metrics.
    - Prohibits sensitive response caching with strict Cache-Control headers.
    """
    client_ip = get_client_ip(request)
    auth_email = user["email"].strip().lower()

    if email:
        clean_email = email.strip().lower()
        if clean_email != auth_email:
            logger.warning(
                "Cross-account rate-limit inspection blocked: user_id=%s (%s) attempted to query %s",
                user["id"], auth_email, clean_email
            )
            raise HTTPException(
                status_code=403,
                detail="Forbidden: Cross-account rate-limit inspection is strictly prohibited."
            )

    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["Pragma"] = "no-cache"

    rate_key = f"{client_ip}:{auth_email}"
    try:
        ip_status = login_limiter.get_status(client_ip, threshold=login_limiter.max_attempts_per_ip)
        key_status = login_limiter.get_status(rate_key, threshold=login_limiter.max_attempts_per_key)
        acc_global_status = login_limiter.get_status_account(auth_email)

        return {
            "ip": client_ip,
            "authenticated_email": auth_email,
            "ip_rate_limit": ip_status,
            "account_rate_limit": key_status,
            "account_distributed_rate_limit": acc_global_status,
        }
    except RateLimitStorageError as rse:
        logger.error("Rate limit storage error during status check: %s", rse)
        raise HTTPException(
            status_code=503,
            detail="Rate limit diagnostic service is temporarily unavailable. Please try again shortly.",
            headers={"Retry-After": "30"}
        )


@app.post("/api/auth/register")
@app.post("/api/auth/register/")
@app.post("/api/auth/signup")
@app.post("/api/auth/signup/")
def register_user(req: UserRegisterRequest, request: Request, response: Response):
    """
    Registers a new user account directly into SQLite without email OTP verification.
    Validates name, email, and password (>= 6 chars).
    Ensures email uniqueness, securely hashes the password with bcrypt,
    and initializes a clean private business workspace.
    """
    client_ip = get_client_ip(request)
    try:
        if signup_limiter.is_rate_limited(client_ip):
            wait_sec = signup_limiter.get_remaining_seconds(client_ip)
            raise HTTPException(
                status_code=429,
                detail=f"Too many registration attempts. Please try again in {max(1, wait_sec)} seconds.",
                headers={"Retry-After": str(max(1, wait_sec))}
            )
        signup_limiter.record_attempt(client_ip)
    except HTTPException:
        raise
    except RateLimitStorageError as rse:
        logger.critical("Rate limit storage unavailable during registration: %s. Enforcing fail-closed 503.", rse)
        raise HTTPException(
            status_code=503,
            detail="Registration service is temporarily unavailable due to database maintenance. Please try again shortly.",
            headers={"Retry-After": "30"}
        )

    clean_name = (req.name or "").strip()
    clean_email = (req.email or "").strip().lower()
    raw_password = req.password or ""
    clean_company = (req.company or "").strip() or f"{clean_name}'s Business"
    clean_biz = (req.biz_type or "").strip() or "General Business"

    if not clean_name:
        raise HTTPException(status_code=400, detail="Name is required.")
    if not clean_email or not EMAIL_REGEX.match(clean_email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = LOWER(?)", (clean_email,))
        existing = cursor.fetchone()

        if existing:
            raise HTTPException(status_code=400, detail="An account with this email already exists. Please sign in.")

        # Enforce SEC-04 strong password validation (length >= 12, common password blacklist, email/name pattern check)
        validate_strong_password(raw_password, email=clean_email, name=clean_name)

        hashed_pw = hash_password(raw_password)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
        INSERT INTO users (name, email, password_hash, company, biz_type, created_at, updated_at, is_active, is_verified)
        VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1)
        """, (clean_name, clean_email, hashed_pw, clean_company, clean_biz, now_str, now_str))
        user_id = cursor.lastrowid

        # Log initial welcome activity and notification for the new account's independent workspace
        log_activity(conn, user_id, "UserCheck", "Business workspace initialized.", "setup", "text-indigo-500")
        add_notification(conn, user_id, "ai", "Welcome to AI BizOps!", "Your private business workspace is ready. Add customers and products to begin.")

        conn.commit()
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except sqlite3.IntegrityError:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=400, detail="An account with this email already exists. Please sign in.")
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Unexpected error during registration for %s: %s", clean_email, sanitize_sensitive_text(str(e)))
        raise HTTPException(status_code=500, detail="An error occurred while creating your account. Please try again.")
    finally:
        try:
            conn.close()
        except Exception:
            pass

    csrf_tok = generate_csrf_token()
    response.set_cookie(
        key="csrf_token",
        value=csrf_tok,
        httponly=False,
        samesite="lax",
        path="/",
        secure=SESSION_COOKIE_SECURE,
        max_age=7 * 86400
    )

    return {
        "status": "success",
        "message": "Account created successfully.",
        "user": {
            "id": user_id,
            "name": clean_name,
            "email": clean_email,
            "company": clean_company,
            "biz_type": clean_biz
        }
    }


@app.post("/api/auth/login")
def login_user(req: UserLoginRequest, request: Request, response: Response):
    client_ip = get_client_ip(request)
    clean_email = (req.email or "").strip().lower()
    raw_password = req.password or ""

    if not clean_email:
        raise HTTPException(status_code=400, detail="Email address is required.")
    if not EMAIL_REGEX.match(clean_email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if not raw_password:
        raise HTTPException(status_code=400, detail="Password is required.")

    rate_key = f"{client_ip}:{clean_email}"
    try:
        if login_limiter.is_rate_limited_key(rate_key):
            remaining = login_limiter.get_remaining_seconds(rate_key)
            wait_min = max(1, remaining // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Please try again in {wait_min} minute{'s' if remaining > 60 else ''}.",
                headers={"Retry-After": str(max(1, remaining))}
            )
        if login_limiter.is_rate_limited_account(clean_email):
            remaining = login_limiter.get_remaining_seconds_account(clean_email)
            wait_min = max(1, remaining // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Please try again in {wait_min} minute{'s' if remaining > 60 else ''}.",
                headers={"Retry-After": str(max(1, remaining))}
            )
        if login_limiter.is_rate_limited_ip(client_ip):
            remaining = login_limiter.get_remaining_seconds(client_ip)
            wait_min = max(1, remaining // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Please try again in {wait_min} minute{'s' if remaining > 60 else ''}.",
                headers={"Retry-After": str(max(1, remaining))}
            )

        # Atomically register attempt to prevent concurrent race conditions
        acc_attempt = login_limiter.record_failure(rate_key)
        acc_global_attempt = login_limiter.record_account_failure(clean_email)
        ip_attempt = login_limiter.record_failure(client_ip)

        if acc_attempt > login_limiter.max_attempts_per_key:
            remaining = login_limiter.get_remaining_seconds(rate_key)
            wait_min = max(1, remaining // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Please try again in {wait_min} minute{'s' if remaining > 60 else ''}.",
                headers={"Retry-After": str(max(1, remaining))}
            )
        if acc_global_attempt > login_limiter.max_attempts_per_account:
            remaining = login_limiter.get_remaining_seconds_account(clean_email)
            wait_min = max(1, remaining // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Please try again in {wait_min} minute{'s' if remaining > 60 else ''}.",
                headers={"Retry-After": str(max(1, remaining))}
            )
        if ip_attempt > login_limiter.max_attempts_per_ip:
            remaining = login_limiter.get_remaining_seconds(client_ip)
            wait_min = max(1, remaining // 60)
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Please try again in {wait_min} minute{'s' if remaining > 60 else ''}.",
                headers={"Retry-After": str(max(1, remaining))}
            )
    except HTTPException:
        raise
    except RateLimitStorageError as rse:
        logger.critical("Rate limit storage unavailable during login: %s. Enforcing fail-closed 503.", rse)
        raise HTTPException(
            status_code=503,
            detail="Authentication service is temporarily unavailable due to database maintenance. Please try again shortly.",
            headers={"Retry-After": "30"}
        )

    # Retry loop with backoff for SQLite transient busy / lock conditions
    max_retries = 3
    for attempt in range(max_retries):
        try:
            conn = get_db()
        except Exception as e:
            logger.critical("Database failure connecting for login authentication: %s", e)
            raise HTTPException(
                status_code=503,
                detail="Authentication service is temporarily unavailable due to database maintenance. Please try again shortly.",
                headers={"Retry-After": "30"}
            )
        cursor = conn.cursor()
        try:
            cursor.execute("""
            SELECT id, name, email, password_hash, company, biz_type, is_active
            FROM users
            WHERE LOWER(email) = LOWER(?)
            """, (clean_email,))
            user_row = cursor.fetchone()

            if not user_row:
                dummy_verify_password(raw_password)
                raise HTTPException(status_code=401, detail="Invalid email or password.")

            user_dict = dict(user_row)
            stored_hash = user_dict.get("password_hash") or ""

            if not stored_hash:
                logger.warning(
                    "Login attempt for account %s has no password hash stored.",
                    clean_email
                )
                dummy_verify_password(raw_password)
                raise HTTPException(status_code=401, detail="Invalid email or password.")

            if not verify_password(raw_password, stored_hash):
                if not is_bcrypt_timing_equivalent_hash(stored_hash):
                    dummy_verify_password(raw_password)
                raise HTTPException(status_code=401, detail="Invalid email or password.")

            if user_dict.get("is_active") == 0:
                raise HTTPException(status_code=401, detail="Invalid email or password.")

            # Reset rate limiting counter on success
            login_limiter.reset(rate_key)
            login_limiter.reset(client_ip)
            login_limiter.reset_account(clean_email)

            # Upgrade legacy or non-current password hash cleanly into password_hash only
            if not is_current_password_hash(stored_hash, raw_password):
                new_hash = hash_password(raw_password)
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                cursor.execute(
                    "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                    (new_hash, now_str, user_dict["id"])
                )

            token = create_user_session(cursor, user_dict["id"])
            csrf_tok = generate_session_csrf_token(token)
            conn.commit()

            # Set HTTP-only session cookie
            response.set_cookie(
                key="session_token",
                value=token,
                httponly=True,
                samesite="lax",
                path="/",
                secure=SESSION_COOKIE_SECURE,
                max_age=SESSION_ABSOLUTE_TIMEOUT_SECONDS
            )
            # Set readable CSRF cookie
            response.set_cookie(
                key="csrf_token",
                value=csrf_tok,
                httponly=False,
                samesite="lax",
                path="/",
                secure=SESSION_COOKIE_SECURE,
                max_age=SESSION_ABSOLUTE_TIMEOUT_SECONDS
            )

            logger.info("User login successful: id=%s email=%s", user_dict["id"], clean_email)

            # Opportunistic internal session cleanup (bounded, non-blocking)
            try:
                prune_expired_sessions(limit=50)
            except Exception:
                pass

            return {
                "status": "success",
                "message": "Signed in successfully.",
                "user": {
                    "id": user_dict["id"],
                    "name": user_dict["name"],
                    "email": user_dict["email"],
                    "company": user_dict["company"] or "",
                    "biz_type": user_dict["biz_type"] or "E-commerce"
                },
                "csrf_token": csrf_tok
            }

        except HTTPException:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        except sqlite3.OperationalError as oe:
            try:
                conn.rollback()
            except Exception:
                pass
            is_locked = "locked" in str(oe).lower() or "busy" in str(oe).lower()
            if is_locked and attempt < max_retries - 1:
                logger.warning(
                    "Database busy during login for %s (attempt %d/%d). Retrying...",
                    clean_email, attempt + 1, max_retries
                )
                time.sleep(0.05 * (2 ** attempt))
                continue
            logger.error("Database operational error during login for %s: %s", clean_email, sanitize_sensitive_text(str(oe)))
            raise HTTPException(
                status_code=503,
                detail="Database is momentarily busy. Please try again in a few seconds."
            )
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            logger.error("Unexpected error during login for %s: %s", clean_email, sanitize_sensitive_text(str(e)))
            raise HTTPException(
                status_code=500,
                detail="An unexpected error occurred while processing your sign-in. Please try again."
            )
        finally:
            try:
                conn.close()
            except Exception:
                pass


@app.get("/api/auth/me")
def get_current_user_me(response: Response, user: dict = Depends(get_authenticated_user)):
    csrf_tok = user.get("csrf_token") or (generate_session_csrf_token(user.get("session_token", "")) if user.get("session_token") else "")
    if csrf_tok:
        response.set_cookie(
            key="csrf_token",
            value=csrf_tok,
            httponly=False,
            samesite="lax",
            path="/",
            secure=SESSION_COOKIE_SECURE,
            max_age=7 * 86400
        )
    return {
        "status": "success",
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "company": user.get("company", ""),
        "biz_type": user.get("biz_type", ""),
        "csrf_token": csrf_tok,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "company": user.get("company", ""),
            "biz_type": user.get("biz_type", "")
        }
    }


@app.get("/api/settings")
def get_user_settings(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        settings_data, schema_ready = _load_user_settings_bundle(cursor, user["id"])
        return {
            **settings_data,
            "settings_schema_ready": schema_ready,
            "company_profile_supported": True,
            "persistence_supported": schema_ready,
            "migration_notice": (
                None
                if schema_ready
                else "Extended settings storage requires pending database migration (010_user_settings_persistence)."
            ),
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.put("/api/settings")
def update_user_settings(payload: UserSettingsUpdateRequest, user: dict = Depends(get_authenticated_user)):
    updates = payload.dict(exclude_unset=True)
    section = str(updates.pop("section", "all") or "all").strip().lower()

    # Validate individual fields strictly before touching the database
    if "name" in updates:
        clean_name = (updates["name"] or "").strip()
        if not clean_name:
            raise HTTPException(status_code=422, detail="Full name cannot be empty.")
        updates["name"] = clean_name

    if "company" in updates:
        clean_company = (updates["company"] or "").strip()
        if not clean_company:
            raise HTTPException(status_code=422, detail="Company name cannot be empty.")
        updates["company"] = clean_company

    if "biz_type" in updates:
        updates["biz_type"] = (updates["biz_type"] or "").strip() or "Business Operations"

    if "website" in updates:
        clean_site = (updates["website"] or "").strip()
        if clean_site:
            lower_site = clean_site.lower()
            if lower_site.startswith(("javascript:", "data:", "vbscript:")) or not _SETTINGS_WEBSITE_RE.match(clean_site):
                raise HTTPException(status_code=422, detail="Please enter a valid company website domain or URL (e.g. https://company.com).")
        updates["website"] = clean_site

    if "country" in updates:
        clean_country = (updates["country"] or "").strip()
        if not clean_country:
            raise HTTPException(status_code=422, detail="Country cannot be empty.")
        updates["country"] = clean_country

    if "phone" in updates:
        clean_phone = (updates["phone"] or "").strip()
        if clean_phone and not _SETTINGS_PHONE_RE.match(clean_phone):
            raise HTTPException(status_code=422, detail="Please enter a valid phone number (digits, +, spaces, dashes).")
        updates["phone"] = clean_phone

    if "job_title" in updates:
        updates["job_title"] = (updates["job_title"] or "").strip()

    if "theme" in updates:
        clean_theme = (updates["theme"] or "").strip().lower()
        if clean_theme not in _SETTINGS_ALLOWED_THEMES:
            raise HTTPException(status_code=422, detail="Invalid theme. Allowed values: light, dark, system.")
        updates["theme"] = clean_theme

    if "accent_color" in updates:
        clean_accent = (updates["accent_color"] or "").strip().lower()
        if clean_accent not in _SETTINGS_ALLOWED_ACCENTS:
            raise HTTPException(status_code=422, detail="Unsupported accent color selection.")
        updates["accent_color"] = clean_accent

    if "default_page_size" in updates and updates["default_page_size"] is not None:
        if int(updates["default_page_size"]) not in _SETTINGS_ALLOWED_PAGE_SIZES:
            raise HTTPException(status_code=422, detail="Default page size must be 10, 25, 50, or 100.")
        updates["default_page_size"] = int(updates["default_page_size"])

    conn = get_db()
    cursor = conn.cursor()
    try:
        current, schema_ready = _load_user_settings_bundle(cursor, user["id"])
        touches_extended = any(k in updates for k in _SETTINGS_EXTENDED_FIELDS) or section in (
            "appearance",
            "notifications",
            "ai",
            "company",
            "profile",
        )
        if not schema_ready and touches_extended:
            raise HTTPException(
                status_code=503,
                detail="Settings cannot be saved yet because required database migration (010_user_settings_persistence) has not been applied.",
            )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        next_state = {**current, **updates}

        cursor.execute("""
            UPDATE users
            SET name = ?, company = ?, biz_type = ?, updated_at = ?
            WHERE id = ?
        """, (
            next_state["name"],
            next_state["company"],
            next_state["biz_type"],
            now_str,
            user["id"],
        ))

        if schema_ready:
            cursor.execute("SELECT id FROM user_settings WHERE user_id = ?", (user["id"],))
            existing_settings = cursor.fetchone()
            vals = (
                next_state["website"],
                next_state["country"],
                next_state["phone"],
                next_state["job_title"],
                next_state["theme"],
                next_state["accent_color"],
                1 if next_state["compact_mode"] else 0,
                1 if next_state["notify_inventory_alerts"] else 0,
                1 if next_state["notify_invoice_events"] else 0,
                1 if next_state["notify_ai_insights"] else 0,
                1 if next_state["ai_proactive_insights"] else 0,
                1 if next_state["ai_action_suggestions"] else 0,
                int(next_state["default_page_size"]),
                now_str,
            )
            if existing_settings:
                cursor.execute("""
                    UPDATE user_settings SET
                        website = ?, country = ?, phone = ?, job_title = ?, theme = ?, accent_color = ?,
                        compact_mode = ?, notify_inventory_alerts = ?, notify_invoice_events = ?,
                        notify_ai_insights = ?, ai_proactive_insights = ?, ai_action_suggestions = ?,
                        default_page_size = ?, updated_at = ?
                    WHERE user_id = ?
                """, (*vals, user["id"]))
            else:
                cursor.execute("""
                    INSERT INTO user_settings (
                        user_id, website, country, phone, job_title, theme, accent_color,
                        compact_mode, notify_inventory_alerts, notify_invoice_events,
                        notify_ai_insights, ai_proactive_insights, ai_action_suggestions,
                        default_page_size, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (user["id"], *vals))

        log_activity(conn, user["id"], "Settings", "Updated account and workspace settings", "settings", "text-indigo-500")
        conn.commit()

        saved_bundle, saved_ready = _load_user_settings_bundle(cursor, user["id"])
        return {
            "status": "success",
            **saved_bundle,
            "settings_schema_ready": saved_ready,
            "persistence_supported": saved_ready,
            "user": {
                "id": user["id"],
                "name": saved_bundle["name"],
                "email": saved_bundle["email"],
                "company": saved_bundle["company"],
                "biz_type": saved_bundle["biz_type"],
            },
        }
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Failed updating settings for user_id=%s: %s", user["id"], exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to save account settings.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/auth/logout")
def logout_user(request: Request, response: Response):
    cookie_token = request.cookies.get("session_token")
    auth_via_cookie = bool(cookie_token)
    token = cookie_token
    if not token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split("Bearer ", 1)[1].strip()

    if token:
        # Validate CSRF token if request is authenticated through cookies
        if auth_via_cookie:
            csrf_header = request.headers.get("X-CSRF-Token") or request.headers.get("X-XSRF-Token")
            if not csrf_header or not csrf_header.strip():
                raise HTTPException(
                    status_code=403,
                    detail="CSRF token missing. A valid X-CSRF-Token request header is required for logout."
                )
            if not verify_session_csrf_token(token.strip(), csrf_header.strip()):
                raise HTTPException(
                    status_code=403,
                    detail="Invalid or mismatched CSRF token. Logout rejected."
                )

        conn = get_db()
        cursor = conn.cursor()
        try:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("UPDATE user_sessions SET revoked_at = ? WHERE token = ?", (now_str, token.strip()))
            cursor.execute("DELETE FROM user_sessions WHERE token = ?", (token.strip(),))
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            logger.warning("Error during logout session deletion: %s", e)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    response.delete_cookie(
        key="session_token",
        path="/",
        httponly=True,
        samesite="lax",
        secure=SESSION_COOKIE_SECURE
    )
    response.delete_cookie(
        key="csrf_token",
        path="/",
        httponly=False,
        samesite="lax",
        secure=SESSION_COOKIE_SECURE
    )

    return {"status": "success", "message": "Logged out successfully"}


@app.get("/api/auth/session-status")
def get_session_status(request: Request, user: dict = Depends(get_authenticated_user)):
    """Passive session status endpoint.
    Returns remaining idle and absolute lifetime without extending the session activity timestamp.
    """
    now_utc = datetime.now(timezone.utc)
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT created_at, expires_at, last_activity, last_activity_at, revoked_at
            FROM user_sessions
            WHERE token = ?
        """, (user["session_token"],))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Unauthorized - invalid session")
        row_dict = dict(row)
        created_at_dt = parse_session_timestamp(row_dict.get("created_at"))
        expires_at_dt = parse_session_timestamp(row_dict.get("expires_at"))
        last_act_dt = parse_session_timestamp(row_dict.get("last_activity_at") or row_dict.get("last_activity"))

        if not last_act_dt:
            last_act_dt = created_at_dt or now_utc

        idle_remaining = max(0, int(SESSION_IDLE_TIMEOUT_SECONDS - (now_utc - last_act_dt).total_seconds()))
        abs_remaining = max(0, int((expires_at_dt - now_utc).total_seconds())) if expires_at_dt else SESSION_ABSOLUTE_TIMEOUT_SECONDS
        if created_at_dt:
            created_abs = max(0, int(SESSION_ABSOLUTE_TIMEOUT_SECONDS - (now_utc - created_at_dt).total_seconds()))
            abs_remaining = min(abs_remaining, created_abs)
        remaining = min(idle_remaining, abs_remaining)

        return {
            "authenticated": True,
            "user_id": user["id"],
            "idle_timeout_seconds": SESSION_IDLE_TIMEOUT_SECONDS,
            "absolute_timeout_seconds": SESSION_ABSOLUTE_TIMEOUT_SECONDS,
            "warning_seconds": SESSION_WARNING_SECONDS,
            "idle_remaining_seconds": idle_remaining,
            "absolute_remaining_seconds": abs_remaining,
            "remaining_seconds": remaining,
            "should_warn": remaining <= SESSION_WARNING_SECONDS
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/auth/session-extend")
def extend_session(request: Request, response: Response, user: dict = Depends(get_authenticated_user)):
    """Explicitly extend the session inactivity timeout following genuine user confirmation.
    Requires an authenticated active session and valid CSRF token.
    Enforces that already-expired or revoked sessions cannot be extended.
    Cannot extend a session beyond its absolute expiration.
    Rate-limited to prevent automated renewal abuse.
    """
    session_extend_limiter.check_and_record(user["id"])
    now_utc = datetime.now(timezone.utc)
    now_str = now_utc.strftime("%Y-%m-%d %H:%M:%S")
    idle_cutoff_utc = now_utc - timedelta(seconds=SESSION_IDLE_TIMEOUT_SECONDS)
    idle_cutoff_str = idle_cutoff_utc.strftime("%Y-%m-%d %H:%M:%S")
    absolute_cutoff_utc = now_utc - timedelta(seconds=SESSION_ABSOLUTE_TIMEOUT_SECONDS)
    absolute_cutoff_str = absolute_cutoff_utc.strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    cursor = conn.cursor()
    try:
        # Atomic extension: only succeeds if unrevoked, unexpired (absolute & created), and currently active within idle deadline
        cursor.execute("""
            UPDATE user_sessions
            SET last_activity = ?, last_activity_at = ?
            WHERE token = ?
              AND revoked_at IS NULL
              AND expires_at > ?
              AND created_at >= ?
              AND COALESCE(last_activity_at, last_activity, created_at) >= ?
        """, (now_str, now_str, user["session_token"], now_str, absolute_cutoff_str, idle_cutoff_str))
        conn.commit()

        if cursor.rowcount == 0:
            cursor.execute("""
                SELECT revoked_at, expires_at, created_at, last_activity_at, last_activity
                FROM user_sessions WHERE token = ?
            """, (user["session_token"],))
            chk = cursor.fetchone()
            if not chk:
                raise HTTPException(status_code=401, detail="Unauthorized - invalid session")
            chk_dict = dict(chk)
            if chk_dict.get("revoked_at"):
                raise HTTPException(status_code=401, detail="Unauthorized - session has been revoked")

            chk_exp = parse_session_timestamp(chk_dict.get("expires_at"))
            chk_created = parse_session_timestamp(chk_dict.get("created_at"))
            if (chk_exp and now_utc >= chk_exp) or (chk_created and chk_created < absolute_cutoff_utc):
                raise HTTPException(status_code=401, detail="Unauthorized - session has reached maximum absolute lifetime")

            chk_last = parse_session_timestamp(chk_dict.get("last_activity_at") or chk_dict.get("last_activity") or chk_dict.get("created_at"))
            if chk_last and chk_last < idle_cutoff_utc:
                raise HTTPException(status_code=401, detail="Unauthorized - session expired due to inactivity")

            raise HTTPException(status_code=401, detail="Unauthorized - session could not be renewed")

        # Determine remaining times
        cursor.execute("SELECT expires_at, created_at FROM user_sessions WHERE token = ?", (user["session_token"],))
        sess = cursor.fetchone()
        sess_dict = dict(sess) if sess else {}
        expires_at_dt = parse_session_timestamp(sess_dict.get("expires_at"))
        created_at_dt = parse_session_timestamp(sess_dict.get("created_at"))

        abs_deadline = expires_at_dt
        if created_at_dt:
            cand = created_at_dt + timedelta(seconds=SESSION_ABSOLUTE_TIMEOUT_SECONDS)
            if not abs_deadline or cand < abs_deadline:
                abs_deadline = cand

        idle_remaining = SESSION_IDLE_TIMEOUT_SECONDS
        abs_remaining = max(0, int((abs_deadline - now_utc).total_seconds())) if abs_deadline else SESSION_ABSOLUTE_TIMEOUT_SECONDS
        remaining = min(idle_remaining, abs_remaining)

        return {
            "status": "success",
            "message": "Session activity successfully extended.",
            "idle_timeout_seconds": SESSION_IDLE_TIMEOUT_SECONDS,
            "idle_remaining_seconds": idle_remaining,
            "absolute_remaining_seconds": abs_remaining,
            "remaining_seconds": remaining,
            "warning_seconds": SESSION_WARNING_SECONDS
        }
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/auth/session-cleanup")
def cleanup_sessions_endpoint(
    request: Request,
    limit: int = Query(default=1000, ge=1, le=10000)
):
    """Administrative / background maintenance endpoint to prune expired sessions.
    Security controls (SEC-14 hardened):
    - Fail-closed disabled whenever no valid >=32-char ADMIN_API_KEY is configured.
    - Ordinary business accounts cannot execute global session maintenance (HTTP 403 Forbidden).
    - Constant-time hmac.compare_digest verification against configured ADMIN_API_KEY.
    - If a browser session_token cookie is present, enforces valid session and CSRF header.
    - Preserves administrative rate limiting and active user sessions across all tenants.
    """
    admin_key = request.headers.get("X-Admin-Key", "").strip()

    cookie_token = request.cookies.get("session_token")
    auth_header = request.headers.get("Authorization")
    has_user_auth = bool(cookie_token or (auth_header and auth_header.startswith("Bearer ")))

    if has_user_auth and not admin_key:
        raise HTTPException(
            status_code=403,
            detail="Forbidden: Administrative privilege required. Ordinary business accounts cannot execute global session maintenance."
        )

    configured_admin_key = get_configured_admin_api_key()
    if not configured_admin_key:
        if has_user_auth:
            raise HTTPException(
                status_code=403,
                detail="Forbidden: Administrative maintenance is disabled."
            )
        raise HTTPException(
            status_code=503,
            detail="Administrative maintenance endpoint is disabled: no valid administrative key configured."
        )

    if not admin_key:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: Administrative authentication required via X-Admin-Key."
        )

    if not hmac.compare_digest(admin_key.encode("utf-8"), configured_admin_key.encode("utf-8")):
        raise HTTPException(
            status_code=403,
            detail="Forbidden: Invalid administrative key."
        )

    # Preserve session authentication & CSRF protection if request carries session cookie
    if cookie_token:
        get_authenticated_user(request)

    # Rate limiting for administrative cleanup
    session_cleanup_limiter.check_and_record("admin_maintenance")

    pruned = prune_expired_sessions(limit=limit)
    return {
        "status": "success",
        "message": "Expired sessions pruned successfully",
        "pruned_sessions": pruned
    }






# ============================================================
# 1. CUSTOMERS APIS (MULTI-TENANT)
# ============================================================

@app.get("/api/customers")
def get_customers(
    limit: int = Query(default=100, ge=1, le=500, description="Maximum number of customer records to return"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    user: dict = Depends(get_authenticated_user)
):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM customers WHERE user_id = ? ORDER BY id ASC LIMIT ? OFFSET ?", (user["id"], limit, offset))
        rows = [dict(r) for r in cursor.fetchall()]
        return rows
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/customers")
def create_customer(customer: CustomerCreate, user: dict = Depends(get_authenticated_user)):
    if not customer.name or not customer.name.strip():
        raise HTTPException(status_code=400, detail="Customer name is required.")
    if not customer.email or not customer.email.strip() or "@" not in customer.email:
        raise HTTPException(status_code=400, detail="A valid customer email address is required.")
    if not customer.company or not customer.company.strip():
        raise HTTPException(status_code=400, detail="Customer company name is required.")

    conn = get_db()
    cursor = conn.cursor()
    try:
        joined_date = customer.joined or datetime.now().strftime("%b %Y")

        # Calculate churn score from model
        churn_prob = 0
        try:
            model = churn_bundle["model"]
            features = churn_bundle["features"]
            avg_val = customer.average_order_value or (customer.total_spend / max(1, customer.orders))
            input_data = pd.DataFrame(
                [[
                    customer.orders,
                    customer.total_spend,
                    customer.days_since_last_purchase,
                    customer.support_tickets,
                    customer.complaints,
                    avg_val
                ]],
                columns=features
            )
            churn_prob = round(float(model.predict_proba(input_data)[0][1]) * 100)
        except Exception:
            churn_prob = 15

        cursor.execute("""
        INSERT INTO customers (
            user_id, name, email, company, status, ltv, total_spend, orders, joined,
            churn, days_since_last_purchase, support_tickets, complaints, average_order_value
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user["id"], customer.name, customer.email, customer.company, customer.status,
            customer.ltv, customer.total_spend, customer.orders, joined_date,
            churn_prob, customer.days_since_last_purchase, customer.support_tickets,
            customer.complaints, customer.average_order_value or 0.0
        ))
        new_id = cursor.lastrowid

        log_activity(conn, user["id"], "Users", f"Added customer: {customer.name} ({customer.company})", "customer", "text-blue-500")

        conn.commit()
        cursor.execute("SELECT * FROM customers WHERE id = ? AND user_id = ?", (new_id, user["id"]))
        created = dict(cursor.fetchone())
        return created
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.put("/api/customers/{customer_id}")
def update_customer(customer_id: int, update: CustomerUpdate, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM customers WHERE id = ? AND user_id = ?", (customer_id, user["id"]))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Customer not found")

    current = dict(existing)
    update_data = update.dict(exclude_unset=True)
    for k, v in update_data.items():
        if v is not None:
            current[k] = v

    # Re-calculate churn probability
    try:
        model = churn_bundle["model"]
        features = churn_bundle["features"]
        avg_val = current.get("average_order_value") or (current.get("total_spend", 0) / max(1, current.get("orders", 1)))
        input_data = pd.DataFrame(
            [[
                current.get("orders", 1),
                current.get("total_spend", 0),
                current.get("days_since_last_purchase", 10),
                current.get("support_tickets", 0),
                current.get("complaints", 0),
                avg_val
            ]],
            columns=features
        )
        current["churn"] = round(float(model.predict_proba(input_data)[0][1]) * 100)
    except Exception:
        pass

    cursor.execute("""
    UPDATE customers SET
        name = ?, email = ?, company = ?, status = ?, ltv = ?, total_spend = ?,
        orders = ?, churn = ?, days_since_last_purchase = ?, support_tickets = ?,
        complaints = ?, average_order_value = ?
    WHERE id = ? AND user_id = ?
    """, (
        current["name"], current["email"], current["company"], current["status"],
        current["ltv"], current["total_spend"], current["orders"], current["churn"],
        current["days_since_last_purchase"], current["support_tickets"],
        current["complaints"], current.get("average_order_value", 0.0), customer_id, user["id"]
    ))
    conn.commit()
    cursor.execute("SELECT * FROM customers WHERE id = ? AND user_id = ?", (customer_id, user["id"]))
    updated = dict(cursor.fetchone())
    conn.close()
    return updated


def _delete_guarded_financial_entity(
    entity_table: str,
    entity_id: int,
    user_id: int,
    ref_count_sql: str,
    not_found_detail: str,
    conflict_detail: str,
    activity_icon: str,
    activity_prefix: str,
    activity_category: str,
) -> dict:
    """Safely deletes a customer or product only if unreferenced by invoices/line items (HTTP 409 on link)."""
    conn = get_db()
    cursor = conn.cursor()
    lock_clause = " FOR UPDATE" if is_mysql_mode() else ""
    try:
        if not is_mysql_mode():
            cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            f"SELECT id, name FROM {entity_table} WHERE id = ? AND user_id = ?{lock_clause}",
            (entity_id, user_id),
        )
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail=not_found_detail)

        cursor.execute(ref_count_sql, (user_id, entity_id))
        ref_count = int((cursor.fetchone() or [0])[0] or 0)
        if ref_count > 0:
            raise HTTPException(status_code=409, detail=conflict_detail)

        cursor.execute(f"DELETE FROM {entity_table} WHERE id = ? AND user_id = ?", (entity_id, user_id))
        log_activity(conn, user_id, activity_icon, f"{activity_prefix}: {existing['name']}", activity_category, "text-rose-500")
        conn.commit()
        return {"status": "success", "deleted_id": entity_id}
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except sqlite3.IntegrityError:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=409, detail=conflict_detail)
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Failed deleting %s id=%s: %s", entity_table, entity_id, exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to delete record.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.delete("/api/customers/{customer_id}")
def delete_customer(customer_id: int, user: dict = Depends(get_authenticated_user)):
    return _delete_guarded_financial_entity(
        entity_table="customers",
        entity_id=customer_id,
        user_id=user["id"],
        ref_count_sql="SELECT COUNT(*) FROM invoices WHERE user_id = ? AND customer_id = ?",
        not_found_detail="Customer not found",
        conflict_detail="Cannot delete customer because they are linked to existing invoices.",
        activity_icon="UserX",
        activity_prefix="Removed customer",
        activity_category="customer",
    )


@app.post("/api/customers/{customer_id}/churn")
def predict_customer_churn_by_id(customer_id: int, user: dict = Depends(get_authenticated_user)):
    churn_limiter.check_and_record(user["id"])
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM customers WHERE id = ? AND user_id = ?", (customer_id, user["id"]))
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Customer not found")

    cust = dict(row)
    try:
        orders = int(cust.get("orders") or 0)
    except (ValueError, TypeError):
        orders = 0

    raw_spend = cust.get("total_spend")
    if raw_spend is None or raw_spend == 0 or raw_spend == 0.0 or raw_spend == "0":
        raw_ltv = cust.get("ltv")
        if raw_ltv:
            clean_ltv = re.sub(r"[^\d.]", "", str(raw_ltv))
            total_spend = float(clean_ltv) if clean_ltv else 0.0
        else:
            total_spend = 0.0
    else:
        try:
            if isinstance(raw_spend, str):
                clean_spend = re.sub(r"[^\d.]", "", raw_spend)
                total_spend = float(clean_spend) if clean_spend else 0.0
            else:
                total_spend = float(raw_spend)
        except (ValueError, TypeError):
            total_spend = 0.0

    # Handle insufficient historical data
    if orders <= 0 and total_spend <= 0:
        conn.close()
        return {
            "customer_id": customer_id,
            "name": cust["name"],
            "has_prediction": False,
            "risk": "UNKNOWN",
            "churn_probability": None,
            "message": "Not enough data for prediction (new customer with no transaction history)",
            "recommendation": "Customer has no historical transactions. Engage customer to initiate first order.",
            "model_metrics": churn_bundle.get("metrics")
        }

    model = churn_bundle["model"]
    features = churn_bundle["features"]
    try:
        avg_val = float(cust.get("average_order_value") or 0.0)
    except (ValueError, TypeError):
        avg_val = 0.0
    if avg_val <= 0 and orders > 0:
        avg_val = total_spend / orders

    try:
        days_since = int(cust.get("days_since_last_purchase") or 15)
    except (ValueError, TypeError):
        days_since = 15

    try:
        support_tickets = int(cust.get("support_tickets") or 0)
    except (ValueError, TypeError):
        support_tickets = 0

    try:
        complaints = int(cust.get("complaints") or 0)
    except (ValueError, TypeError):
        complaints = 0

    input_data = pd.DataFrame(
        [[
            orders,
            total_spend,
            days_since,
            support_tickets,
            complaints,
            avg_val
        ]],
        columns=features
    )
    prob = round(float(model.predict_proba(input_data)[0][1]) * 100, 1)

    if prob >= 70:
        risk = "HIGH"
        recommendation = "High churn risk detected. Assign a dedicated Customer Success Manager and extend a personalized retention offer."
    elif prob >= 35:
        risk = "MEDIUM"
        recommendation = "Moderate churn risk. Schedule an engagement check-in and share updated offerings."
    else:
        risk = "LOW"
        recommendation = "Customer engagement is healthy. Continue standard communication."

    cursor.execute("UPDATE customers SET churn = ? WHERE id = ? AND user_id = ?", (int(prob), customer_id, user["id"]))
    conn.commit()
    conn.close()

    return {
        "customer_id": customer_id,
        "name": cust["name"],
        "has_prediction": True,
        "churn_probability": prob,
        "risk": risk,
        "recommendation": recommendation,
        "model_metrics": churn_bundle.get("metrics")
    }


# Standalone ML Churn Endpoint
@app.post("/api/predict/churn")
def predict_churn(request: ChurnRequest, user: dict = Depends(get_authenticated_user)):
    churn_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="ml_churn", user_id=user["id"], op_name="churn prediction") as guard:
        def _calc():
            model = churn_bundle["model"]
            features = churn_bundle["features"]
            input_data = pd.DataFrame(
                [[
                    request.total_orders,
                    request.total_spend,
                    request.days_since_last_purchase,
                    request.support_tickets,
                    request.complaints,
                    request.average_order_value
                ]],
                columns=features
            )
            probability = round(float(model.predict_proba(input_data)[0][1]) * 100, 2)

            if probability >= 75:
                risk = "HIGH"
                recommendation = "Contact the customer immediately and offer a personalized retention campaign."
            elif probability >= 45:
                risk = "MEDIUM"
                recommendation = "Monitor the customer and run a personalized engagement campaign."
            else:
                risk = "LOW"
                recommendation = "Customer appears stable. Continue normal engagement."

            return {
                "churn_probability": probability,
                "risk": risk,
                "recommendation": recommendation
            }
        return run_with_execution_timeout(_calc, timeout_seconds=30.0, op_name="churn prediction", guard=guard)


# ============================================================
# 2. EMPLOYEES APIS (MULTI-TENANT)
# ============================================================

@app.get("/api/employees")
def get_employees(
    limit: int = Query(default=100, ge=1, le=500, description="Maximum number of employee records to return"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    user: dict = Depends(get_authenticated_user)
):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM employees WHERE user_id = ? ORDER BY id ASC LIMIT ? OFFSET ?", (user["id"], limit, offset))
        rows = [dict(r) for r in cursor.fetchall()]
        return rows
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/employees")
def create_employee(emp: EmployeeCreate, user: dict = Depends(get_authenticated_user)):
    if not emp.name or not emp.name.strip():
        raise HTTPException(status_code=400, detail="Employee name is required.")
    if not emp.role or not emp.role.strip():
        raise HTTPException(status_code=400, detail="Employee role is required.")
    if emp.attendance is not None and (emp.attendance < 0 or emp.attendance > 100):
        raise HTTPException(status_code=400, detail="Attendance must be between 0 and 100%.")
    if emp.performance is not None and (emp.performance < 0 or emp.performance > 100):
        raise HTTPException(status_code=400, detail="Performance must be between 0 and 100%.")
    conn = get_db()
    cursor = conn.cursor()
    try:
        joined_date = emp.joined or datetime.now().strftime("%b %Y")
        cursor.execute("""
        INSERT INTO employees (user_id, name, role, dept, salary, status, attendance, performance, joined)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user["id"], emp.name, emp.role, emp.dept, emp.salary, emp.status,
            emp.attendance, emp.performance, joined_date
        ))
        new_id = cursor.lastrowid
        log_activity(conn, user["id"], "UserCheck", f"Onboarded employee: {emp.name} ({emp.role})", "employee", "text-purple-500")
        conn.commit()
        cursor.execute("SELECT * FROM employees WHERE id = ? AND user_id = ?", (new_id, user["id"]))
        created = dict(cursor.fetchone())
        return created
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.put("/api/employees/{emp_id}")
def update_employee(emp_id: int, emp: EmployeeUpdate, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM employees WHERE id = ? AND user_id = ?", (emp_id, user["id"]))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Employee not found")

    current = dict(existing)
    for k, v in emp.dict(exclude_unset=True).items():
        if v is not None:
            current[k] = v

    cursor.execute("""
    UPDATE employees SET
        name = ?, role = ?, dept = ?, salary = ?, status = ?,
        attendance = ?, performance = ?
    WHERE id = ? AND user_id = ?
    """, (
        current["name"], current["role"], current["dept"], current["salary"],
        current["status"], current["attendance"], current["performance"], emp_id, user["id"]
    ))
    conn.commit()
    cursor.execute("SELECT * FROM employees WHERE id = ? AND user_id = ?", (emp_id, user["id"]))
    updated = dict(cursor.fetchone())
    conn.close()
    return updated


@app.delete("/api/employees/{emp_id}")
def delete_employee(emp_id: int, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name FROM employees WHERE id = ? AND user_id = ?", (emp_id, user["id"]))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Employee not found")

    cursor.execute("DELETE FROM employees WHERE id = ? AND user_id = ?", (emp_id, user["id"]))
    log_activity(conn, user["id"], "UserMinus", f"Removed employee record: {existing['name']}", "employee", "text-rose-500")
    conn.commit()
    conn.close()
    return {"status": "success", "deleted_id": emp_id}


# ============================================================
# 3. INVENTORY & PRODUCTS APIS (MULTI-TENANT)
# ============================================================

@app.get("/api/inventory")
def get_inventory(
    limit: int = Query(default=100, ge=1, le=500, description="Maximum number of products to return"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    user: dict = Depends(get_authenticated_user)
):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM products WHERE user_id = ? ORDER BY id ASC LIMIT ? OFFSET ?", (user["id"], limit, offset))
        rows = [dict(r) for r in cursor.fetchall()]
        return rows
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _compute_product_status(stock: int, reorder: int) -> str:
    """Derive consistent stock health status from stock quantity and reorder threshold."""
    if stock <= 0:
        return "Out of Stock"
    if stock <= reorder * 0.3:
        return "Critical"
    if stock <= reorder:
        return "Low Stock"
    return "In Stock"


def _emit_stock_notification_if_needed(
    conn,
    user_id: int,
    product_name: str,
    stock: int,
    reorder: int,
    status: str,
    context_detail: str,
) -> None:
    """Emit a consistent inventory notification when a product enters a low/critical/out-of-stock state."""
    if status == "In Stock":
        return
    add_notification(
        conn,
        user_id,
        "inventory",
        f"{status}: {product_name}",
        context_detail,
    )


def _validate_product_fields(name: Optional[str], sku: Optional[str], stock: int, reorder: int) -> str:
    """Validate required product fields and return normalized trimmed SKU."""
    if not name or not name.strip():
        raise HTTPException(status_code=400, detail="Product name is required.")
    if not sku or not sku.strip():
        raise HTTPException(status_code=400, detail="Product SKU is required.")
    if stock < 0:
        raise HTTPException(status_code=400, detail="Product stock cannot be negative.")
    if reorder < 0:
        raise HTTPException(status_code=400, detail="Product reorder level cannot be negative.")
    return sku.strip()


def _resolve_product_price_num(price_str: Optional[str], explicit_num: Optional[float] = None) -> float:
    """Resolve numeric product price from explicit price_num or formatted currency text."""
    if explicit_num is not None and float(explicit_num) > 0:
        return float(explicit_num)
    cleaned = (
        str(price_str or "")
        .replace("₹", "")
        .replace("$", "")
        .replace(",", "")
        .replace("/mo", "")
        .strip()
    )
    if not cleaned:
        return 0.0
    val = _quantize_money(_to_decimal(cleaned, "0.00"))
    return max(0.0, float(val))


def _check_tenant_sku_conflict(cursor, user_id: int, clean_sku: str, exclude_id: Optional[int] = None) -> None:
    """Raise HTTP 409 Conflict if normalized SKU already exists within the authenticated tenant."""
    if exclude_id is None:
        cursor.execute(
            "SELECT id FROM products WHERE user_id = ? AND LOWER(TRIM(sku)) = LOWER(?)",
            (user_id, clean_sku),
        )
    else:
        cursor.execute(
            "SELECT id FROM products WHERE user_id = ? AND LOWER(TRIM(sku)) = LOWER(?) AND id != ?",
            (user_id, clean_sku, exclude_id),
        )
    if cursor.fetchone():
        raise HTTPException(status_code=409, detail="A product with this SKU already exists in your inventory.")


@app.post("/api/inventory")
def create_product(prod: ProductCreate, user: dict = Depends(get_authenticated_user)):
    clean_sku = _validate_product_fields(prod.name, prod.sku, prod.stock, prod.reorder)
    computed_status = _compute_product_status(prod.stock, prod.reorder)
    resolved_price_num = _resolve_product_price_num(prod.price, prod.price_num)
    conn = get_db()
    cursor = conn.cursor()
    try:
        _check_tenant_sku_conflict(cursor, user["id"], clean_sku)

        cursor.execute("""
        INSERT INTO products (
            user_id, name, sku, category, stock, reorder, price, price_num,
            status, trend, avg_daily_demand, trend_factor, promotion_factor
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user["id"], prod.name.strip(), clean_sku, prod.category, prod.stock, prod.reorder,
            prod.price, resolved_price_num, computed_status, prod.trend,
            prod.avg_daily_demand, prod.trend_factor, prod.promotion_factor
        ))
        new_id = cursor.lastrowid
        _emit_stock_notification_if_needed(
            conn,
            user["id"],
            prod.name.strip(),
            prod.stock,
            prod.reorder,
            computed_status,
            f"Initial stock is {prod.stock} unit(s) (reorder level: {prod.reorder}).",
        )
        log_activity(conn, user["id"], "Package", f"Cataloged product: {prod.name.strip()} ({clean_sku})", "inventory", "text-emerald-500")
        conn.commit()
        cursor.execute("SELECT * FROM products WHERE id = ? AND user_id = ?", (new_id, user["id"]))
        created = dict(cursor.fetchone())
        return created
    except HTTPException:
        raise
    except sqlite3.IntegrityError:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=409, detail="A product with this SKU already exists in your inventory.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.put("/api/inventory/{product_id}")
def update_product(product_id: int, prod: ProductUpdate, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM products WHERE id = ? AND user_id = ?", (product_id, user["id"]))
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Product not found")

        current = dict(existing)
        for k, v in prod.dict(exclude_unset=True).items():
            if v is not None:
                current[k] = v

        clean_sku = _validate_product_fields(
            current.get("name"),
            current.get("sku"),
            int(current["stock"]),
            int(current["reorder"]),
        )
        if clean_sku.lower() != str(existing["sku"]).strip().lower():
            _check_tenant_sku_conflict(cursor, user["id"], clean_sku, exclude_id=product_id)
        current["name"] = str(current["name"]).strip()
        current["sku"] = clean_sku
        current["status"] = _compute_product_status(int(current["stock"]), int(current["reorder"]))
        if prod.price is not None and prod.price_num is None:
            current["price_num"] = _resolve_product_price_num(current.get("price"), None)
        else:
            current["price_num"] = _resolve_product_price_num(current.get("price"), current.get("price_num"))

        cursor.execute("""
        UPDATE products SET
            name = ?, sku = ?, category = ?, stock = ?, reorder = ?,
            price = ?, price_num = ?, status = ?, trend = ?,
            avg_daily_demand = ?, trend_factor = ?, promotion_factor = ?
        WHERE id = ? AND user_id = ?
        """, (
            current["name"], current["sku"], current["category"], current["stock"],
            current["reorder"], current["price"], current["price_num"], current["status"],
            current["trend"], current["avg_daily_demand"], current["trend_factor"],
            current["promotion_factor"], product_id, user["id"]
        ))
        if current["status"] != "In Stock" and (
            int(current["stock"]) != int(existing["stock"])
            or int(current["reorder"]) != int(existing["reorder"])
            or existing["status"] == "In Stock"
        ):
            _emit_stock_notification_if_needed(
                conn,
                user["id"],
                current["name"],
                int(current["stock"]),
                int(current["reorder"]),
                current["status"],
                f"Stock updated to {current['stock']} unit(s) (reorder level: {current['reorder']}).",
            )
        conn.commit()
        cursor.execute("SELECT * FROM products WHERE id = ? AND user_id = ?", (product_id, user["id"]))
        updated = dict(cursor.fetchone())
        return updated
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except sqlite3.IntegrityError:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=409, detail="A product with this SKU already exists in your inventory.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.delete("/api/inventory/{product_id}")
def delete_product(product_id: int, user: dict = Depends(get_authenticated_user)):
    return _delete_guarded_financial_entity(
        entity_table="products",
        entity_id=product_id,
        user_id=user["id"],
        ref_count_sql="SELECT COUNT(*) FROM invoice_items WHERE user_id = ? AND product_id = ?",
        not_found_detail="Product not found",
        conflict_detail="Cannot delete product because it is referenced by existing invoices.",
        activity_icon="Trash2",
        activity_prefix="Deleted product",
        activity_category="inventory",
    )


@app.post("/api/inventory/{product_id}/restock")
def restock_product(product_id: int, quantity: int = Query(default=50, ge=1), user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE id = ? AND user_id = ?", (product_id, user["id"]))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")

    row = dict(existing)
    new_stock = row["stock"] + quantity
    new_status = _compute_product_status(new_stock, int(row["reorder"]))

    cursor.execute("UPDATE products SET stock = ?, status = ? WHERE id = ? AND user_id = ?", (new_stock, new_status, product_id, user["id"]))
    _emit_stock_notification_if_needed(
        conn,
        user["id"],
        row["name"],
        new_stock,
        int(row["reorder"]),
        new_status,
        f"Stock after restock is {new_stock} unit(s) (reorder level: {row['reorder']}).",
    )
    log_activity(conn, user["id"], "RefreshCw", f"Restocked {quantity} units for {row['name']} (new stock: {new_stock})", "inventory", "text-teal-500")
    conn.commit()
    cursor.execute("SELECT * FROM products WHERE id = ? AND user_id = ?", (product_id, user["id"]))
    updated = dict(cursor.fetchone())
    conn.close()
    return updated


@app.post("/api/inventory/{product_id}/forecast")
def forecast_product_demand_by_id(product_id: int, user: dict = Depends(get_authenticated_user)):
    inventory_limiter.check_and_record(user["id"])
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE id = ? AND user_id = ?", (product_id, user["id"]))
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")

    p = dict(row)
    daily_demand = float(p.get("avg_daily_demand") or 0.0)
    stock = int(p.get("stock") or 0)

    # Handle insufficient historical sales velocity
    if daily_demand <= 0 and stock <= 0:
        conn.close()
        return {
            "product_id": product_id,
            "name": p["name"],
            "has_prediction": False,
            "message": "Not enough data for prediction (no sales velocity recorded for this product)",
            "stockout_risk": "UNKNOWN",
            "predicted_demand_7_days": None,
            "predicted_demand_30_days": None,
            "recommended_reorder": 0,
            "recommendation": "Record catalog sales to calibrate product turnover and demand forecasting.",
            "model_metrics": inventory_bundle.get("metrics")
        }

    model = inventory_bundle["model"]
    features = inventory_bundle["features"]
    input_data = pd.DataFrame(
        [[
            max(0.1, daily_demand),
            float(p.get("trend_factor") or 0.05),
            float(p.get("promotion_factor") or 0.0)
        ]],
        columns=features
    )
    pred_30 = max(0, float(model.predict(input_data)[0]))
    pred_7 = round((pred_30 / 30) * 7, 1)
    current_stock = p["stock"]
    reorder_level = p["reorder"]

    if current_stock < pred_7 or current_stock <= 3:
        risk = "HIGH"
        reorder_qty = max(0, round(pred_7 * 1.5 - current_stock))
        rec = f"Critical stockout risk within {max(1, round(current_stock / max(0.1, p['avg_daily_demand'])))} days. Reorder {reorder_qty} units immediately."
    elif current_stock <= reorder_level:
        risk = "MEDIUM"
        reorder_qty = max(0, round(pred_7 * 0.8))
        rec = f"Inventory low. Reorder ~{reorder_qty} units within the next week."
    else:
        risk = "LOW"
        reorder_qty = 0
        rec = "Inventory levels are healthy. Next scheduled review in ~3 weeks."

    conn.close()
    return {
        "product_id": product_id,
        "name": p["name"],
        "has_prediction": True,
        "current_stock": current_stock,
        "reorder_level": reorder_level,
        "predicted_demand_7_days": pred_7,
        "predicted_demand_30_days": round(pred_30, 1),
        "stockout_risk": risk,
        "recommended_reorder": reorder_qty,
        "recommendation": rec,
        "model_metrics": inventory_bundle.get("metrics")
    }


# Standalone ML Inventory Demand Prediction
@app.post("/api/predict/inventory")
def predict_inventory(request: InventoryRequest, user: dict = Depends(get_authenticated_user)):
    inventory_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="ml_inv", user_id=user["id"], op_name="inventory forecasting") as guard:
        def _calc():
            model = inventory_bundle["model"]
            features = inventory_bundle["features"]
            input_data = pd.DataFrame(
                [[
                    request.avg_daily_demand,
                    request.trend,
                    request.promotion_factor
                ]],
                columns=features
            )
            predicted_30_days = max(0, float(model.predict(input_data)[0]))
            predicted_7_days = round((predicted_30_days / 30) * 7, 2)

            if request.current_stock < predicted_7_days:
                risk = "HIGH"
                reorder_quantity = max(0, round(predicted_7_days * 1.2 - request.current_stock))
                recommendation = "Stock is likely to be insufficient. Reorder immediately."
            elif request.current_stock <= request.reorder_level:
                risk = "MEDIUM"
                reorder_quantity = max(0, round(predicted_7_days * 0.5))
                recommendation = "Inventory may become low. Consider reordering."
            else:
                risk = "LOW"
                reorder_quantity = 0
                recommendation = "Current inventory appears sufficient."

            return {
                "predicted_demand_7_days": predicted_7_days,
                "predicted_demand_30_days": round(predicted_30_days, 2),
                "stockout_risk": risk,
                "recommended_reorder": reorder_quantity,
                "recommendation": recommendation
            }
        return run_with_execution_timeout(_calc, timeout_seconds=30.0, op_name="inventory forecasting", guard=guard)


# ============================================================
# 4. INVOICES APIS (MULTI-TENANT & ATOMIC STOCK DEDUCTION)
# ============================================================

_INVOICE_NUMBER_REGEX = re.compile(r"^[A-Za-z0-9\-_/. ]{1,64}$")
_ALLOWED_INVOICE_STATUSES = {
    "paid": "Paid",
    "pending": "Pending",
    "overdue": "Overdue",
    "draft": "Draft",
    "cancelled": "Cancelled",
}


def _generate_server_invoice_id() -> str:
    """Generate a globally unique, non-sequential server-side internal invoice PK."""
    return f"inv_{uuid.uuid4().hex}"


def _normalize_invoice_status(raw_status: Optional[str]) -> str:
    """Validate and canonicalize invoice status or raise HTTP 422."""
    val = (raw_status if raw_status is not None else "Pending").strip().lower()
    if val not in _ALLOWED_INVOICE_STATUSES:
        raise HTTPException(
            status_code=422,
            detail="Invalid invoice status. Allowed values: Paid, Pending, Overdue, Draft, Cancelled."
        )
    return _ALLOWED_INVOICE_STATUSES[val]


def _validate_invoice_number(raw_number: Optional[str]) -> Optional[str]:
    """Validate optional business-facing invoice number or raise HTTP 422."""
    if raw_number is None:
        return None
    clean = raw_number.strip()
    if not clean:
        raise HTTPException(status_code=422, detail="Invoice number cannot be blank whitespace.")
    if not _INVOICE_NUMBER_REGEX.match(clean):
        raise HTTPException(
            status_code=422,
            detail="Invalid invoice number format. Use 1-64 alphanumeric, dash, underscore, dot, or slash characters."
        )
    return clean


def _fetch_invoice_with_items(cursor, invoice_id: str, user_id: int) -> Optional[dict]:
    """Fetch a single tenant-owned invoice and its line items, normalizing invoice_number."""
    cursor.execute("SELECT * FROM invoices WHERE id = ? AND user_id = ?", (invoice_id, user_id))
    row = cursor.fetchone()
    if not row:
        return None
    inv_data = dict(row)
    inv_data["invoice_number"] = inv_data.get("invoice_number") or inv_data["id"]
    cursor.execute("SELECT * FROM invoice_items WHERE invoice_id = ? AND user_id = ?", (invoice_id, user_id))
    inv_data["line_items"] = [dict(item) for item in cursor.fetchall()]
    return inv_data


def _allocate_tenant_invoice_number(cursor, user_id: int) -> str:
    """Concurrency-safe atomic per-tenant sequential business invoice number generator.
    Locks the tenant row in invoice_sequences (InnoDB FOR UPDATE) to eliminate races and
    prevent reuse of issued/deleted invoice numbers across concurrent requests and workers.
    """
    is_mysql = is_mysql_mode()
    lock_clause = " FOR UPDATE" if is_mysql else ""

    cursor.execute(f"SELECT last_number FROM invoice_sequences WHERE user_id = ?{lock_clause}", (user_id,))
    seq_row = cursor.fetchone()

    if not seq_row:
        # First invoice for this tenant under sequence tracking: seed from any historical rows safely
        cursor.execute("SELECT id, invoice_number FROM invoices WHERE user_id = ?", (user_id,))
        existing_rows = cursor.fetchall()
        seed_val = len(existing_rows)
        for r in existing_rows:
            r_dict = dict(r)
            num_str = str(r_dict.get("invoice_number") or r_dict.get("id") or "")
            m = re.search(r"(\d+)$", num_str.strip())
            if m:
                seed_val = max(seed_val, int(m.group(1)))

        if is_mysql:
            cursor.execute(
                "INSERT IGNORE INTO invoice_sequences (user_id, last_number) VALUES (?, ?)",
                (user_id, seed_val)
            )
        else:
            cursor.execute(
                "INSERT OR IGNORE INTO invoice_sequences (user_id, last_number) VALUES (?, ?)",
                (user_id, seed_val)
            )
        cursor.execute(f"SELECT last_number FROM invoice_sequences WHERE user_id = ?{lock_clause}", (user_id,))
        seq_row = cursor.fetchone()

    current_num = int(dict(seq_row)["last_number"]) if seq_row else 0
    candidate_num = current_num + 1
    year_str = datetime.now(timezone.utc).strftime("%Y")

    while True:
        candidate_str = f"INV-{year_str}-{candidate_num:03d}"
        cursor.execute(
            "SELECT 1 FROM invoices WHERE user_id = ? AND (invoice_number = ? OR id = ?)",
            (user_id, candidate_str, candidate_str)
        )
        if not cursor.fetchone():
            break
        candidate_num += 1

    now_utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "UPDATE invoice_sequences SET last_number = ?, updated_at = ? WHERE user_id = ?",
        (candidate_num, now_utc_str, user_id)
    )
    return candidate_str


@app.get("/api/invoices")
def get_invoices(
    limit: int = Query(default=100, ge=1, le=500, description="Maximum number of invoices to return"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    user: dict = Depends(get_authenticated_user)
):
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM invoices WHERE user_id = ? ORDER BY created_at DESC, issued DESC, id DESC LIMIT ? OFFSET ?",
            (user["id"], limit, offset)
        )
        rows = [dict(r) for r in cursor.fetchall()]

        if rows:
            inv_ids = [row["id"] for row in rows]
            placeholders = ", ".join("?" for _ in inv_ids)
            cursor.execute(
                f"SELECT * FROM invoice_items WHERE user_id = ? AND invoice_id IN ({placeholders})",
                tuple([user["id"]] + inv_ids),
            )
            items_by_inv: Dict[str, list] = {}
            for item in cursor.fetchall():
                item_dict = dict(item)
                items_by_inv.setdefault(item_dict["invoice_id"], []).append(item_dict)
            for row in rows:
                row["invoice_number"] = row.get("invoice_number") or row["id"]
                row["line_items"] = items_by_inv.get(row["id"], [])

        return rows
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.get("/api/invoices/{invoice_id}")
def get_invoice(invoice_id: str, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    try:
        cursor = conn.cursor()
        inv_data = _fetch_invoice_with_items(cursor, invoice_id, user["id"])
        if not inv_data:
            raise HTTPException(status_code=404, detail="Invoice not found")
        return inv_data
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _to_decimal(val: Any, default: str = "0.00") -> Decimal:
    """Safely convert numeric/string inputs to Decimal without falsy zero coercion."""
    if val is None or val == "":
        return Decimal(default)
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(default)


def _quantize_money(val: Decimal) -> Decimal:
    """Round monetary Decimal values to 2 decimal places using HALF_UP."""
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _format_rate_label(rate: Decimal) -> str:
    """Format tax percentage concisely without dropping non-integer rates."""
    if rate == rate.to_integral_value():
        return str(int(rate))
    return format(rate.normalize(), "f")


def generate_invoice_pdf_bytes(inv: dict, line_items: list, customer: dict = None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595.3, height=841.9)  # Standard A4 (points)

    PRIMARY = (0.20, 0.28, 0.60)       # Indigo
    DARK_TEXT = (0.09, 0.12, 0.18)     # Slate 900
    MUTED_TEXT = (0.45, 0.50, 0.58)    # Slate 500
    BORDER_COLOR = (0.88, 0.90, 0.94)  # Slate 200
    BG_LIGHT = (0.97, 0.98, 1.00)      # Soft Indigo tint

    # 1. Top Decorative Brand Banner
    page.draw_rect(pymupdf.Rect(40, 40, 555.3, 115), color=None, fill=BG_LIGHT)
    page.draw_line(pymupdf.Point(40, 115), pymupdf.Point(555.3, 115), color=PRIMARY, width=2.0)

    # Brand / Company
    page.insert_text((55, 68), "AI BUSINESS OPERATIONS COPILOT", fontsize=15, fontname="hebo", color=PRIMARY)
    page.insert_text((55, 84), "Enterprise Cloud, AI & Business Automation Suite", fontsize=9, fontname="helv", color=MUTED_TEXT)
    page.insert_text((55, 98), "GSTIN: 06AAACB1234D1Z9  |  billing@bizops.in  |  Tel: +91 124 456 7890", fontsize=8, fontname="helv", color=MUTED_TEXT)

    # Invoice Title & Number
    display_inv_num = inv.get("invoice_number") or inv.get("id", "N/A")
    page.insert_text((410, 68), "TAX INVOICE", fontsize=16, fontname="hebo", color=PRIMARY)
    page.insert_text((410, 84), f"Invoice #: {display_inv_num}", fontsize=10, fontname="hebo", color=DARK_TEXT)

    # Status Badge
    raw_status = (inv.get("status") or "PENDING").upper()
    status_color = (0.05, 0.55, 0.35) if raw_status == "PAID" else (0.85, 0.45, 0.05) if raw_status == "PENDING" else (0.85, 0.15, 0.20)
    page.draw_rect(pymupdf.Rect(410, 90, 480, 106), color=status_color, fill=None, width=1.0)
    page.insert_text((420, 102), raw_status, fontsize=8, fontname="hebo", color=status_color)

    # 2. Details Section (Billed To & Meta)
    page.insert_text((55, 140), "BILLED TO (CUSTOMER)", fontsize=9, fontname="hebo", color=MUTED_TEXT)
    client_name = inv.get("client") or "Valued Customer"
    page.insert_text((55, 156), client_name, fontsize=12, fontname="hebo", color=DARK_TEXT)

    curr_y = 172
    if customer:
        if customer.get("company") and customer.get("company") != client_name:
            page.insert_text((55, curr_y), str(customer.get("company")), fontsize=9, fontname="helv", color=MUTED_TEXT)
            curr_y += 14
        if customer.get("email"):
            page.insert_text((55, curr_y), f"Email: {customer.get('email')}", fontsize=9, fontname="helv", color=MUTED_TEXT)
            curr_y += 14
        if customer.get("phone"):
            page.insert_text((55, curr_y), f"Phone: {customer.get('phone')}", fontsize=9, fontname="helv", color=MUTED_TEXT)
            curr_y += 14

    # Meta Details (Right)
    page.insert_text((370, 140), "INVOICE DETAILS", fontsize=9, fontname="hebo", color=MUTED_TEXT)
    page.insert_text((370, 156), f"Issue Date:  {inv.get('issued') or 'N/A'}", fontsize=9, fontname="helv", color=DARK_TEXT)
    page.insert_text((370, 170), f"Due Date:    {inv.get('due') or 'N/A'}", fontsize=9, fontname="helv", color=DARK_TEXT)
    page.insert_text((370, 184), "Currency:    INR (Indian Rupees)", fontsize=9, fontname="helv", color=DARK_TEXT)

    # 3. Line Items Table
    table_top = max(215, curr_y + 20)
    page.draw_rect(pymupdf.Rect(40, table_top, 555.3, table_top + 24), color=None, fill=(0.94, 0.95, 0.98))
    page.draw_line(pymupdf.Point(40, table_top + 24), pymupdf.Point(555.3, table_top + 24), color=PRIMARY, width=1.0)

    page.insert_text((55, table_top + 16), "#", fontsize=9, fontname="hebo", color=PRIMARY)
    page.insert_text((85, table_top + 16), "ITEM DESCRIPTION", fontsize=9, fontname="hebo", color=PRIMARY)
    page.insert_text((330, table_top + 16), "QTY", fontsize=9, fontname="hebo", color=PRIMARY)
    page.insert_text((385, table_top + 16), "UNIT PRICE (INR)", fontsize=9, fontname="hebo", color=PRIMARY)
    page.insert_text((475, table_top + 16), "TOTAL (INR)", fontsize=9, fontname="hebo", color=PRIMARY)

    row_y = table_top + 24
    fallback_unit = float(_quantize_money(_to_decimal(inv.get("amount_num"), "0.00"))) if inv.get("amount_num") is not None else 0.0
    items_to_render = line_items if line_items else [
        {"product_name": inv.get("items") or "Business Operations Services", "quantity": 1, "unit_price": fallback_unit, "line_total": fallback_unit}
    ]

    for idx, item in enumerate(items_to_render, start=1):
        bg = (0.99, 0.99, 1.0) if idx % 2 == 0 else (1.0, 1.0, 1.0)
        page.draw_rect(pymupdf.Rect(40, row_y, 555.3, row_y + 24), color=None, fill=bg)
        page.draw_line(pymupdf.Point(40, row_y + 24), pymupdf.Point(555.3, row_y + 24), color=BORDER_COLOR, width=0.5)

        name = str(item.get("product_name") or "Product/Service")[:38]
        qty_dec = _to_decimal(item.get("quantity"), "1") if item.get("quantity") is not None else Decimal("1")
        qty = str(int(qty_dec)) if qty_dec == qty_dec.to_integral_value() else str(qty_dec)
        unit_dec = _quantize_money(_to_decimal(item.get("unit_price"), "0.00"))
        tot_dec = (
            _quantize_money(_to_decimal(item.get("line_total"), "0.00"))
            if item.get("line_total") is not None
            else _quantize_money(unit_dec * qty_dec)
        )

        page.insert_text((55, row_y + 16), str(idx), fontsize=9, fontname="helv", color=MUTED_TEXT)
        page.insert_text((85, row_y + 16), name, fontsize=9, fontname="helv", color=DARK_TEXT)
        page.insert_text((335, row_y + 16), qty, fontsize=9, fontname="helv", color=DARK_TEXT)
        page.insert_text((385, row_y + 16), f"INR {float(unit_dec):,.2f}", fontsize=9, fontname="helv", color=DARK_TEXT)
        page.insert_text((475, row_y + 16), f"INR {float(tot_dec):,.2f}", fontsize=9, fontname="hebo", color=DARK_TEXT)

        row_y += 24

    # 4. Totals Box (Decimal precision, distinguishing explicit 0% tax from None)
    totals_top = row_y + 20
    box_left = 330
    box_right = 555.3

    raw_sub = inv.get("subtotal")
    subtotal_dec = _quantize_money(_to_decimal(raw_sub, "0.00")) if raw_sub is not None else Decimal("0.00")
    if subtotal_dec <= Decimal("0.00"):
        subtotal_dec = sum(
            (
                _quantize_money(_to_decimal(it.get("line_total"), "0.00"))
                if it.get("line_total") is not None
                else _quantize_money(
                    _to_decimal(it.get("unit_price"), "0.00")
                    * (_to_decimal(it.get("quantity"), "1") if it.get("quantity") is not None else Decimal("1"))
                )
                for it in items_to_render
            ),
            Decimal("0.00"),
        )
    if subtotal_dec <= Decimal("0.00") and inv.get("amount_num") is not None:
        subtotal_dec = max(Decimal("0.00"), _quantize_money(_to_decimal(inv.get("amount_num"), "0.00")))

    raw_tax = inv.get("tax")
    tax_rate_dec = _to_decimal(raw_tax, "0.00") if raw_tax is not None else Decimal("0.00")
    tax_val_dec = (
        _quantize_money(subtotal_dec * (tax_rate_dec / Decimal("100")))
        if tax_rate_dec > Decimal("0.00")
        else Decimal("0.00")
    )
    raw_discount = inv.get("discount")
    discount_dec = _quantize_money(_to_decimal(raw_discount, "0.00")) if raw_discount is not None else Decimal("0.00")
    computed_total_dec = max(Decimal("0.00"), _quantize_money(subtotal_dec + tax_val_dec - discount_dec))
    grand_total_dec = (
        max(Decimal("0.00"), _quantize_money(_to_decimal(inv.get("amount_num"), "0.00")))
        if inv.get("amount_num") is not None
        else computed_total_dec
    )

    page.draw_rect(pymupdf.Rect(box_left, totals_top, box_right, totals_top + 80), color=BORDER_COLOR, fill=(0.98, 0.99, 1.0))
    page.insert_text((box_left + 15, totals_top + 18), "Subtotal:", fontsize=9, fontname="helv", color=MUTED_TEXT)
    page.insert_text((box_right - 105, totals_top + 18), f"INR {float(subtotal_dec):,.2f}", fontsize=9, fontname="helv", color=DARK_TEXT)

    page.insert_text((box_left + 15, totals_top + 34), f"GST / Tax ({_format_rate_label(tax_rate_dec)}%):", fontsize=9, fontname="helv", color=MUTED_TEXT)
    page.insert_text((box_right - 105, totals_top + 34), f"+ INR {float(tax_val_dec):,.2f}", fontsize=9, fontname="helv", color=DARK_TEXT)

    if discount_dec > Decimal("0.00"):
        page.insert_text((box_left + 15, totals_top + 50), "Discount:", fontsize=9, fontname="helv", color=(0.85, 0.2, 0.2))
        page.insert_text((box_right - 105, totals_top + 50), f"- INR {float(discount_dec):,.2f}", fontsize=9, fontname="helv", color=(0.85, 0.2, 0.2))

    page.draw_line(pymupdf.Point(box_left, totals_top + 56), pymupdf.Point(box_right, totals_top + 56), color=BORDER_COLOR, width=1.0)
    page.insert_text((box_left + 15, totals_top + 73), "Grand Total:", fontsize=11, fontname="hebo", color=PRIMARY)
    page.insert_text((box_right - 115, totals_top + 73), f"INR {float(grand_total_dec):,.2f}", fontsize=11, fontname="hebo", color=PRIMARY)

    # 5. Terms & Footer
    page.draw_line(pymupdf.Point(40, 770), pymupdf.Point(555.3, 770), color=BORDER_COLOR, width=0.5)
    page.insert_text((55, 785), "Payment Terms: Due within 30 days of issue date. Remit via NEFT/RTGS to HDFC Bank A/c 50200012345678 (IFSC: HDFC0001234).", fontsize=7.5, fontname="helv", color=MUTED_TEXT)
    page.insert_text((55, 798), "Notice: This is a computer-generated tax invoice and requires no physical signature.", fontsize=7.5, fontname="helv", color=MUTED_TEXT)
    page.insert_text((55, 811), "Generated by AI Business Operations Copilot  |  Official Document", fontsize=7.5, fontname="helv", color=MUTED_TEXT)

    return doc.tobytes()


@app.get("/api/invoices/{invoice_id}/pdf")
def get_invoice_pdf(invoice_id: str, user: dict = Depends(get_authenticated_user)):
    pdf_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="pdf_gen", user_id=user["id"], op_name="PDF generation") as guard:
        conn = get_db()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM invoices WHERE id = ? AND user_id = ?", (invoice_id, user["id"]))
            row = cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Invoice not found or access denied")

            inv_data = dict(row)
            inv_data["invoice_number"] = inv_data.get("invoice_number") or inv_data["id"]
            cursor.execute("SELECT * FROM invoice_items WHERE invoice_id = ? AND user_id = ?", (invoice_id, user["id"]))
            line_items = [dict(it) for it in cursor.fetchall()]

            customer = None
            if inv_data.get("customer_id"):
                cursor.execute("SELECT * FROM customers WHERE id = ? AND user_id = ?", (inv_data["customer_id"], user["id"]))
                cust_row = cursor.fetchone()
                if cust_row:
                    customer = dict(cust_row)
            if not customer:
                cursor.execute(
                    "SELECT * FROM customers WHERE (name = ? OR company = ?) AND user_id = ?",
                    (inv_data.get("client"), inv_data.get("client"), user["id"])
                )
                cust_row = cursor.fetchone()
                customer = dict(cust_row) if cust_row else None
        finally:
            try:
                conn.close()
            except Exception:
                pass

        def _render_pdf():
            return generate_invoice_pdf_bytes(inv_data, line_items, customer)

        try:
            pdf_bytes = run_with_execution_timeout(_render_pdf, timeout_seconds=15.0, op_name="PDF generation", guard=guard)
        except HTTPException:
            raise
        except Exception as e:
            logger.error("PDF generation failed for invoice %s: %s", invoice_id, e, exc_info=True)
            raise HTTPException(status_code=500, detail="Failed to generate invoice PDF document.")

        clean_num = re.sub(r'[^a-zA-Z0-9_\-]', '_', str(inv_data.get("invoice_number") or invoice_id))
        filename = f"Invoice_{clean_num}.pdf"

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/pdf"
            }
        )


@app.get("/api/search")
def global_search(
    q: str = Query(default="", min_length=0, max_length=100, description="Search keyword up to 100 characters"),
    user: dict = Depends(get_authenticated_user)
):
    if len(q) > 100:
        raise HTTPException(status_code=422, detail="Search query must not exceed 100 characters.")
    search_limiter.check_and_record(user["id"])
    clean_q = q.strip()
    if not clean_q or len(clean_q) < 1:
        return {"query": "", "total": 0, "results": {"customers": [], "products": [], "invoices": [], "employees": []}}

    term = f"%{clean_q}%"
    conn = get_db()
    cursor = conn.cursor()

    # 1. Customers
    cursor.execute("""
        SELECT id, name, email, company, status, ltv, total_spend, orders, churn
        FROM customers
        WHERE user_id = ? AND (name LIKE ? OR email LIKE ? OR company LIKE ? OR status LIKE ?)
        LIMIT 10
    """, (user["id"], term, term, term, term))
    customers = [dict(r) for r in cursor.fetchall()]

    # 2. Products
    cursor.execute("""
        SELECT id, name, sku, category, stock, price, reorder
        FROM products
        WHERE user_id = ? AND (name LIKE ? OR sku LIKE ? OR category LIKE ?)
        LIMIT 10
    """, (user["id"], term, term, term))
    products = [dict(r) for r in cursor.fetchall()]

    # 3. Invoices
    cursor.execute("""
        SELECT id, COALESCE(invoice_number, id) AS invoice_number, client, amount, amount_num, due, issued, status, items
        FROM invoices
        WHERE user_id = ? AND (id LIKE ? OR invoice_number LIKE ? OR client LIKE ? OR status LIKE ? OR items LIKE ?)
        LIMIT 10
    """, (user["id"], term, term, term, term, term))
    invoices = [dict(r) for r in cursor.fetchall()]

    # 4. Employees
    cursor.execute("""
        SELECT id, name, role, dept, salary, status
        FROM employees
        WHERE user_id = ? AND (name LIKE ? OR role LIKE ? OR dept LIKE ? OR status LIKE ?)
        LIMIT 10
    """, (user["id"], term, term, term, term))
    employees = [dict(r) for r in cursor.fetchall()]

    conn.close()

    total = len(customers) + len(products) + len(invoices) + len(employees)
    return {
        "query": clean_q,
        "total": total,
        "results": {
            "customers": customers,
            "products": products,
            "invoices": invoices,
            "employees": employees
        }
    }


def _invoices_has_column(cursor, column_name: str) -> bool:
    """Checks whether a schema column exists on invoices across SQLite and MySQL (008/009 compatibility)."""
    try:
        cursor.execute("PRAGMA table_info(invoices)")
        cols = {str(r[1]).lower() for r in cursor.fetchall()}
        return column_name.lower() in cols
    except Exception:
        return False


def _compute_invoice_payload_fingerprint(
    inv: InvoiceCreate,
    resolved_customer_id: Optional[int],
    effective_client: str,
    norm_status: str,
    custom_inv_number: Optional[str],
    tax_dec: Decimal,
    discount_dec: Decimal,
    manual_subtotal_dec: Decimal,
) -> tuple[str, Dict[str, Any]]:
    """Computes a canonical normalized payload representation and SHA-256 fingerprint for DEF-005."""
    canonical: Dict[str, Any] = {
        "customer_id": int(resolved_customer_id) if resolved_customer_id is not None else None,
        "client": effective_client.strip().lower(),
        "invoice_number": custom_inv_number or "",
        "status": norm_status,
        "tax": f"{_quantize_money(tax_dec):.2f}",
        "discount": f"{_quantize_money(discount_dec):.2f}",
        "due": (inv.due or "").strip(),
        "issued": (inv.issued or "").strip(),
    }
    if inv.line_items and len(inv.line_items) > 0:
        canonical["line_items"] = [
            {
                "product_id": int(it.product_id),
                "quantity": int(it.quantity),
                "unit_price": (
                    f"{_quantize_money(_to_decimal(it.unit_price, '0.00')):.2f}"
                    if it.unit_price is not None
                    else None
                ),
            }
            for it in inv.line_items
        ]
    else:
        canonical["line_items"] = []
        canonical["manual_subtotal"] = f"{_quantize_money(manual_subtotal_dec):.2f}"
        canonical["items"] = (inv.items or "").strip()

    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), canonical


def _verify_idempotent_invoice_replay(
    existing_inv: dict,
    payload_hash: str,
    canonical: Dict[str, Any],
    raw_client_input: str,
) -> None:
    """Enforces HTTP 409 Conflict if an idempotency key is reused with a different normalized payload."""
    conflict_exc = HTTPException(
        status_code=409,
        detail="Idempotency key has already been used for a different invoice payload.",
    )
    stored_hash = str(existing_inv.get("idempotency_payload_hash") or "").strip()
    if stored_hash:
        if not hmac.compare_digest(stored_hash, payload_hash):
            raise conflict_exc
        return

    # Legacy pre-009 idempotency record structural comparison
    existing_cid = existing_inv.get("customer_id")
    if canonical["customer_id"] is None:
        raise conflict_exc
    if existing_cid is not None and int(existing_cid) != int(canonical["customer_id"]):
        raise conflict_exc

    existing_client = str(existing_inv.get("client") or "").strip().lower()
    if raw_client_input.strip() and existing_client and raw_client_input.strip().lower() != existing_client:
        raise conflict_exc

    if canonical["invoice_number"] and str(existing_inv.get("invoice_number") or "").strip() != canonical["invoice_number"]:
        raise conflict_exc

    if _normalize_invoice_status(existing_inv.get("status")) != canonical["status"]:
        raise conflict_exc

    if _quantize_money(_to_decimal(existing_inv.get("tax"), "0.00")) != Decimal(canonical["tax"]):
        raise conflict_exc
    if _quantize_money(_to_decimal(existing_inv.get("discount"), "0.00")) != Decimal(canonical["discount"]):
        raise conflict_exc

    if canonical["due"] and str(existing_inv.get("due") or "").strip() != canonical["due"]:
        raise conflict_exc
    if canonical["issued"] and str(existing_inv.get("issued") or "").strip() != canonical["issued"]:
        raise conflict_exc

    stored_items = existing_inv.get("line_items") or []
    req_items = canonical["line_items"]
    if req_items:
        if len(stored_items) != len(req_items):
            raise conflict_exc
        for s_it, r_it in zip(stored_items, req_items):
            if int(s_it.get("product_id") or 0) != int(r_it["product_id"]):
                raise conflict_exc
            if int(s_it.get("quantity") or 0) != int(r_it["quantity"]):
                raise conflict_exc
            if r_it["unit_price"] is not None:
                if _quantize_money(_to_decimal(s_it.get("unit_price"), "0.00")) != Decimal(r_it["unit_price"]):
                    raise conflict_exc
    else:
        if len(stored_items) > 0:
            raise conflict_exc
        raw_sub = existing_inv.get("subtotal")
        existing_sub = _quantize_money(
            _to_decimal(raw_sub if raw_sub is not None and float(raw_sub or 0) > 0 else existing_inv.get("amount_num"), "0.00")
        )
        if existing_sub != Decimal(canonical["manual_subtotal"]):
            raise conflict_exc


def _resolve_customer_row(cursor, user_id: int, customer_id: Optional[int], clean_client: str, lock: bool = False) -> Optional[dict]:
    """Resolves a tenant-owned customer record by customer_id or client name/company."""
    lock_clause = " FOR UPDATE" if (lock and is_mysql_mode()) else ""
    if customer_id is not None:
        cursor.execute(
            f"SELECT id, name, company, orders, total_spend FROM customers WHERE id = ? AND user_id = ?{lock_clause}",
            (customer_id, user_id),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    cursor.execute(
        f"""
        SELECT id, name, company, orders, total_spend
        FROM customers
        WHERE user_id = ? AND (LOWER(name) = LOWER(?) OR LOWER(company) = LOWER(?)){lock_clause}
        """,
        (user_id, clean_client, clean_client),
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            f"""
            SELECT id, name, company, orders, total_spend
            FROM customers
            WHERE user_id = ? AND (LOWER(company) LIKE LOWER(?) OR LOWER(name) LIKE LOWER(?)){lock_clause}
            """,
            (user_id, f"%{clean_client}%", f"%{clean_client}%"),
        )
        row = cursor.fetchone()
    return dict(row) if row else None


@app.post("/api/invoices")
def create_invoice(request: Request, inv: InvoiceCreate, user: dict = Depends(get_authenticated_user)):
    # 0. Strict Pre-DB Input Validation (HTTP 422)
    raw_idem = (
        request.headers.get("X-Idempotency-Key")
        or request.headers.get("Idempotency-Key")
        or inv.idempotency_key
    )
    clean_idem: Optional[str] = None
    if raw_idem is not None:
        clean_idem = raw_idem.strip() or None
        if clean_idem and len(clean_idem) > 128:
            raise HTTPException(status_code=422, detail="Idempotency key must not exceed 128 characters.")

    norm_status = _normalize_invoice_status(inv.status)
    custom_inv_number = _validate_invoice_number(inv.invoice_number)

    raw_client_input = (inv.client or "").strip()
    clean_client = raw_client_input
    if not inv.customer_id and not clean_client:
        raise HTTPException(status_code=422, detail="Customer ID or client name is required.")

    tax_dec = _to_decimal(inv.tax, "0.00") if inv.tax is not None else Decimal("0.00")
    discount_dec = _quantize_money(_to_decimal(inv.discount, "0.00")) if inv.discount is not None else Decimal("0.00")
    tax_pct = float(tax_dec)
    discount_amount = float(discount_dec)
    if tax_dec < Decimal("0.00") or tax_dec > Decimal("100.00"):
        raise HTTPException(status_code=422, detail="Tax rate must be between 0 and 100.")
    if discount_dec < Decimal("0.00"):
        raise HTTPException(status_code=422, detail="Discount cannot be negative.")

    manual_subtotal_dec = Decimal("0.00")
    if not inv.line_items or len(inv.line_items) == 0:
        if inv.subtotal is not None:
            manual_subtotal_dec = _quantize_money(_to_decimal(inv.subtotal, "0.00"))
        elif inv.amount is not None and str(inv.amount).strip() != "":
            cleaned_amt = str(inv.amount).replace("₹", "").replace("$", "").replace(",", "").strip()
            try:
                manual_subtotal_dec = _quantize_money(Decimal(cleaned_amt))
            except (InvalidOperation, ValueError):
                raise HTTPException(status_code=422, detail="Invalid invoice amount format.")
        elif inv.amount_num is not None:
            manual_subtotal_dec = _quantize_money(_to_decimal(inv.amount_num, "0.00"))
        else:
            raise HTTPException(status_code=422, detail="Invoice must contain line items or a valid amount.")

        if manual_subtotal_dec < Decimal("0.00"):
            raise HTTPException(status_code=422, detail="Invoice amount cannot be negative.")

    conn = get_db()
    cursor = conn.cursor()
    payload_hash: Optional[str] = None
    canonical_payload: Optional[Dict[str, Any]] = None

    try:
        if not is_mysql_mode():
            cursor.execute("BEGIN IMMEDIATE")
        # 1. Resolve Customer (locked in MySQL to serialize against linked customer deletion)
        cust_data = _resolve_customer_row(cursor, user["id"], inv.customer_id, clean_client, lock=True)
        effective_client = clean_client or ((cust_data.get("company") or cust_data.get("name") or "") if cust_data else "")

        if clean_idem:
            payload_hash, canonical_payload = _compute_invoice_payload_fingerprint(
                inv,
                cust_data["id"] if cust_data else None,
                effective_client,
                norm_status,
                custom_inv_number,
                tax_dec,
                discount_dec,
                manual_subtotal_dec,
            )
            cursor.execute(
                "SELECT id FROM invoices WHERE user_id = ? AND idempotency_key = ?",
                (user["id"], clean_idem),
            )
            existing_idem = cursor.fetchone()
            if existing_idem:
                existing_inv = _fetch_invoice_with_items(cursor, existing_idem[0], user["id"])
                if existing_inv:
                    _verify_idempotent_invoice_replay(existing_inv, payload_hash, canonical_payload, raw_client_input)
                    return existing_inv

        if not cust_data:
            if inv.customer_id is not None:
                raise HTTPException(status_code=404, detail="Customer not found for this business account.")
            raise HTTPException(
                status_code=404,
                detail=f"Customer '{clean_client}' not found in your business account.",
            )
        clean_client = effective_client

        # 2. Validate & Lock Product Ownership + Stock (Deadlock-safe sorted product_id order)
        processed_items = []
        stock_deductions: Dict[int, Dict[str, Any]] = {}
        subtotal_dec = Decimal("0.00")
        item_descriptions = []

        if inv.line_items and len(inv.line_items) > 0:
            qty_by_product: Dict[int, int] = {}
            for item in inv.line_items:
                qty_by_product[item.product_id] = qty_by_product.get(item.product_id, 0) + item.quantity

            lock_clause = " FOR UPDATE" if is_mysql_mode() else ""
            locked_products: Dict[int, dict] = {}
            for pid in sorted(qty_by_product.keys()):
                cursor.execute(f"""
                    SELECT id, name, price, price_num, stock, reorder
                    FROM products
                    WHERE id = ? AND user_id = ?{lock_clause}
                """, (pid, user["id"]))
                prod = cursor.fetchone()
                if not prod:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Product ID {pid} does not exist in your inventory."
                    )
                prod_data = dict(prod)
                if qty_by_product[pid] > prod_data["stock"]:
                    # Check whether a concurrent request with the same idempotency_key just fulfilled this stock
                    if clean_idem and payload_hash is not None and canonical_payload is not None:
                        conn.rollback()
                        cursor.execute(
                            "SELECT id FROM invoices WHERE user_id = ? AND idempotency_key = ?",
                            (user["id"], clean_idem),
                        )
                        race_row = cursor.fetchone()
                        if race_row:
                            existing_inv = _fetch_invoice_with_items(cursor, race_row[0], user["id"])
                            if existing_inv:
                                _verify_idempotent_invoice_replay(existing_inv, payload_hash, canonical_payload, raw_client_input)
                                return existing_inv
                    raise HTTPException(
                        status_code=422,
                        detail=f"Insufficient stock for '{prod_data['name']}'. Requested {qty_by_product[pid]}, but only {prod_data['stock']} available."
                    )
                locked_products[pid] = prod_data

            for item in inv.line_items:
                prod_data = locked_products[item.product_id]
                unit_price_dec: Optional[Decimal] = None
                if item.unit_price is not None and item.unit_price > 0:
                    unit_price_dec = _quantize_money(_to_decimal(item.unit_price, "0.00"))
                elif prod_data.get("price_num") is not None and float(prod_data["price_num"]) > 0:
                    unit_price_dec = _quantize_money(_to_decimal(prod_data["price_num"], "0.00"))
                else:
                    unit_price_dec = _quantize_money(_to_decimal(_resolve_product_price_num(prod_data.get("price"), None), "0.00"))
                line_total_dec = _quantize_money(unit_price_dec * Decimal(str(item.quantity)))
                subtotal_dec += line_total_dec
                item_descriptions.append(f"{prod_data['name']} (x{item.quantity})")

                processed_items.append({
                    "product_id": prod_data["id"],
                    "product_name": prod_data["name"],
                    "quantity": item.quantity,
                    "unit_price": float(unit_price_dec),
                    "line_total": float(line_total_dec),
                })

            for pid, total_qty in qty_by_product.items():
                prod_data = locked_products[pid]
                new_stock = prod_data["stock"] - total_qty
                stock_deductions[pid] = {
                    "qty": total_qty,
                    "new_stock": new_stock,
                    "new_status": _compute_product_status(new_stock, prod_data["reorder"]),
                    "reorder": prod_data["reorder"],
                    "name": prod_data["name"],
                }
        else:
            subtotal_dec = manual_subtotal_dec
            item_descriptions.append((inv.items or "").strip() or "General Invoice")

        # 3. Calculate Tax, Discount, Grand Total with Decimal ROUND_HALF_UP
        tax_amount_dec = _quantize_money(subtotal_dec * (tax_dec / Decimal("100"))) if tax_dec > Decimal("0.00") else Decimal("0.00")
        grand_total_dec = max(Decimal("0.00"), _quantize_money(subtotal_dec + tax_amount_dec - discount_dec))
        subtotal = float(subtotal_dec)
        grand_total = float(grand_total_dec)

        # 4. Server-Controlled Internal ID & Tenant-Safe Concurrency-Safe Invoice Number
        inv_id = _generate_server_invoice_id()
        inv_number = custom_inv_number if custom_inv_number is not None else _allocate_tenant_invoice_number(cursor, user["id"])

        issued_date = (inv.issued or "").strip() or datetime.now().strftime("%b %d, %Y")
        due_date = (inv.due or "").strip() or (datetime.now() + timedelta(days=30)).strftime("%b %d, %Y")
        if grand_total_dec != grand_total_dec.to_integral_value():
            formatted_amount = f"₹{float(grand_total_dec):,.2f}"
        else:
            formatted_amount = f"₹{int(grand_total_dec):,}"
        items_summary_text = ", ".join(item_descriptions) if item_descriptions else (inv.items or "")
        now_utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        has_hash_col = _invoices_has_column(cursor, "idempotency_payload_hash")

        # 5. Atomic Transaction: Insert Invoice Header & Line Items, Deduct Stock, Update Customer
        if has_hash_col:
            cursor.execute("""
                INSERT INTO invoices (
                    id, user_id, customer_id, invoice_number, idempotency_key, idempotency_payload_hash,
                    client, amount, amount_num, due, issued, status,
                    items, subtotal, tax, discount, total, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                inv_id, user["id"], cust_data["id"], inv_number, clean_idem, payload_hash,
                clean_client, formatted_amount, grand_total, due_date, issued_date,
                norm_status, items_summary_text, subtotal, tax_pct, discount_amount, grand_total, now_utc_str
            ))
        else:
            cursor.execute("""
                INSERT INTO invoices (
                    id, user_id, customer_id, invoice_number, idempotency_key,
                    client, amount, amount_num, due, issued, status,
                    items, subtotal, tax, discount, total, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                inv_id, user["id"], cust_data["id"], inv_number, clean_idem,
                clean_client, formatted_amount, grand_total, due_date, issued_date,
                norm_status, items_summary_text, subtotal, tax_pct, discount_amount, grand_total, now_utc_str
            ))

        for p_item in processed_items:
            cursor.execute("""
                INSERT INTO invoice_items (user_id, invoice_id, product_id, product_name, quantity, unit_price, line_total)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                user["id"], inv_id, p_item["product_id"], p_item["product_name"],
                p_item["quantity"], p_item["unit_price"], p_item["line_total"]
            ))

        for pid, ded in stock_deductions.items():
            cursor.execute("""
                UPDATE products
                SET stock = stock - ?, status = ?
                WHERE id = ? AND user_id = ? AND stock >= ?
            """, (ded["qty"], ded["new_status"], pid, user["id"], ded["qty"]))
            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=422,
                    detail=f"Insufficient stock for '{ded['name']}' during concurrent fulfillment."
                )

            _emit_stock_notification_if_needed(
                conn,
                user["id"],
                ded["name"],
                ded["new_stock"],
                ded["reorder"],
                ded["new_status"],
                f"Stock reduced to {ded['new_stock']} unit(s) after invoice #{inv_number}.",
            )

        cursor.execute("""
            UPDATE customers SET
                orders = orders + 1,
                total_spend = total_spend + ?,
                days_since_last_purchase = 0
            WHERE id = ? AND user_id = ?
        """, (grand_total, cust_data["id"], user["id"]))

        log_activity(
            conn, user["id"], "DollarSign",
            f"Created invoice #{inv_number} for {clean_client} — {formatted_amount}",
            "invoice", "text-emerald-500"
        )

        conn.commit()
        return _fetch_invoice_with_items(cursor, inv_id, user["id"])

    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except sqlite3.IntegrityError as ie:
        try:
            conn.rollback()
        except Exception:
            pass
        err_lower = str(ie).lower()
        # Handle concurrent idempotent replay race vs payload conflict cleanly
        if clean_idem and payload_hash is not None and canonical_payload is not None and (
            "uq_invoices_user_idempotency" in err_lower or "idempotency" in err_lower or "1062" in err_lower or "unique" in err_lower
        ):
            cursor.execute(
                "SELECT id FROM invoices WHERE user_id = ? AND idempotency_key = ?",
                (user["id"], clean_idem)
            )
            existing_idem = cursor.fetchone()
            if existing_idem:
                existing_inv = _fetch_invoice_with_items(cursor, existing_idem[0], user["id"])
                if existing_inv:
                    _verify_idempotent_invoice_replay(existing_inv, payload_hash, canonical_payload, raw_client_input)
                    return existing_inv

        logger.warning("Invoice integrity conflict for user_id=%s: %s", user["id"], type(ie).__name__)
        if any(k in err_lower for k in ("1452", "foreign key")):
            raise HTTPException(status_code=422, detail="Invalid customer or product reference for this invoice.")
        if any(k in err_lower for k in ("1062", "duplicate", "unique")):
            raise HTTPException(
                status_code=409,
                detail="An invoice with this invoice number already exists for your business."
            )
        raise HTTPException(status_code=409, detail="Invoice creation conflicted with an existing record.")
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Invoice creation failed for user_id=%s: %s", user["id"], e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to create invoice. All changes were safely rolled back.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _reverse_invoice_inventory_and_customer(
    cursor,
    user_id: int,
    invoice_id: str,
    customer_id: Optional[int],
    amount_num: float,
) -> None:
    """Restore linked product stock/status and reverse customer order metrics atomically."""
    cursor.execute(
        "SELECT product_id, quantity FROM invoice_items WHERE invoice_id = ? AND user_id = ? AND product_id IS NOT NULL",
        (invoice_id, user_id),
    )
    qty_by_pid: Dict[int, int] = {}
    for row in cursor.fetchall():
        rd = dict(row)
        pid = rd.get("product_id")
        qty = int(rd.get("quantity") or 0)
        if pid is not None and qty > 0:
            qty_by_pid[int(pid)] = qty_by_pid.get(int(pid), 0) + qty

    lock_clause = " FOR UPDATE" if is_mysql_mode() else ""
    for pid in sorted(qty_by_pid.keys()):
        qty = qty_by_pid[pid]
        cursor.execute(
            f"SELECT stock, reorder FROM products WHERE id = ? AND user_id = ?{lock_clause}",
            (pid, user_id),
        )
        prod_row = cursor.fetchone()
        if prod_row:
            pd_dict = dict(prod_row)
            restored_stock = int(pd_dict.get("stock") or 0) + qty
            restored_status = _compute_product_status(restored_stock, int(pd_dict.get("reorder") or 0))
            cursor.execute(
                "UPDATE products SET stock = stock + ?, status = ? WHERE id = ? AND user_id = ?",
                (qty, restored_status, pid, user_id),
            )

    if customer_id is not None:
        amt_dec = max(0.0, float(_to_decimal(amount_num, "0.00")))
        cursor.execute(
            """
            UPDATE customers
            SET orders = CASE WHEN orders > 0 THEN orders - 1 ELSE 0 END,
                total_spend = CASE WHEN total_spend > ? THEN total_spend - ? ELSE 0 END
            WHERE id = ? AND user_id = ?
            """,
            (amt_dec, amt_dec, customer_id, user_id),
        )


def _reapply_invoice_inventory_and_customer(
    cursor,
    conn,
    user_id: int,
    invoice_id: str,
    display_num: str,
    customer_id: Optional[int],
    amount_num: float,
) -> None:
    """Re-deduct linked product stock and re-apply customer metrics when reactivating a Cancelled invoice."""
    cursor.execute(
        "SELECT product_id, quantity FROM invoice_items WHERE invoice_id = ? AND user_id = ? AND product_id IS NOT NULL",
        (invoice_id, user_id),
    )
    qty_by_pid: Dict[int, int] = {}
    for row in cursor.fetchall():
        rd = dict(row)
        pid = rd.get("product_id")
        qty = int(rd.get("quantity") or 0)
        if pid is not None and qty > 0:
            qty_by_pid[int(pid)] = qty_by_pid.get(int(pid), 0) + qty

    lock_clause = " FOR UPDATE" if is_mysql_mode() else ""
    for pid in sorted(qty_by_pid.keys()):
        qty = qty_by_pid[pid]
        cursor.execute(
            f"SELECT name, stock, reorder FROM products WHERE id = ? AND user_id = ?{lock_clause}",
            (pid, user_id),
        )
        prod_row = cursor.fetchone()
        if not prod_row:
            raise HTTPException(status_code=404, detail=f"Product ID {pid} no longer exists in your inventory.")
        pd_dict = dict(prod_row)
        cur_stock = int(pd_dict.get("stock") or 0)
        if qty > cur_stock:
            raise HTTPException(
                status_code=422,
                detail=f"Insufficient stock for '{pd_dict.get('name')}' to reactivate invoice. Requested {qty}, available {cur_stock}.",
            )
        new_stock = cur_stock - qty
        reorder = int(pd_dict.get("reorder") or 0)
        new_status = _compute_product_status(new_stock, reorder)
        cursor.execute(
            "UPDATE products SET stock = stock - ?, status = ? WHERE id = ? AND user_id = ? AND stock >= ?",
            (qty, new_status, pid, user_id, qty),
        )
        if cursor.rowcount != 1:
            raise HTTPException(
                status_code=422,
                detail=f"Insufficient stock for '{pd_dict.get('name')}' during concurrent reactivation.",
            )
        _emit_stock_notification_if_needed(
            conn, user_id, str(pd_dict.get("name") or ""), new_stock, reorder, new_status,
            f"Stock reduced to {new_stock} unit(s) after reactivating invoice #{display_num}.",
        )

    if customer_id is not None:
        amt_dec = max(0.0, float(_to_decimal(amount_num, "0.00")))
        cursor.execute(
            "UPDATE customers SET orders = orders + 1, total_spend = total_spend + ? WHERE id = ? AND user_id = ?",
            (amt_dec, customer_id, user_id),
        )


def _sync_invoice_status_side_effects(
    cursor,
    conn,
    user_id: int,
    invoice_id: str,
    display_num: str,
    old_status: Optional[str],
    new_status: Optional[str],
    customer_id: Optional[int],
    amount_num: float,
) -> None:
    """Apply or reverse stock & customer spend changes when transitioning into or out of Cancelled."""
    was_cancelled = (old_status or "").strip().lower() == "cancelled"
    now_cancelled = (new_status or "").strip().lower() == "cancelled"
    if not was_cancelled and now_cancelled:
        _reverse_invoice_inventory_and_customer(cursor, user_id, invoice_id, customer_id, amount_num)
    elif was_cancelled and not now_cancelled:
        _reapply_invoice_inventory_and_customer(cursor, conn, user_id, invoice_id, display_num, customer_id, amount_num)


@app.put("/api/invoices/{invoice_id}")
def update_invoice(invoice_id: str, inv_upd: InvoiceUpdate, user: dict = Depends(get_authenticated_user)):
    """Update mutable metadata on an existing tenant-owned invoice without altering internal ID or ownership."""
    new_num = _validate_invoice_number(inv_upd.invoice_number) if inv_upd.invoice_number is not None else None
    new_status = _normalize_invoice_status(inv_upd.status) if inv_upd.status is not None else None

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, invoice_number, due, issued, status, customer_id, amount_num FROM invoices WHERE id = ? AND user_id = ?",
            (invoice_id, user["id"]),
        )
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Invoice not found")

        curr = dict(existing)
        old_status = curr.get("status") or "Pending"
        final_num = new_num if new_num is not None else (curr.get("invoice_number") or curr["id"])
        final_due = (inv_upd.due.strip() if inv_upd.due is not None else curr.get("due") or "")
        final_issued = (inv_upd.issued.strip() if inv_upd.issued is not None else curr.get("issued") or "")
        final_status = new_status if new_status is not None else old_status

        _sync_invoice_status_side_effects(
            cursor, conn, user["id"], invoice_id, str(final_num),
            old_status, final_status, curr.get("customer_id"), float(curr.get("amount_num") or 0.0),
        )

        cursor.execute("""
            UPDATE invoices
            SET invoice_number = ?, due = ?, issued = ?, status = ?
            WHERE id = ? AND user_id = ?
        """, (final_num, final_due, final_issued, final_status, invoice_id, user["id"]))

        log_activity(conn, user["id"], "FileText", f"Updated invoice #{final_num}", "invoice", "text-indigo-500")
        conn.commit()
        return _fetch_invoice_with_items(cursor, invoice_id, user["id"])
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except sqlite3.IntegrityError:
        try:
            conn.rollback()
        except Exception:
            pass
        raise HTTPException(status_code=409, detail="An invoice with this invoice number already exists for your business.")
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Failed to update invoice %s: %s", invoice_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update invoice.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.patch("/api/invoices/{invoice_id}/status")
def update_invoice_status(invoice_id: str, status_data: InvoiceStatusUpdate, user: dict = Depends(get_authenticated_user)):
    norm_status = _normalize_invoice_status(status_data.status)
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, invoice_number, client, amount, amount_num, customer_id, status FROM invoices WHERE id = ? AND user_id = ?",
            (invoice_id, user["id"]),
        )
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Invoice not found")

        curr = dict(existing)
        display_num = curr.get("invoice_number") or curr["id"]
        _sync_invoice_status_side_effects(
            cursor, conn, user["id"], invoice_id, str(display_num),
            curr.get("status"), norm_status, curr.get("customer_id"), float(curr.get("amount_num") or 0.0),
        )

        cursor.execute("UPDATE invoices SET status = ? WHERE id = ? AND user_id = ?", (norm_status, invoice_id, user["id"]))
        if norm_status in ("Paid", "Overdue"):
            add_notification(
                conn,
                user["id"],
                "payment",
                f"Invoice #{display_num} Marked {norm_status}",
                f"Invoice #{display_num} for {curr.get('client') or 'Client'} ({curr.get('amount') or ''}) is now {norm_status}.",
            )
        log_activity(conn, user["id"], "FileText", f"Invoice #{display_num} status updated to {norm_status}", "invoice", "text-indigo-500")
        conn.commit()

        return _fetch_invoice_with_items(cursor, invoice_id, user["id"])
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Failed to update invoice status %s: %s", invoice_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update invoice status.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.delete("/api/invoices/{invoice_id}")
def delete_invoice(invoice_id: str, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, invoice_number, status, customer_id, amount_num FROM invoices WHERE id = ? AND user_id = ?",
            (invoice_id, user["id"]),
        )
        existing = cursor.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Invoice not found")

        curr = dict(existing)
        display_num = curr.get("invoice_number") or invoice_id
        if (curr.get("status") or "").strip().lower() != "cancelled":
            _reverse_invoice_inventory_and_customer(
                cursor, user["id"], invoice_id, curr.get("customer_id"), float(curr.get("amount_num") or 0.0),
            )
        cursor.execute("DELETE FROM invoice_items WHERE invoice_id = ? AND user_id = ?", (invoice_id, user["id"]))
        cursor.execute("DELETE FROM invoices WHERE id = ? AND user_id = ?", (invoice_id, user["id"]))
        # Sequence counter in invoice_sequences is intentionally NOT decremented so deleted numbers are never reused.
        log_activity(conn, user["id"], "Trash2", f"Deleted invoice #{display_num}", "invoice", "text-rose-500")
        conn.commit()
        return {"status": "success", "deleted_id": invoice_id}
    except HTTPException:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error("Failed to delete invoice %s: %s", invoice_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to delete invoice.")
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ============================================================
# 5. NOTIFICATIONS APIS (MULTI-TENANT)
# ============================================================

@app.get("/api/notifications")
def get_notifications(
    limit: int = Query(default=50, ge=1, le=500, description="Maximum number of notifications to return"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    user: dict = Depends(get_authenticated_user)
):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("""
        SELECT id, type, title, desc, read, created_at
        FROM notifications
        WHERE user_id = ?
        ORDER BY id DESC LIMIT ? OFFSET ?
        """, (user["id"], limit, offset))
        rows = []
        for r in cursor.fetchall():
            rd = dict(r)
            rd["read"] = bool(rd["read"])
            rows.append(rd)
        return rows
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/notifications/read-all")
def mark_all_notifications_read(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE notifications SET `read` = 1 WHERE user_id = ?", (user["id"],))
        conn.commit()
        return {"status": "success", "message": "All notifications marked as read."}
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/notifications/{notif_id}/read")
def mark_notification_read(notif_id: int, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, `read` FROM notifications WHERE id = ? AND user_id = ?",
            (notif_id, user["id"]),
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
        if not bool(row[1]):
            cursor.execute(
                "UPDATE notifications SET `read` = 1 WHERE id = ? AND user_id = ?",
                (notif_id, user["id"]),
            )
            conn.commit()
        return {"status": "success", "id": notif_id, "read": True}
    except HTTPException:
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post("/api/notifications/{notif_id}/unread")
def mark_notification_unread(notif_id: int, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id, `read` FROM notifications WHERE id = ? AND user_id = ?",
            (notif_id, user["id"]),
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
        if bool(row[1]):
            cursor.execute(
                "UPDATE notifications SET `read` = 0 WHERE id = ? AND user_id = ?",
                (notif_id, user["id"]),
            )
            conn.commit()
        return {"status": "success", "id": notif_id, "read": False}
    except HTTPException:
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.delete("/api/notifications/{notif_id}")
def delete_notification(notif_id: int, user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM notifications WHERE id = ? AND user_id = ?",
            (notif_id, user["id"]),
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
        cursor.execute(
            "DELETE FROM notifications WHERE id = ? AND user_id = ?",
            (notif_id, user["id"]),
        )
        conn.commit()
        return {"status": "success", "deleted_id": notif_id}
    except HTTPException:
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.delete("/api/notifications")
def clear_all_notifications(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM notifications WHERE user_id = ?", (user["id"],))
        conn.commit()
        return {"status": "success", "message": "All notifications cleared."}
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ============================================================
# 6. SALES ANALYTICS & FORECASTING APIS (REAL DB METRICS)
# ============================================================

def _parse_record_date(raw_val: Any):
    if raw_val is None:
        return None
    if isinstance(raw_val, datetime):
        return raw_val.date()
    if hasattr(raw_val, "year") and hasattr(raw_val, "month") and hasattr(raw_val, "day"):
        return raw_val
    s = str(raw_val).strip()
    if not s:
        return None
    for fmt in (
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%Y/%m/%d",
        "%b %Y",
        "%B %Y",
    ):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


@app.get("/api/sales/overview")
def get_sales_overview(user: dict = Depends(get_authenticated_user)):
    analytics_limiter.check_and_record(user["id"])
    conn = get_db()
    cursor = conn.cursor()

    # Query user's real invoices
    cursor.execute("""
    SELECT id, issued, amount_num, status
    FROM invoices
    WHERE user_id = ?
    ORDER BY id ASC
    """, (user["id"],))
    invoices = cursor.fetchall()

    # Query user's real expenses
    cursor.execute("""
    SELECT date, amount FROM expenses WHERE user_id = ?
    """, (user["id"],))
    expenses_rows = cursor.fetchall()

    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    monthly_rev = {m: 0.0 for m in month_names}
    monthly_exp = {m: 0.0 for m in month_names}

    paid_invoices = [inv for inv in invoices if inv["status"] == "Paid"]
    total_revenue_num = sum(float(inv["amount_num"] or 0.0) for inv in paid_invoices)
    total_orders_count = len(paid_invoices)
    avg_order_value_num = (total_revenue_num / total_orders_count) if total_orders_count > 0 else 0.0
    current_year = datetime.now().year

    # Track calendar-month revenue strictly for the current calendar year
    for inv in paid_invoices:
        dt = _parse_record_date(inv["issued"])
        amt = float(inv["amount_num"] or 0.0)
        if dt is not None:
            if dt.year == current_year:
                m_label = month_names[dt.month - 1]
                monthly_rev[m_label] += amt
        else:
            issued = inv["issued"] or ""
            year_match = re.search(r"\b(20\d{2})\b", issued)
            if year_match and int(year_match.group(1)) != current_year:
                continue
            for m in month_names:
                if m.lower() in issued.lower():
                    monthly_rev[m] += amt
                    break

    # Track real expenses by month for the current calendar year
    for exp in expenses_rows:
        dt = _parse_record_date(exp["date"])
        amt = float(exp["amount"] or 0.0)
        if dt is not None:
            if dt.year == current_year:
                m_label = month_names[dt.month - 1]
                monthly_exp[m_label] += amt
        else:
            date_str = exp["date"] or ""
            year_match = re.search(r"\b(20\d{2})\b", date_str)
            if year_match and int(year_match.group(1)) != current_year:
                continue
            for m in month_names:
                if m.lower() in date_str.lower():
                    monthly_exp[m] += amt
                    break

    monthly = []
    for m in month_names:
        rev = round(monthly_rev[m], 2)
        exp = round(monthly_exp[m], 2)
        profit = round(rev - exp, 2)
        monthly.append({"month": m, "revenue": rev, "expenses": exp, "profit": profit})

    # Day of week sales from real paid invoices
    daily_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    daily_sales = {d: {"sales": 0.0, "orders": 0} for d in daily_names}
    for inv in paid_invoices:
        dt = _parse_record_date(inv["issued"])
        if dt:
            day_name = daily_names[dt.weekday()]
            daily_sales[day_name]["sales"] += float(inv["amount_num"] or 0.0)
            daily_sales[day_name]["orders"] += 1

    daily = [
        {"day": d, "sales": round(daily_sales[d]["sales"], 2), "orders": daily_sales[d]["orders"]}
        for d in daily_names
    ]

    # Daily Sales Heatmap (last 28 calendar days up to today)
    today = datetime.now().date()
    sales_by_date = {}
    orders_by_date = {}
    for inv in paid_invoices:
        d_key = _parse_record_date(inv["issued"])
        if d_key:
            sales_by_date[d_key] = sales_by_date.get(d_key, 0.0) + float(inv["amount_num"] or 0.0)
            orders_by_date[d_key] = orders_by_date.get(d_key, 0) + 1

    max_day_sales = float(max(sales_by_date.values())) if sales_by_date else 0.0
    day_abbrs = ["M", "T", "W", "T", "F", "S", "S"]
    heatmap = []
    for i in range(28):
        day_date = today - timedelta(days=27 - i)
        s = sales_by_date.get(day_date, 0.0)
        o = orders_by_date.get(day_date, 0)
        intensity = round(s / max_day_sales, 2) if max_day_sales > 0 else 0.0
        heatmap.append({
            "date": day_date.strftime("%Y-%m-%d"),
            "day_label": day_abbrs[day_date.weekday()],
            "sales": round(s, 2),
            "orders": o,
            "intensity": intensity
        })

    # Customer growth from user's customers table
    cursor.execute("SELECT joined, COUNT(*) as cnt FROM customers WHERE user_id = ? GROUP BY joined", (user["id"],))
    cust_rows = cursor.fetchall()
    customer_growth = []
    if cust_rows:
        for r in cust_rows:
            customer_growth.append({
                "month": r["joined"] or "Recent",
                "new": r["cnt"],
                "returning": 0
            })

    # Product Performance: aggregated sales by product from invoice_items joined to invoices for this user
    cursor.execute("""
    SELECT ii.product_name, SUM(ii.line_total) as total_val, SUM(ii.quantity) as total_qty
    FROM invoice_items ii
    JOIN invoices i ON ii.invoice_id = i.id
    WHERE i.user_id = ? AND i.status = 'Paid'
    GROUP BY ii.product_name
    ORDER BY total_val DESC
    """, (user["id"],))
    item_rows = cursor.fetchall()
    if not item_rows:
        cursor.execute("""
        SELECT ii.product_name, SUM(ii.line_total) as total_val, SUM(ii.quantity) as total_qty
        FROM invoice_items ii
        JOIN invoices i ON ii.invoice_id = i.id
        WHERE i.user_id = ?
        GROUP BY ii.product_name
        ORDER BY total_val DESC
        """, (user["id"],))
        item_rows = cursor.fetchall()

    palette = ["#4f46e5", "#8b5cf6", "#06b6d4", "#10b981", "#f59e0b", "#ec4899", "#ef4444"]
    product_categories = []
    total_cat_val = sum(float(r["total_val"] or 0.0) for r in item_rows)
    for i, r in enumerate(item_rows):
        val = float(r["total_val"] or 0.0)
        pct = round((val / total_cat_val) * 100) if total_cat_val > 0 else 0
        product_categories.append({
            "name": r["product_name"],
            "value": pct,
            "color": palette[i % len(palette)]
        })

    # Growth Percentages: Compared against real comparable previous 30-day period
    period1_start = today - timedelta(days=30)
    period2_start = today - timedelta(days=60)
    p1_rev, p2_rev = 0.0, 0.0
    p1_orders, p2_orders = 0, 0

    for inv in paid_invoices:
        inv_d = _parse_record_date(inv["issued"])
        if inv_d:
            if period1_start <= inv_d <= today:
                p1_rev += float(inv["amount_num"] or 0.0)
                p1_orders += 1
            elif period2_start <= inv_d < period1_start:
                p2_rev += float(inv["amount_num"] or 0.0)
                p2_orders += 1

    if p2_rev > 0:
        rev_pct = round(((p1_rev - p2_rev) / p2_rev) * 100, 1)
        rev_change = f"{'+' if rev_pct >= 0 else ''}{rev_pct}%"
    else:
        rev_change = "Not enough data"

    if p2_orders > 0:
        ord_pct = round(((p1_orders - p2_orders) / p2_orders) * 100, 1)
        ord_change = f"{'+' if ord_pct >= 0 else ''}{ord_pct}%"
    else:
        ord_change = "Not enough data"

    p1_aov = (p1_rev / p1_orders) if p1_orders > 0 else 0.0
    p2_aov = (p2_rev / p2_orders) if p2_orders > 0 else 0.0
    if p2_aov > 0:
        aov_pct = round(((p1_aov - p2_aov) / p2_aov) * 100, 1)
        aov_change = f"{'+' if aov_pct >= 0 else ''}{aov_pct}%"
    else:
        aov_change = "Not enough data"

    # Format KPI displays
    if total_revenue_num >= 10000000:
        fmt_rev = f"₹{(total_revenue_num / 10000000):.2f}Cr"
    elif total_revenue_num >= 100000:
        fmt_rev = f"₹{(total_revenue_num / 100000):.1f}L"
    else:
        fmt_rev = f"₹{total_revenue_num:,.0f}" if total_revenue_num > 0 else "₹0"

    fmt_orders = f"{total_orders_count:,}"
    fmt_aov = f"₹{avg_order_value_num:,.0f}" if avg_order_value_num > 0 else "₹0"

    kpis = {
        "total_revenue": fmt_rev,
        "total_revenue_change": rev_change,
        "total_orders": fmt_orders,
        "total_orders_change": ord_change,
        "avg_order_value": fmt_aov,
        "avg_order_value_change": aov_change,
        "conversion_rate": "Not available",
        "conversion_rate_change": "Not available"
    }

    conn.close()
    return {
        "kpis": kpis,
        "monthly": monthly,
        "daily": daily,
        "heatmap": heatmap,
        "customer_growth": customer_growth,
        "product_categories": product_categories
    }


@app.get("/api/sales/forecast")
def get_sales_forecast(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
    SELECT issued, amount_num
    FROM invoices
    WHERE user_id = ? AND status = 'Paid'
    ORDER BY issued ASC
    """, (user["id"],))
    rows = cursor.fetchall()
    conn.close()

    # If user has fewer than 3 paid invoices, report honest insufficient historical data
    if len(rows) < 3:
        return {
            "has_forecast": False,
            "message": "Not enough data for prediction (minimum 3 historical sales transactions required).",
            "monthly_forecasts": [],
            "q3_forecast": None,
            "q3_delta": None,
            "q3_confidence": None,
            "annual_target": None,
            "annual_delta": None,
            "annual_confidence": None,
            "model_metrics": sales_bundle.get("metrics")
        }

    # When >= 3 paid invoices exist, execute trained RandomForestRegressor ML model
    amounts = [r["amount_num"] or 0.0 for r in rows]
    total_sales = sum(amounts)
    n = len(amounts)
    avg_ticket = total_sales / max(1, n)

    model = sales_bundle["model"]
    features = sales_bundle["features"]
    sales_metrics = sales_bundle.get("metrics", {})
    r2 = sales_metrics.get("r2_score", 0.95)
    model_confidence = int(round(max(50.0, min(95.0, r2 * 100.0))))

    months = ["Month +1", "Month +2", "Month +3"]
    predictions = []
    prev_rev = amounts[-1] if amounts else avg_ticket

    for idx, month_label in enumerate(months, start=1):
        month_idx = n + idx
        proj_orders = max(10, round(n * 1.5 + idx * 3))
        proj_mkt = round(avg_ticket * proj_orders * 0.08, 2)

        input_data = pd.DataFrame(
            [[month_idx, proj_orders, proj_mkt]],
            columns=features
        )
        pred_rev = max(0.0, float(model.predict(input_data)[0]))

        if prev_rev > 0:
            delta_val = round(((pred_rev - prev_rev) / prev_rev) * 100, 1)
            delta_str = f"{'+' if delta_val >= 0 else ''}{delta_val}%"
        else:
            delta_str = "0%"

        if pred_rev >= 10000000:
            fmt_pred = f"₹{(pred_rev / 10000000):.2f}Cr"
        elif pred_rev >= 100000:
            fmt_pred = f"₹{(pred_rev / 100000):.1f}L"
        else:
            fmt_pred = f"₹{pred_rev:,.0f}"

        predictions.append({
            "month": month_label,
            "predicted_revenue": round(pred_rev, 2),
            "predicted_revenue_formatted": fmt_pred,
            "delta": delta_str,
            "confidence": model_confidence,
            "model": sales_metrics.get("model_type", "RandomForestRegressor")
        })
        prev_rev = pred_rev

    q3_sum = sum(p["predicted_revenue"] for p in predictions)
    q3_fmt = f"₹{(q3_sum / 100000):.1f}L" if q3_sum >= 100000 else f"₹{q3_sum:,.0f}"
    annual_val = q3_sum * 4
    annual_fmt = f"₹{(annual_val / 10000000):.2f}Cr" if annual_val >= 10000000 else f"₹{(annual_val / 100000):.1f}L"

    return {
        "has_forecast": True,
        "message": "",
        "monthly_forecasts": predictions,
        "q3_forecast": q3_fmt,
        "q3_delta": f"+{round((q3_sum / max(1.0, total_sales * 3)) * 100, 1)}%",
        "q3_confidence": model_confidence,
        "annual_target": annual_fmt,
        "annual_delta": "Projected from ML trend",
        "annual_confidence": model_confidence,
        "model_metrics": sales_metrics
    }


# Standalone ML Sales Forecast API
@app.post("/api/predict/sales")
def predict_sales(request: SalesRequest, user: dict = Depends(get_authenticated_user)):
    sales_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="ml_sales", user_id=user["id"], op_name="sales prediction") as guard:
        def _calc():
            model = sales_bundle["model"]
            features = sales_bundle["features"]
            input_data = pd.DataFrame(
                [[
                    request.month_index,
                    request.orders,
                    request.marketing_spend
                ]],
                columns=features
            )
            prediction = float(model.predict(input_data)[0])
            return {
                "predicted_revenue": round(prediction, 2),
                "currency": "INR"
            }
        return run_with_execution_timeout(_calc, timeout_seconds=30.0, op_name="sales prediction", guard=guard)


# Standalone ML Models Evaluation Metrics Endpoint
@app.get("/api/ai/models/metrics")
def get_model_evaluation_metrics(user: dict = Depends(get_authenticated_user)):
    return {
        "status": "success",
        "models": {
            "customer_churn": {
                "name": "Customer Churn Prediction",
                "algorithm": churn_bundle.get("metrics", {}).get("model_type", "RandomForestClassifier(n_estimators=300, max_depth=10)"),
                "features": churn_bundle["features"],
                "metrics": {
                    "accuracy": churn_bundle.get("metrics", {}).get("accuracy"),
                    "precision": churn_bundle.get("metrics", {}).get("precision"),
                    "recall": churn_bundle.get("metrics", {}).get("recall"),
                    "f1_score": churn_bundle.get("metrics", {}).get("f1_score"),
                    "roc_auc": churn_bundle.get("metrics", {}).get("roc_auc"),
                    "test_samples": churn_bundle.get("metrics", {}).get("test_samples"),
                    "train_samples": churn_bundle.get("metrics", {}).get("train_samples")
                },
                "evaluation": "Evaluated on 20% holdout test dataset with stratified sampling"
            },
            "sales_forecasting": {
                "name": "Sales Revenue Forecasting",
                "algorithm": sales_bundle.get("metrics", {}).get("model_type", "RandomForestRegressor(n_estimators=250, max_depth=12)"),
                "features": sales_bundle["features"],
                "metrics": {
                    "mae": sales_bundle.get("metrics", {}).get("mae"),
                    "rmse": sales_bundle.get("metrics", {}).get("rmse"),
                    "r2_score": sales_bundle.get("metrics", {}).get("r2_score"),
                    "test_samples": sales_bundle.get("metrics", {}).get("test_samples"),
                    "train_samples": sales_bundle.get("metrics", {}).get("train_samples")
                },
                "evaluation": "Evaluated on 20% holdout test split against holdout revenue values"
            },
            "inventory_demand": {
                "name": "Inventory Restock Demand Forecasting",
                "algorithm": inventory_bundle.get("metrics", {}).get("model_type", "RandomForestRegressor(n_estimators=300, max_depth=12)"),
                "features": inventory_bundle["features"],
                "metrics": {
                    "mae": inventory_bundle.get("metrics", {}).get("mae"),
                    "rmse": inventory_bundle.get("metrics", {}).get("rmse"),
                    "r2_score": inventory_bundle.get("metrics", {}).get("r2_score"),
                    "test_samples": inventory_bundle.get("metrics", {}).get("test_samples"),
                    "train_samples": inventory_bundle.get("metrics", {}).get("train_samples")
                },
                "evaluation": "Evaluated on 20% holdout test dataset across SKU demand trajectories"
            }
        }
    }


# ============================================================
# 7. AI BUSINESS HEALTH SCORE ENGINE (MULTI-TENANT)
# ============================================================

def compute_business_health(user_id: int, conn=None):
    close_after = False
    if conn is None:
        conn = get_db()
        close_after = True
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM customers WHERE user_id = ?),
            (SELECT COUNT(*) FROM products WHERE user_id = ?),
            (SELECT COUNT(*) FROM invoices WHERE user_id = ?),
            (SELECT COUNT(*) FROM employees WHERE user_id = ?),
            (SELECT COUNT(*) FROM profit_products WHERE user_id = ?)
        """,
        (user_id, user_id, user_id, user_id, user_id),
    )
    total_customers, total_products, total_invoices, total_employees, total_profit = cursor.fetchone()

    if total_customers == 0 and total_products == 0 and total_invoices == 0 and total_employees == 0 and total_profit == 0:
        now_str = datetime.now().strftime("%b %d, %Y, %I:%M %p")
        if close_after:
            conn.close()
        return {
            "status": "success",
            "score": 0,
            "overall_score": 0,
            "health_level": "New Workspace",
            "components": [],
            "components_map": {},
            "component_details": {},
            "weights": {},
            "reasons": [
                {
                    "type": "info",
                    "component": "setup",
                    "text": "Your workspace is ready. Add customers, products, and invoices to compute your Business Health Score."
                }
            ],
            "last_updated": now_str
        }

    # 1. Sales Growth (Weight: 20%)
    cursor.execute("SELECT COUNT(*), COALESCE(SUM(amount_num), 0) FROM invoices WHERE user_id = ? AND status = 'Paid'", (user_id,))
    paid_inv_count, paid_inv_sum = cursor.fetchone()

    growth_rate = 5.0 + min(15.0, paid_inv_count * 1.5) if paid_inv_count > 0 else 0.0
    sales_score = 95 if growth_rate >= 15 else (85 if growth_rate >= 8 else (70 if paid_inv_count > 0 else 0))

    # 2. Profit Margin (Weight: 20%) — derived strictly from recorded profit_products rows (zero hardcoded fallback)
    cursor.execute("SELECT SUM(sell * qty), SUM(buy * qty) FROM profit_products WHERE user_id = ?", (user_id,))
    p_row = cursor.fetchone()
    total_rev = p_row[0] or 0.0
    total_cost = p_row[1] or 0.0
    margin_pct = round(((total_rev - total_cost) / total_rev) * 100, 1) if total_rev > 0 else 0.0
    profit_score = 92 if margin_pct >= 40 else (80 if margin_pct >= 25 else (60 if margin_pct > 0 else 0))

    # 3. Inventory Health (Weight: 15%)
    cursor.execute("SELECT COUNT(*), SUM(CASE WHEN stock <= reorder THEN 1 ELSE 0 END) FROM products WHERE user_id = ?", (user_id,))
    inv_row = cursor.fetchone()
    p_total = inv_row[0] or 0
    low_stock_count = inv_row[1] or 0
    in_stock_count = max(0, p_total - low_stock_count)
    inv_score = 0 if p_total == 0 else max(10, min(100, int((in_stock_count / max(1, p_total)) * 100)))

    # 4. Customer Churn Risk (Weight: 15%)
    cursor.execute("SELECT COUNT(*), SUM(CASE WHEN status = 'At Risk' OR churn >= 50 THEN 1 ELSE 0 END) FROM customers WHERE user_id = ?", (user_id,))
    cust_row = cursor.fetchone()
    c_total = cust_row[0] or 0
    at_risk_count = cust_row[1] or 0
    churn_rate_pct = round((at_risk_count / max(1, c_total)) * 100, 1) if c_total > 0 else 0.0
    churn_score = 0 if c_total == 0 else max(20, min(100, int(100 - churn_rate_pct)))

    # 5. Outstanding Invoices (Weight: 15%)
    cursor.execute("""
    SELECT COUNT(*),
           SUM(CASE WHEN status = 'Paid' THEN 1 ELSE 0 END),
           SUM(CASE WHEN status = 'Overdue' THEN 1 ELSE 0 END),
           COALESCE(SUM(CASE WHEN status = 'Overdue' THEN amount_num ELSE 0 END), 0)
    FROM invoices
    WHERE user_id = ?
    """, (user_id,))
    inv_stats = cursor.fetchone()
    i_total = inv_stats[0] or 0
    paid_count = inv_stats[1] or 0
    overdue_count = inv_stats[2] or 0
    overdue_sum = inv_stats[3] or 0.0

    paid_ratio = (paid_count / i_total) if i_total > 0 else 0.0
    outstanding_score = 0 if i_total == 0 else max(15, min(100, int(paid_ratio * 80 + 20 - (overdue_count * 10))))

    # 6. Employee Performance (Weight: 15%) — computed strictly from actual employee records
    cursor.execute("SELECT AVG(performance), AVG(attendance), COUNT(*) FROM employees WHERE user_id = ?", (user_id,))
    emp_stats = cursor.fetchone()
    avg_performance = float(emp_stats[0] or 0.0)
    avg_attendance = float(emp_stats[1] or 0.0)
    e_total = emp_stats[2] or 0
    emp_score = 0 if e_total == 0 else max(30, min(100, int(round((avg_performance * 0.7) + (avg_attendance * 0.3)))))

    components = [
        {
            "key": "sales_growth",
            "name": "Sales Growth",
            "score": sales_score,
            "weight": 0.20,
            "weight_pct": "20%",
            "metric": f"+{growth_rate:.1f}% MoM" if paid_inv_count > 0 else "0 sales recorded",
            "status": "Strong" if sales_score >= 80 else ("Moderate" if sales_score >= 60 else "Action Needed")
        },
        {
            "key": "profit_margin",
            "name": "Profit Margin",
            "score": profit_score,
            "weight": 0.20,
            "weight_pct": "20%",
            "metric": f"{margin_pct:.1f}% margin",
            "status": "Healthy" if profit_score >= 80 else "Fair"
        },
        {
            "key": "inventory_health",
            "name": "Inventory Health",
            "score": inv_score,
            "weight": 0.15,
            "weight_pct": "15%",
            "metric": f"{in_stock_count}/{p_total} in stock" if p_total > 0 else "No catalog items",
            "status": "Good" if inv_score >= 75 else "Low Stock"
        },
        {
            "key": "customer_churn",
            "name": "Customer Churn Risk",
            "score": churn_score,
            "weight": 0.15,
            "weight_pct": "15%",
            "metric": f"{churn_rate_pct:.1f}% churn risk" if c_total > 0 else "0 customers",
            "status": "Low Risk" if churn_score >= 75 else "Elevated Risk"
        },
        {
            "key": "outstanding_invoices",
            "name": "Outstanding Invoices",
            "score": outstanding_score,
            "weight": 0.15,
            "weight_pct": "15%",
            "metric": f"{int(paid_ratio * 100)}% collected" if i_total > 0 else "0 invoices",
            "status": "On Track" if outstanding_score >= 70 else "Action Needed"
        },
        {
            "key": "employee_performance",
            "name": "Employee Performance",
            "score": emp_score,
            "weight": 0.15,
            "weight_pct": "15%",
            "metric": f"{avg_performance:.1f}% rating" if e_total > 0 else "0 staff members",
            "status": "High" if emp_score >= 85 else "Standard"
        }
    ]

    weighted_total = sum(c["score"] * c["weight"] for c in components)
    overall_score = int(round(weighted_total))

    if overall_score >= 88:
        health_level = "Excellent"
    elif overall_score >= 75:
        health_level = "Good"
    elif overall_score >= 60:
        health_level = "Needs Attention"
    elif overall_score >= 40:
        health_level = "At Risk"
    else:
        health_level = "Critical"

    reasons = []
    if paid_inv_count > 0:
        reasons.append({
            "type": "positive",
            "component": "sales_growth",
            "text": f"Recorded ₹{paid_inv_sum:,.0f} in collected sales revenue across {paid_inv_count} paid invoice(s)."
        })
    else:
        reasons.append({
            "type": "neutral",
            "component": "sales_growth",
            "text": "No completed invoice payments recorded yet. Issue invoices to track sales performance."
        })

    if low_stock_count > 0:
        reasons.append({
            "type": "negative",
            "component": "inventory_health",
            "text": f"{low_stock_count} product(s) are below safety reorder thresholds."
        })
    elif p_total > 0:
        reasons.append({
            "type": "positive",
            "component": "inventory_health",
            "text": "All catalog products maintain adequate inventory buffer levels."
        })

    if overdue_count > 0:
        reasons.append({
            "type": "negative",
            "component": "outstanding_invoices",
            "text": f"{overdue_count} invoice(s) are overdue totaling ₹{overdue_sum:,.0f}."
        })

    comp_dict = {c["key"]: c["score"] for c in components}
    comp_details = {
        c["key"]: {
            "score": c["score"],
            "weight": c["weight"],
            "metric": c["metric"],
            "status": "positive" if c["score"] >= 80 else ("warning" if c["score"] >= 60 else "danger")
        }
        for c in components
    }
    weights_dict = {c["key"]: c["weight"] for c in components}
    now_str = datetime.now().strftime("%b %d, %Y, %I:%M %p")

    if close_after:
        conn.close()

    return {
        "status": "success",
        "score": overall_score,
        "overall_score": overall_score,
        "health_level": health_level,
        "components": components,
        "components_map": comp_dict,
        "component_details": comp_details,
        "weights": weights_dict,
        "reasons": reasons,
        "last_updated": now_str
    }


# ============================================================
# 8. DASHBOARD & INSIGHTS APIS (MULTI-TENANT & REAL DB VALUES)
# ============================================================

@app.get("/api/business-health")
def get_business_health(user: dict = Depends(get_authenticated_user)):
    health_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="biz_health", user_id=user["id"], op_name="business health calculation"):
        return compute_business_health(user["id"])


def _format_compact_inr(amount: float) -> str:
    if amount >= 10000000:
        return f"₹{(amount / 10000000):.2f}Cr"
    if amount >= 100000:
        return f"₹{(amount / 100000):.1f}L"
    return f"₹{amount:,.0f}" if amount > 0 else "₹0"


@app.get("/api/dashboard/stats")
def get_dashboard_stats(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()

    # Active Customers count
    cursor.execute("SELECT COUNT(*) FROM customers WHERE user_id = ? AND status = 'Active'", (user["id"],))
    active_customers = cursor.fetchone()[0]

    # Invoices stats: Pending count
    cursor.execute("SELECT COUNT(*), COALESCE(SUM(amount_num), 0) FROM invoices WHERE user_id = ? AND status = 'Pending'", (user["id"],))
    pending_orders_count, pending_amount = cursor.fetchone()

    # Calendar-aware Paid revenue (Today & Current Calendar Month — never lifetime sum)
    cursor.execute(
        "SELECT COALESCE(amount_num, 0), issued, created_at FROM invoices WHERE user_id = ? AND status = 'Paid'",
        (user["id"],),
    )
    paid_rows = cursor.fetchall()
    now_dt = datetime.now()
    today_d = now_dt.date()
    curr_ym = (now_dt.year, now_dt.month)
    prev_ym = (now_dt.year - 1, 12) if now_dt.month == 1 else (now_dt.year, now_dt.month - 1)

    today_rev_dec = Decimal("0.00")
    monthly_rev_dec = Decimal("0.00")
    prev_month_rev_dec = Decimal("0.00")

    for raw_amt, raw_issued, raw_created in paid_rows:
        amt_dec = _quantize_money(_to_decimal(raw_amt, "0.00"))
        inv_d = _parse_record_date(raw_issued)
        if inv_d is None and raw_created:
            inv_d = _parse_record_date(raw_created)
        if inv_d is None:
            continue
        if inv_d == today_d:
            today_rev_dec += amt_dec
        ym = (inv_d.year, inv_d.month)
        if ym == curr_ym:
            monthly_rev_dec += amt_dec
        elif ym == prev_ym:
            prev_month_rev_dec += amt_dec

    today_revenue_num = float(today_rev_dec)
    monthly_rev_num = float(monthly_rev_dec)
    prev_month_rev_num = float(prev_month_rev_dec)

    if prev_month_rev_num > 0:
        pct_change = round(((monthly_rev_num - prev_month_rev_num) / prev_month_rev_num) * 100, 1)
        monthly_change_str = f"{pct_change:+.1f}%"
    elif monthly_rev_num > 0:
        monthly_change_str = "+100%"
    else:
        monthly_change_str = "0%"

    # Inventory stats
    cursor.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (user["id"],))
    total_products = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM products WHERE user_id = ? AND status = 'In Stock'", (user["id"],))
    in_stock_count = cursor.fetchone()[0]

    inventory_health_pct = round((in_stock_count / total_products) * 100) if total_products > 0 else 0

    # Low stock items
    cursor.execute("""
    SELECT * FROM products
    WHERE user_id = ? AND status IN ('Low Stock', 'Critical', 'Out of Stock')
    """, (user["id"],))
    low_stock_products = [dict(r) for r in cursor.fetchall()]

    health_info = compute_business_health(user["id"], conn=conn)
    overall_health = health_info["overall_score"]

    conn.close()

    formatted_today = f"₹{today_revenue_num:,.0f}" if today_revenue_num > 0 else "₹0"
    formatted_monthly = _format_compact_inr(monthly_rev_num)

    return {
        "kpis": {
            "today_revenue": formatted_today,
            "today_revenue_change": "0%",
            "monthly_revenue": formatted_monthly,
            "monthly_revenue_change": monthly_change_str,
            "active_customers": f"{active_customers:,}",
            "active_customers_change": "0%",
            "pending_orders": f"{pending_orders_count}",
            "pending_orders_change": f"{pending_orders_count} awaiting" if pending_orders_count > 0 else "0",
            "inventory_health": f"{inventory_health_pct}%",
            "inventory_health_change": "Optimal" if inventory_health_pct >= 75 else ("Attention needed" if total_products > 0 else "No products"),
            "business_health": f"{overall_health}/100",
            "business_health_change": f"{health_info['health_level']}"
        },
        "low_stock_alerts": low_stock_products
    }


@app.get("/api/dashboard/insights")
def get_dashboard_insights(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()

    settings_bundle, _ = _load_user_settings_bundle(cursor, user["id"])
    if not settings_bundle.get("ai_proactive_insights", True):
        conn.close()
        return [{
            "text": "Proactive AI insights are currently paused in Settings.",
            "type": "info"
        }]

    cursor.execute("SELECT COUNT(*) FROM customers WHERE user_id = ? AND churn >= 50", (user["id"],))
    high_churn_count = cursor.fetchone()[0]

    cursor.execute("SELECT name, stock, reorder FROM products WHERE user_id = ? AND status IN ('Critical', 'Out of Stock') LIMIT 1", (user["id"],))
    crit_prod = cursor.fetchone()

    cursor.execute("SELECT COUNT(*), COALESCE(SUM(amount_num), 0) FROM invoices WHERE user_id = ? AND status = 'Pending'", (user["id"],))
    pending_count, pending_sum = cursor.fetchone()

    cursor.execute("SELECT COUNT(*) FROM customers WHERE user_id = ?", (user["id"],))
    total_cust = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (user["id"],))
    total_prod = cursor.fetchone()[0]

    conn.close()

    insights = []
    if total_cust == 0 and total_prod == 0:
        insights.append({
            "text": "Welcome to your Business Operations Copilot! Add your initial catalog products and customers to generate AI insights.",
            "type": "info"
        })
        insights.append({
            "text": "Your workspace is fully isolated. All customer intelligence, inventory, and invoices are strictly private to your account.",
            "type": "positive"
        })
        return insights

    if high_churn_count > 0:
        insights.append({
            "text": f"{high_churn_count} customer account(s) show elevated churn probability. Customer Success outreach is recommended.",
            "type": "warning"
        })
    else:
        insights.append({
            "text": "Customer retention indicators are healthy with minimal churn risk detected.",
            "type": "positive"
        })

    if crit_prod:
        insights.append({
            "text": f"'{crit_prod[0]}' is low on stock ({crit_prod[1]} units remaining). Emergency restock recommended.",
            "type": "danger"
        })

    if pending_count > 0:
        insights.append({
            "text": f"{pending_count} pending invoice(s) totaling ₹{pending_sum:,.0f} scheduled for collection.",
            "type": "info"
        })

    return insights


@app.get("/api/dashboard/activity")
def get_dashboard_activity(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT icon, text, category, color, created_at
    FROM business_activities
    WHERE user_id = ?
    ORDER BY id DESC LIMIT 10
    """, (user["id"],))
    rows = cursor.fetchall()
    conn.close()

    def format_relative_time(created_str: str) -> str:
        try:
            dt = datetime.strptime(created_str, "%Y-%m-%d %H:%M:%S")
            diff = datetime.now() - dt
            seconds = int(diff.total_seconds())
            if seconds < 60:
                return "Just now"
            elif seconds < 3600:
                return f"{seconds // 60} min ago"
            elif seconds < 86400:
                return f"{seconds // 3600} hr ago"
            else:
                return f"{diff.days}d ago"
        except Exception:
            return "Recently"

    activities = []
    for r in rows:
        activities.append({
            "icon": r["icon"] or "Activity",
            "text": r["text"],
            "time": format_relative_time(r["created_at"]),
            "color": r["color"] or "text-indigo-500"
        })

    return activities


# ============================================================
# 9. AI COPILOT INTERACTIVE CHAT API (DATABASE-AWARE)
# ============================================================

@app.post("/api/copilot/chat")
def copilot_chat(req: CopilotChatRequest, user: dict = Depends(get_authenticated_user)):
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty.")
    if len(req.message) > 2000:
        raise HTTPException(status_code=422, detail="Message exceeds maximum allowed length of 2000 characters.")
    copilot_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="ai_copilot", user_id=user["id"], op_name="AI Copilot chat"):
        query = req.message.lower().strip()
        conn = get_db()
        cursor = conn.cursor()

        if any(w in query for w in ["revenue", "sales", "today", "income", "money"]):
            cursor.execute("SELECT COALESCE(SUM(amount_num), 0) FROM invoices WHERE user_id = ? AND status = 'Paid'", (user["id"],))
            paid_rev = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM invoices WHERE user_id = ?", (user["id"],))
            total_inv = cursor.fetchone()[0]

            if total_inv == 0:
                response_text = (
                    f"You do not have any invoices recorded in your workspace yet.\n\n"
                    f"To start tracking revenue, navigate to **Invoices** and click **New Invoice**."
                )
                chart = False
            else:
                response_text = (
                    f"Here is your revenue summary from your live database:\n\n"
                    f"- **Total Collected Revenue:** ₹{paid_rev:,.0f}\n"
                    f"- **Total Invoices Issued:** {total_inv}\n\n"
                    f"You can view detailed monthly breakdowns and seasonal projections on the **Sales Analytics** page."
                )
                chart = True

        elif any(w in query for w in ["churn", "at risk", "retention", "customer"]):
            cursor.execute("SELECT name, company, churn, ltv FROM customers WHERE user_id = ? AND churn >= 40 ORDER BY churn DESC", (user["id"],))
            risky = cursor.fetchall()
            if not risky:
                cursor.execute("SELECT COUNT(*) FROM customers WHERE user_id = ?", (user["id"],))
                total_cust = cursor.fetchone()[0]
                if total_cust == 0:
                    response_text = "You currently have 0 customers registered. Add customers from the **Customers** page to track churn."
                else:
                    response_text = "Great news! None of your customers show high churn risk (>40%) right now."
            else:
                list_str = "\n".join([f"- **{r['name']}** ({r['company']}): **{r['churn']}% churn risk**" for r in risky])
                response_text = (
                    f"The AI Churn Prediction model identified the following accounts requiring attention:\n\n"
                    f"{list_str}\n\n"
                    f"**Recommendation:** Schedule a proactive satisfaction check-in and consider extending a contract incentive."
                )
            chart = False

        elif any(w in query for w in ["inventory", "stock", "reorder", "product"]):
            cursor.execute("SELECT name, stock, reorder, status FROM products WHERE user_id = ? AND status IN ('Critical', 'Low Stock', 'Out of Stock')", (user["id"],))
            low_items = cursor.fetchall()
            if not low_items:
                cursor.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (user["id"],))
                p_cnt = cursor.fetchone()[0]
                if p_cnt == 0:
                    response_text = "Your inventory catalog is currently empty. Add products from the **Inventory** page."
                else:
                    response_text = "All catalog products currently maintain healthy inventory levels above their reorder points."
            else:
                items_str = "\n".join([f"- **{r['name']}**: {r['stock']} units left (Reorder: {r['reorder']}) — *{r['status']}*" for r in low_items])
                response_text = (
                    f"Here is your current restock priority based on inventory demand analysis:\n\n"
                    f"{items_str}\n\n"
                    f"**Recommended Action:** Create restock orders for items near or below their threshold."
                )
            chart = False

        elif any(w in query for w in ["employee", "staff", "team"]):
            cursor.execute("SELECT name, role, dept, performance FROM employees WHERE user_id = ? ORDER BY performance DESC LIMIT 5", (user["id"],))
            top_emps = cursor.fetchall()
            if not top_emps:
                response_text = "You do not have any employees listed in your team directory yet. Add them from the **Employees** page."
            else:
                emp_str = "\n".join([f"- **{r['name']}** ({r['role']}, {r['dept']}): **{r['performance']}%** performance" for r in top_emps])
                response_text = f"Here is the top performing personnel in your team:\n\n{emp_str}"
            chart = False

        else:
            cursor.execute("SELECT COUNT(*) FROM customers WHERE user_id = ?", (user["id"],))
            c_cnt = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM products WHERE user_id = ?", (user["id"],))
            p_cnt = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM invoices WHERE user_id = ?", (user["id"],))
            i_cnt = cursor.fetchone()[0]

            response_text = (
                f"I checked your live business workspace:\n\n"
                f"- **Active Customers:** {c_cnt}\n"
                f"- **Catalog Products:** {p_cnt}\n"
                f"- **Invoices Tracked:** {i_cnt}\n\n"
                f"You can ask me questions about your revenue, inventory restocking, churn analysis, or business health."
            )
            chart = False

        conn.close()
        return {
            "role": "ai",
            "content": response_text,
            "chart": chart
        }


# ============================================================
# 10. REPORTS & PROFIT ANALYZER APIS (MULTI-TENANT)
# ============================================================

REPORT_CANONICAL_ALIASES = {
    "financial": "financial",
    "revenue": "financial",
    "invoices": "financial",
    "customer": "customers",
    "customers": "customers",
    "inventory": "inventory",
    "employee": "employees",
    "employees": "employees",
    "sales": "sales",
    "insights": "insights",
    "ai_insights": "insights",
    "ai-insights": "insights",
    "profit": "profit",
}
ALLOWED_REPORT_TYPES = set(REPORT_CANONICAL_ALIASES.keys())


REPORT_TITLES = {
    "financial": "Revenue Report",
    "customers": "Customer Report",
    "inventory": "Inventory Report",
    "employees": "Employee Report",
    "sales": "Sales Report",
    "insights": "AI Insights Report",
    "profit": "Profit Analyzer Report",
}

REPORT_BOUNDED_CHUNK_SIZE = 500
REPORT_MAX_SCAN_ROWS = 25000
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CSV_PURE_NEGATIVE_NUMBER_RE = re.compile(r"^-\d+(?:\.\d+)?$")


def _parse_iso_filter_date(raw_val: Optional[str], field_name: str):
    if raw_val is None or not str(raw_val).strip():
        return None
    try:
        return datetime.strptime(str(raw_val).strip(), "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Invalid {field_name} format. Expected YYYY-MM-DD.")


def _date_in_range(raw_val: Any, start_d, end_d) -> bool:
    if start_d is None and end_d is None:
        return True
    parsed = _parse_record_date(raw_val)
    if parsed is None:
        return False
    if start_d is not None and parsed < start_d:
        return False
    if end_d is not None and parsed > end_d:
        return False
    return True


def _format_inr(amount_dec: Decimal) -> str:
    q = _quantize_money(amount_dec)
    if q != q.to_integral_value():
        return f"₹{float(q):,.2f}"
    return f"₹{int(q):,}"


def _sanitize_csv_cell(val: Any) -> str:
    """Neutralizes spreadsheet formula injection (CWE-1236) while keeping valid negative scalars."""
    s = "" if val is None else str(val)
    if s and s[0] in _CSV_FORMULA_PREFIXES:
        if not (s[0] == "-" and _CSV_PURE_NEGATIVE_NUMBER_RE.match(s.strip())):
            return "'" + s
    return s


def _build_csv_bytes(headers: List[str], rows: List[List[Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow([_sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([_sanitize_csv_cell(cell) for cell in row])
    return buf.getvalue().encode("utf-8-sig")


def _pdf_safe_text(val: Any) -> str:
    """Normalizes currency and whitespace into clean Latin-1 text for PyMuPDF Base-14 fonts."""
    if val is None:
        return ""
    s = str(val).replace("₹", "INR ").replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    return s.encode("latin-1", errors="replace").decode("latin-1").strip()


def _truncate_to_width(text_val: str, max_chars: int) -> str:
    if max_chars <= 3 or len(text_val) <= max_chars:
        return text_val[:max_chars] if max_chars > 0 else ""
    return text_val[: max_chars - 3] + "..."


def _fetch_rows_bounded(
    cursor,
    select_sql: str,
    params: tuple,
    chunk_size: int = REPORT_BOUNDED_CHUNK_SIZE,
    max_rows: int = REPORT_MAX_SCAN_ROWS,
):
    """Fetches tenant rows cleanly in bounded chunks to avoid silent fixed-cap truncation."""
    collected = []
    offset = 0
    truncated = False
    while len(collected) < max_rows:
        fetch_n = min(chunk_size, max_rows - len(collected))
        cursor.execute(f"{select_sql} LIMIT ? OFFSET ?", (*params, fetch_n, offset))
        batch = cursor.fetchall()
        if not batch:
            break
        collected.extend(batch)
        if len(batch) < fetch_n:
            break
        offset += fetch_n
    else:
        cursor.execute(f"{select_sql} LIMIT 1 OFFSET ?", (*params, max_rows))
        if cursor.fetchone() is not None:
            truncated = True
    return collected, truncated


def _invoice_sort_key(issued_val: Any, created_val: Any, inv_id_val: Any):
    issued_d = _parse_record_date(issued_val) or date(1900, 1, 1)
    created_s = str(created_val or "")
    return (issued_d, created_s, str(inv_id_val or ""))


def _build_canonical_report(conn, user_id: int, canonical_type: str, start_d, end_d) -> Dict[str, Any]:
    cursor = conn.cursor()
    truncated = False

    if canonical_type == "customers":
        raw_rows, truncated = _fetch_rows_bounded(
            cursor,
            "SELECT name, company, ltv, orders, status, total_spend, joined FROM customers WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        )
        filtered_rows = [r for r in raw_rows if _date_in_range(r[6], start_d, end_d)]
        cust_rows = [[r[0], r[1], r[2], str(r[3]), r[4]] for r in filtered_rows]
        active_cust = sum(1 for r in filtered_rows if str(r[4]).strip().lower() == "active")
        at_risk_cust = sum(1 for r in filtered_rows if str(r[4]).strip().lower() == "at risk")
        total_spend = sum((_quantize_money(_to_decimal(r[5], "0.00")) for r in filtered_rows), Decimal("0.00"))
        return {
            "report_type": canonical_type,
            "headers": ["Customer", "Company / Segment", "LTV", "Orders", "Status"],
            "rows": cust_rows,
            "summary": [
                {"label": "Total Customers", "value": str(len(filtered_rows))},
                {"label": "Active Customers", "value": str(active_cust)},
                {"label": "At Risk", "value": str(at_risk_cust)},
                {"label": "Total Customer Spend", "value": _format_inr(total_spend)},
            ],
            "truncated": truncated,
        }

    if canonical_type == "inventory":
        raw_rows, truncated = _fetch_rows_bounded(
            cursor,
            "SELECT name, sku, stock, reorder, status, price_num, price FROM products WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        )
        prod_rows = [[r[0], r[1], str(r[2]), str(r[3]), r[4]] for r in raw_rows]
        low_stock = sum(1 for r in raw_rows if str(r[4]).strip() in ("Low Stock", "Critical", "Out of Stock"))
        total_units = sum(int(r[2] or 0) for r in raw_rows)
        catalog_val = sum(
            (
                _quantize_money(_to_decimal(_resolve_product_price_num(r[6], r[5]), "0.00") * _to_decimal(r[2], "0"))
                for r in raw_rows
            ),
            Decimal("0.00"),
        )
        return {
            "report_type": canonical_type,
            "headers": ["Product", "SKU", "Stock", "Reorder Level", "Status"],
            "rows": prod_rows,
            "summary": [
                {"label": "Total SKUs", "value": str(len(raw_rows))},
                {"label": "Low Stock / Critical", "value": str(low_stock)},
                {"label": "Total Units on Hand", "value": f"{total_units:,}"},
                {"label": "Inventory Valuation", "value": _format_inr(catalog_val)},
            ],
            "truncated": truncated,
        }

    if canonical_type == "employees":
        raw_rows, truncated = _fetch_rows_bounded(
            cursor,
            "SELECT name, dept, salary, attendance, performance FROM employees WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        )
        emp_rows = [[r[0], r[1], r[2], f"{r[3]}%", f"{r[4]}%"] for r in raw_rows]
        cnt = len(raw_rows)
        avg_att = round(sum(float(r[3] or 0.0) for r in raw_rows) / cnt, 1) if cnt > 0 else 0.0
        avg_perf = round(sum(float(r[4] or 0.0) for r in raw_rows) / cnt, 1) if cnt > 0 else 0.0
        return {
            "report_type": canonical_type,
            "headers": ["Name", "Department", "Salary", "Attendance", "Performance"],
            "rows": emp_rows,
            "summary": [
                {"label": "Total Employees", "value": str(cnt)},
                {"label": "Average Attendance", "value": f"{avg_att:g}%"},
                {"label": "Average Performance", "value": f"{avg_perf:g}%"},
            ],
            "truncated": truncated,
        }

    if canonical_type == "sales":
        raw_invs, t1 = _fetch_rows_bounded(
            cursor,
            "SELECT id, client, amount_num, status, issued, items, created_at FROM invoices WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        )
        inv_list = [r for r in raw_invs if _date_in_range(r[4], start_d, end_d)]
        inv_by_id = {r[0]: r for r in inv_list}
        all_items, t2 = _fetch_rows_bounded(
            cursor,
            "SELECT invoice_id, product_name, quantity, line_total FROM invoice_items WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        )
        truncated = t1 or t2
        items_seen_invoices = set()
        sales_agg: Dict[str, Dict[str, Any]] = {}
        for inv_id, prod_name, qty, line_tot in all_items:
            if inv_id not in inv_by_id:
                continue
            items_seen_invoices.add(inv_id)
            key = str(prod_name or "General Product")
            entry = sales_agg.setdefault(
                key,
                {"units": 0, "orders": set(), "revenue": Decimal("0.00"), "paid": Decimal("0.00")},
            )
            entry["units"] += int(qty or 0)
            entry["orders"].add(inv_id)
            lt_dec = _quantize_money(_to_decimal(line_tot, "0.00"))
            entry["revenue"] += lt_dec
            if str(inv_by_id[inv_id][3] or "").strip().lower() == "paid":
                entry["paid"] += lt_dec
        for inv_id, _client, amt_num, status, _issued, items_desc, _created_at in inv_list:
            if inv_id in items_seen_invoices:
                continue
            key = (str(items_desc or "").strip() or "General Invoice")[:60]
            entry = sales_agg.setdefault(
                key,
                {"units": 0, "orders": set(), "revenue": Decimal("0.00"), "paid": Decimal("0.00")},
            )
            entry["units"] += 1
            entry["orders"].add(inv_id)
            amt_dec = _quantize_money(_to_decimal(amt_num, "0.00"))
            entry["revenue"] += amt_dec
            if str(status or "").strip().lower() == "paid":
                entry["paid"] += amt_dec

        sorted_sales = sorted(sales_agg.items(), key=lambda kv: kv[1]["revenue"], reverse=True)
        sales_rows = [
            [
                name,
                str(meta["units"]),
                str(len(meta["orders"])),
                _format_inr(meta["revenue"]),
                _format_inr(meta["paid"]),
            ]
            for name, meta in sorted_sales
        ]
        total_sales_rev = sum((_quantize_money(_to_decimal(r[2], "0.00")) for r in inv_list), Decimal("0.00"))
        paid_sales_rev = sum(
            (_quantize_money(_to_decimal(r[2], "0.00")) for r in inv_list if str(r[3] or "").strip().lower() == "paid"),
            Decimal("0.00"),
        )
        total_units_sold = sum(meta["units"] for meta in sales_agg.values())
        return {
            "report_type": canonical_type,
            "headers": ["Product / Service", "Units Sold", "Invoices", "Billed Sales", "Collected"],
            "rows": sales_rows,
            "summary": [
                {"label": "Total Billed Sales", "value": _format_inr(total_sales_rev)},
                {"label": "Collected Sales", "value": _format_inr(paid_sales_rev)},
                {"label": "Total Orders", "value": str(len(inv_list))},
                {"label": "Units Sold", "value": str(total_units_sold)},
            ],
            "truncated": truncated,
        }

    if canonical_type == "insights":
        health = compute_business_health(user_id, conn=conn)
        comp_details = health.get("component_details") or {}
        weights_map = health.get("weights") or {}
        raw_comps = health.get("components")
        insight_rows = []
        if isinstance(comp_details, dict) and comp_details:
            for key, detail in comp_details.items():
                if not isinstance(detail, dict):
                    continue
                w_val = float(detail.get("weight", weights_map.get(key, 0.0)))
                w_pct = int(round(w_val * 100)) if w_val <= 1.0 else int(round(w_val))
                s_val = int(round(float(detail.get("score", 0.0))))
                insight_rows.append([
                    key.replace("_", " ").title(),
                    f"{w_pct}%",
                    f"{s_val}/100",
                    str(detail.get("status", "neutral")),
                    str(detail.get("metric", "")),
                ])
        elif isinstance(raw_comps, list) and raw_comps:
            for c in raw_comps:
                if not isinstance(c, dict):
                    continue
                w_val = float(c.get("weight", 0.0))
                w_pct = int(round(w_val * 100)) if w_val <= 1.0 else int(round(w_val))
                s_val = int(round(float(c.get("score", 0.0))))
                insight_rows.append([
                    str(c.get("name", c.get("label", ""))),
                    f"{w_pct}%",
                    f"{s_val}/100",
                    str(c.get("status", "")),
                    str(c.get("metric", c.get("detail", ""))),
                ])
        reasons = health.get("reasons") or []
        top_note = str(reasons[0].get("text", "Workspace ready")) if reasons else "Workspace analyzed"
        return {
            "report_type": canonical_type,
            "headers": ["Operational Dimension", "Weight", "Score", "Status", "Key Insight"],
            "rows": insight_rows,
            "summary": [
                {"label": "Overall Health Score", "value": f"{health.get('overall_score', 0)}/100"},
                {"label": "Health Level", "value": str(health.get("health_level", "New Workspace"))},
                {"label": "Dimensions Evaluated", "value": str(len(insight_rows))},
                {"label": "Primary Insight", "value": top_note[:80]},
            ],
            "truncated": False,
        }

    if canonical_type == "profit":
        raw_rows, truncated = _fetch_rows_bounded(
            cursor,
            "SELECT name, category, buy, sell, qty FROM profit_products WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        )
        p_rows = []
        tot_rev = Decimal("0.00")
        tot_cost = Decimal("0.00")
        for name, cat, buy, sell, qty in raw_rows:
            b_dec = _to_decimal(buy, "0.00")
            s_dec = _to_decimal(sell, "0.00")
            q_dec = _to_decimal(qty, "0")
            rev_dec = _quantize_money(s_dec * q_dec)
            cost_dec = _quantize_money(b_dec * q_dec)
            prof_dec = rev_dec - cost_dec
            tot_rev += rev_dec
            tot_cost += cost_dec
            p_rows.append([name, cat, _format_inr(b_dec), _format_inr(s_dec), str(int(q_dec)), _format_inr(prof_dec)])
        return {
            "report_type": canonical_type,
            "headers": ["Product", "Category", "Buy Cost", "Sell Price", "Qty", "Net Profit"],
            "rows": p_rows,
            "summary": [
                {"label": "Tracked Products", "value": str(len(raw_rows))},
                {"label": "Total Revenue", "value": _format_inr(tot_rev)},
                {"label": "Net Profit", "value": _format_inr(tot_rev - tot_cost)},
            ],
            "truncated": truncated,
        }

    # canonical_type == "financial" (Revenue Report)
    all_invs, truncated = _fetch_rows_bounded(
        cursor,
        "SELECT COALESCE(NULLIF(invoice_number, ''), id) AS display_number, client, amount, status, issued, COALESCE(amount_num, 0), created_at, id FROM invoices WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    )
    filtered_invs = [r for r in all_invs if _date_in_range(r[4], start_d, end_d)]
    filtered_invs.sort(key=lambda r: _invoice_sort_key(r[4], r[6], r[7]), reverse=True)
    inv_rows = [[r[0], r[1], r[2], r[3], r[4]] for r in filtered_invs]
    paid_sum = sum(
        (_quantize_money(_to_decimal(r[5], "0.00")) for r in filtered_invs if str(r[3] or "").strip().lower() == "paid"),
        Decimal("0.00"),
    )
    billed_sum = sum((_quantize_money(_to_decimal(r[5], "0.00")) for r in filtered_invs), Decimal("0.00"))
    paid_count = sum(1 for r in filtered_invs if str(r[3] or "").strip().lower() == "paid")
    return {
        "report_type": canonical_type,
        "headers": ["Invoice #", "Client", "Amount", "Status", "Issued Date"],
        "rows": inv_rows,
        "summary": [
            {"label": "Total Invoices", "value": str(len(filtered_invs))},
            {"label": "Paid Invoices", "value": str(paid_count)},
            {"label": "Collected Revenue", "value": _format_inr(paid_sum)},
            {"label": "Total Billed", "value": _format_inr(billed_sum)},
        ],
        "truncated": truncated,
    }


def generate_report_pdf_bytes(
    title: str,
    company_name: str,
    headers: List[str],
    rows: List[List[Any]],
    summary: List[Dict[str, str]],
    date_range_label: str = "All Dates",
) -> bytes:
    """Renders genuine paginated A4 PDF documents for Reports and Profit Analyzer using PyMuPDF."""
    doc = pymupdf.open()
    num_cols = max(1, len(headers))
    landscape = num_cols >= 6
    page_w = 841.9 if landscape else 595.3
    page_h = 595.3 if landscape else 841.9
    margin_x = 36.0
    usable_w = page_w - (2 * margin_x)
    footer_y = page_h - 32.0

    PRIMARY = (0.20, 0.28, 0.60)
    DARK_TEXT = (0.09, 0.12, 0.18)
    MUTED_TEXT = (0.42, 0.47, 0.55)
    BORDER_COLOR = (0.86, 0.89, 0.93)
    BG_LIGHT = (0.96, 0.97, 1.00)
    HEADER_BG = (0.93, 0.94, 0.98)

    safe_title = _pdf_safe_text(title or "Business Report")
    safe_company = _pdf_safe_text(company_name or "AI Business Operations Copilot")
    safe_date_range = _pdf_safe_text(date_range_label or "All Dates")
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    col_w = usable_w / num_cols
    max_cell_chars = max(8, int((col_w - 10) / 4.8))

    def _draw_table_header(pg, top_y: float) -> float:
        pg.draw_rect(pymupdf.Rect(margin_x, top_y, page_w - margin_x, top_y + 22), color=None, fill=HEADER_BG)
        pg.draw_line(pymupdf.Point(margin_x, top_y + 22), pymupdf.Point(page_w - margin_x, top_y + 22), color=PRIMARY, width=1.0)
        for ci, h in enumerate(headers):
            hx = margin_x + ci * col_w + 5
            pg.insert_text((hx, top_y + 15), _truncate_to_width(_pdf_safe_text(h).upper(), max_cell_chars), fontsize=7.5, fontname="hebo", color=PRIMARY)
        return top_y + 22

    page = doc.new_page(width=page_w, height=page_h)
    page.draw_rect(pymupdf.Rect(margin_x, 28, page_w - margin_x, 86), color=None, fill=BG_LIGHT)
    page.draw_line(pymupdf.Point(margin_x, 86), pymupdf.Point(page_w - margin_x, 86), color=PRIMARY, width=2.0)
    page.insert_text((margin_x + 12, 50), safe_title, fontsize=15, fontname="hebo", color=PRIMARY)
    page.insert_text((margin_x + 12, 66), f"{safe_company}  |  Period: {safe_date_range}", fontsize=8.5, fontname="helv", color=MUTED_TEXT)
    page.insert_text((page_w - margin_x - 165, 50), "AI Business Operations Copilot", fontsize=8.5, fontname="hebo", color=DARK_TEXT)
    page.insert_text((page_w - margin_x - 165, 66), f"Generated: {generated_at}", fontsize=8, fontname="helv", color=MUTED_TEXT)

    curr_y = 98.0
    if summary:
        cards_per_row = min(4, len(summary))
        card_gap = 8.0
        card_w = (usable_w - (card_gap * (cards_per_row - 1))) / cards_per_row
        card_h = 38.0
        for si, item in enumerate(summary):
            r_idx = si // cards_per_row
            c_idx = si % cards_per_row
            cx = margin_x + c_idx * (card_w + card_gap)
            cy = curr_y + r_idx * (card_h + 6)
            page.draw_rect(pymupdf.Rect(cx, cy, cx + card_w, cy + card_h), color=BORDER_COLOR, fill=(0.99, 0.99, 1.0), width=0.7)
            lbl = _truncate_to_width(_pdf_safe_text(item.get("label", "")), max(12, int((card_w - 14) / 4.4)))
            val = _truncate_to_width(_pdf_safe_text(item.get("value", "")), max(12, int((card_w - 14) / 5.2)))
            page.insert_text((cx + 8, cy + 14), lbl, fontsize=7.5, fontname="helv", color=MUTED_TEXT)
            page.insert_text((cx + 8, cy + 29), val, fontsize=10, fontname="hebo", color=DARK_TEXT)
        total_card_rows = (len(summary) + cards_per_row - 1) // cards_per_row
        curr_y += total_card_rows * (card_h + 6) + 8

    curr_y = _draw_table_header(page, curr_y)
    row_h = 20.0

    if not rows:
        page.draw_rect(pymupdf.Rect(margin_x, curr_y + 6, page_w - margin_x, curr_y + 42), color=BORDER_COLOR, fill=(0.99, 0.99, 1.0))
        page.insert_text((margin_x + 14, curr_y + 28), "No records found matching the selected report filters.", fontsize=9, fontname="helv", color=MUTED_TEXT)
    else:
        for idx, row in enumerate(rows):
            if curr_y + row_h > footer_y - 10:
                page = doc.new_page(width=page_w, height=page_h)
                page.insert_text((margin_x, 30), f"{safe_title} (Continued)", fontsize=10.5, fontname="hebo", color=PRIMARY)
                page.draw_line(pymupdf.Point(margin_x, 38), pymupdf.Point(page_w - margin_x, 38), color=BORDER_COLOR, width=1.0)
                curr_y = _draw_table_header(page, 46.0)

            fill_col = (0.985, 0.988, 1.0) if idx % 2 == 1 else (1.0, 1.0, 1.0)
            page.draw_rect(pymupdf.Rect(margin_x, curr_y, page_w - margin_x, curr_y + row_h), color=None, fill=fill_col)
            page.draw_line(pymupdf.Point(margin_x, curr_y + row_h), pymupdf.Point(page_w - margin_x, curr_y + row_h), color=BORDER_COLOR, width=0.5)
            for ci in range(num_cols):
                raw_cell = row[ci] if ci < len(row) else ""
                cell_txt = _truncate_to_width(_pdf_safe_text(raw_cell), max_cell_chars)
                cx = margin_x + ci * col_w + 5
                page.insert_text((cx, curr_y + 13.5), cell_txt, fontsize=8, fontname="helv", color=DARK_TEXT)
            curr_y += row_h

    total_pages = doc.page_count
    for p_idx in range(total_pages):
        pg = doc[p_idx]
        pg.draw_line(pymupdf.Point(margin_x, footer_y - 8), pymupdf.Point(page_w - margin_x, footer_y - 8), color=BORDER_COLOR, width=0.6)
        pg.insert_text((margin_x, footer_y + 4), f"{safe_company}  |  Confidential Business Report", fontsize=7.5, fontname="helv", color=MUTED_TEXT)
        pg.insert_text((page_w - margin_x - 65, footer_y + 4), f"Page {p_idx + 1} of {total_pages}", fontsize=7.5, fontname="helv", color=MUTED_TEXT)

    return doc.tobytes()


def _validate_and_load_report(
    report_type: str,
    start_date: Optional[str],
    end_date: Optional[str],
    user: dict,
) -> tuple[str, Dict[str, Any], str]:
    clean_type = (report_type or "").lower().strip()
    if clean_type not in REPORT_CANONICAL_ALIASES or len(clean_type) > 50:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid report type '{report_type}'. Allowed types: {', '.join(sorted(ALLOWED_REPORT_TYPES))}"
        )
    start_d = _parse_iso_filter_date(start_date, "start_date")
    end_d = _parse_iso_filter_date(end_date, "end_date")
    if start_d is not None and end_d is not None and start_d > end_d:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")

    canonical_type = REPORT_CANONICAL_ALIASES[clean_type]
    report_limiter.check_and_record(user["id"])
    date_label = (
        f"{start_date or 'Beginning'} to {end_date or 'Present'}"
        if (start_date or end_date)
        else "All Dates"
    )
    with ConcurrencyGuard(resource_type="report_gen", user_id=user["id"], op_name="report generation"):
        conn = get_db()
        try:
            data = _build_canonical_report(conn, user["id"], canonical_type, start_d, end_d)
        finally:
            try:
                conn.close()
            except Exception:
                pass
    return canonical_type, data, date_label


@app.get("/api/reports/{report_type}")
def get_report_data(
    report_type: str,
    start_date: Optional[str] = Query(default=None, max_length=20),
    end_date: Optional[str] = Query(default=None, max_length=20),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    user: dict = Depends(get_authenticated_user),
):
    canonical_type, data, _ = _validate_and_load_report(report_type, start_date, end_date, user)
    all_rows = data.get("rows") or []
    total_rows = len(all_rows)
    total_pages = max(1, (total_rows + page_size - 1) // page_size)
    offset = (page - 1) * page_size
    paged_rows = all_rows[offset : offset + page_size]

    return {
        "report_type": canonical_type,
        "headers": data["headers"],
        "rows": paged_rows,
        "summary": data["summary"],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total_rows": total_rows,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1,
        },
        "truncated": bool(data.get("truncated", False)),
    }


@app.get("/api/reports/{report_type}/csv")
def export_report_csv(
    report_type: str,
    start_date: Optional[str] = Query(default=None, max_length=20),
    end_date: Optional[str] = Query(default=None, max_length=20),
    user: dict = Depends(get_authenticated_user),
):
    canonical_type, data, _ = _validate_and_load_report(report_type, start_date, end_date, user)
    csv_bytes = _build_csv_bytes(data["headers"], data["rows"])
    title = REPORT_TITLES.get(canonical_type, f"{canonical_type.title()} Report")
    filename = re.sub(r"[^a-zA-Z0-9_\-]", "_", title) + ".csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Truncated": "true" if data.get("truncated") else "false",
        },
    )


@app.get("/api/reports/{report_type}/pdf")
def export_report_pdf(
    report_type: str,
    start_date: Optional[str] = Query(default=None, max_length=20),
    end_date: Optional[str] = Query(default=None, max_length=20),
    user: dict = Depends(get_authenticated_user),
):
    canonical_type, data, date_label = _validate_and_load_report(report_type, start_date, end_date, user)
    title = REPORT_TITLES.get(canonical_type, f"{canonical_type.title()} Report")
    company_name = user.get("company") or "AI Business Operations Copilot"
    pdf_bytes = run_with_execution_timeout(
        lambda: generate_report_pdf_bytes(title, company_name, data["headers"], data["rows"], data["summary"], date_label),
        timeout_seconds=15.0,
        op_name="report PDF export",
    )
    filename = re.sub(r"[^a-zA-Z0-9_\-]", "_", title) + ".pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": "application/pdf",
            "X-Report-Truncated": "true" if data.get("truncated") else "false",
        },
    )


def _compute_profit_export_payload(conn, user_id: int, category: Optional[str], search: Optional[str]) -> Dict[str, Any]:
    cursor = conn.cursor()
    raw_rows, _ = _fetch_rows_bounded(
        cursor,
        "SELECT name, category, buy, sell, qty FROM profit_products WHERE user_id = ? ORDER BY id ASC",
        (user_id,),
    )
    cat_q = (category or "").strip()
    search_q = (search or "").strip().lower()
    rows_out = []
    tot_rev = Decimal("0.00")
    tot_cost = Decimal("0.00")

    for name, cat, buy, sell, qty in raw_rows:
        if cat_q and cat_q.lower() != "all" and str(cat or "").lower() != cat_q.lower():
            continue
        if search_q and search_q not in str(name or "").lower() and search_q not in str(cat or "").lower():
            continue
        b_dec = _to_decimal(buy, "0.00")
        s_dec = _to_decimal(sell, "0.00")
        q_dec = _to_decimal(qty, "0")
        rev_dec = _quantize_money(s_dec * q_dec)
        cost_dec = _quantize_money(b_dec * q_dec)
        prof_dec = rev_dec - cost_dec
        margin_pct = round(float(prof_dec / rev_dec * Decimal("100")), 1) if rev_dec > Decimal("0.00") else 0.0
        status_lbl = "High Margin" if margin_pct >= 50 else ("Healthy" if margin_pct >= 25 else "Low Margin")
        tot_rev += rev_dec
        tot_cost += cost_dec
        rows_out.append([
            name,
            cat,
            _format_inr(b_dec),
            _format_inr(s_dec),
            str(int(q_dec)),
            _format_inr(rev_dec),
            _format_inr(cost_dec),
            _format_inr(prof_dec),
            f"{margin_pct:g}%",
            status_lbl,
        ])

    tot_profit = tot_rev - tot_cost
    avg_margin = round(float(tot_profit / tot_rev * Decimal("100")), 1) if tot_rev > Decimal("0.00") else 0.0
    return {
        "headers": ["Product", "Category", "Buy Cost", "Sell Price", "Qty", "Revenue", "Total Cost", "Profit", "Margin", "Status"],
        "rows": rows_out,
        "summary": [
            {"label": "Total Revenue", "value": _format_inr(tot_rev)},
            {"label": "Total Cost", "value": _format_inr(tot_cost)},
            {"label": "Total Profit", "value": _format_inr(tot_profit)},
            {"label": "Profit Margin", "value": f"{avg_margin:g}%"},
        ],
    }


@app.get("/api/profit/pdf")
def export_profit_pdf(
    category: Optional[str] = Query(default=None, max_length=100),
    search: Optional[str] = Query(default=None, max_length=100),
    user: dict = Depends(get_authenticated_user),
):
    report_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="pdf_gen", user_id=user["id"], op_name="Profit Analyzer PDF export"):
        conn = get_db()
        try:
            payload = _compute_profit_export_payload(conn, user["id"], category, search)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    company_name = user.get("company") or "AI Business Operations Copilot"
    filter_parts = []
    if category and category.lower() != "all":
        filter_parts.append(f"Category: {category}")
    if search and search.strip():
        filter_parts.append(f"Search: {search.strip()}")
    period_label = " | ".join(filter_parts) if filter_parts else "All Tracked Products"

    pdf_bytes = run_with_execution_timeout(
        lambda: generate_report_pdf_bytes("Profit Analyzer Report", company_name, payload["headers"], payload["rows"], payload["summary"], period_label),
        timeout_seconds=15.0,
        op_name="Profit PDF export",
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="Profit_Analyzer_Report.pdf"',
            "Content-Type": "application/pdf",
        },
    )


@app.get("/api/profit/csv")
def export_profit_csv(
    category: Optional[str] = Query(default=None, max_length=100),
    search: Optional[str] = Query(default=None, max_length=100),
    user: dict = Depends(get_authenticated_user),
):
    report_limiter.check_and_record(user["id"])
    conn = get_db()
    try:
        payload = _compute_profit_export_payload(conn, user["id"], category, search)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    csv_bytes = _build_csv_bytes(payload["headers"], payload["rows"])
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="profit_analysis.csv"'},
    )


@app.get("/api/profit/products")
def get_profit_products(user: dict = Depends(get_authenticated_user)):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM profit_products WHERE user_id = ? ORDER BY id ASC", (user["id"],))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


# ============================================================
# 11. AI ACTION CENTER ENGINE (MULTI-TENANT & DYNAMIC)
# ============================================================

def generate_action_center_items(user_id: int, conn=None):
    close_after = False
    if conn is None:
        conn = get_db()
        close_after = True
    cursor = conn.cursor()

    settings_bundle, _ = _load_user_settings_bundle(cursor, user_id)
    if not settings_bundle.get("ai_action_suggestions", True):
        now_str = datetime.now().strftime("%b %d, %Y, %I:%M %p")
        if close_after:
            conn.close()
        return {
            "status": "disabled",
            "summary": {"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0},
            "actions": [],
            "items": [],
            "last_analyzed": now_str,
        }

    actions = []

    # 1. Inventory Actions
    cursor.execute("SELECT id, name, sku, stock, reorder, price, status, avg_daily_demand FROM products WHERE user_id = ?", (user_id,))
    products = [dict(r) for r in cursor.fetchall()]
    for p in products:
        stock = p["stock"]
        reorder = p["reorder"]
        name = p["name"]
        p_id = p["id"]

        if stock == 0:
            actions.append({
                "id": f"inv-out-{p_id}",
                "priority": "critical",
                "category": "inventory",
                "title": f"{name} is Out of Stock",
                "problem": f"Current stock is 0 units. Minimum safe reorder threshold is {reorder} units.",
                "data_metrics": f"Stock: 0 / Reorder: {reorder}",
                "recommendation": f"Create an emergency restock order for at least {max(reorder, 25)} units immediately.",
                "why_explanation": "Zero inventory causes fulfillment bottlenecks and prevents sales capture.",
                "entity_id": p_id,
                "entity_type": "product",
                "action_type": "restock",
                "target_page": "inventory",
                "primary_button_label": "Restock Product",
                "secondary_button_label": "View Inventory"
            })
        elif stock <= reorder:
            is_crit = stock <= max(1, reorder // 3)
            prio = "critical" if is_crit else "high"
            actions.append({
                "id": f"inv-low-{p_id}",
                "priority": prio,
                "category": "inventory",
                "title": f"Low Stock: {name} ({stock} remaining)",
                "problem": f"Only {stock} unit(s) remain in stock, below the safe threshold of {reorder} units.",
                "data_metrics": f"Stock: {stock} / Reorder: {reorder}",
                "recommendation": f"Restock {reorder - stock + 10} units to restore safe operational buffers.",
                "why_explanation": "Inventory buffer is low; customer orders may trigger an immediate stockout.",
                "entity_id": p_id,
                "entity_type": "product",
                "action_type": "restock",
                "target_page": "inventory",
                "primary_button_label": "Restock Product",
                "secondary_button_label": "View Inventory"
            })

    # 2. Customer Churn Risk Actions
    cursor.execute("SELECT id, name, company, email, ltv, orders, status, days_since_last_purchase, support_tickets, complaints, churn FROM customers WHERE user_id = ?", (user_id,))
    customers = [dict(r) for r in cursor.fetchall()]
    for c in customers:
        churn_pct = c.get("churn", 0)
        c_status = c.get("status", "Active")
        c_name = c["name"]
        c_comp = c.get("company", "")
        c_id = c["id"]

        if churn_pct >= 60 or c_status == "At Risk":
            actions.append({
                "id": f"cust-churn-{c_id}",
                "priority": "high",
                "category": "customers",
                "title": f"High Churn Risk: {c_name} ({c_comp})",
                "problem": f"Client shows an elevated {churn_pct}% churn probability.",
                "data_metrics": f"Churn Risk: {churn_pct}% | Status: {c_status}",
                "recommendation": "Initiate dedicated outreach and offer a contract renewal incentive.",
                "why_explanation": "Customer satisfaction indicators point to imminent departure without intervention.",
                "entity_id": c_id,
                "entity_type": "customer",
                "action_type": "outreach",
                "target_page": "customers",
                "primary_button_label": "View Customer",
                "secondary_button_label": "Plan Outreach"
            })

    # 3. Invoice & Overdue Actions
    cursor.execute("SELECT id, invoice_number, client, amount, amount_num, due, issued, status FROM invoices WHERE user_id = ?", (user_id,))
    invoices = [dict(r) for r in cursor.fetchall()]
    for inv in invoices:
        i_status = inv.get("status", "Pending")
        amt_num = inv.get("amount_num", 0.0)
        i_id = inv["id"]
        display_num = inv.get("invoice_number") or i_id
        client = inv["client"]
        due = inv.get("due", "N/A")

        if i_status == "Overdue":
            actions.append({
                "id": f"inv-overdue-{i_id}",
                "priority": "critical",
                "category": "invoices",
                "title": f"Overdue Payment: Invoice #{display_num} ({client})",
                "problem": f"Invoice #{display_num} for ₹{amt_num:,.0f} is overdue (Due: {due}).",
                "data_metrics": f"Amount: ₹{amt_num:,.0f} | Due: {due}",
                "recommendation": "Send a formal payment reminder to accounts payable.",
                "why_explanation": "Overdue receivables tie up working capital.",
                "entity_id": i_id,
                "entity_type": "invoice",
                "action_type": "reminder",
                "target_page": "invoices",
                "primary_button_label": "View Invoice",
                "secondary_button_label": "Send Reminder"
            })

    # Aliases
    for a in actions:
        if "description" not in a:
            a["description"] = a.get("problem", "")
        if "metric" not in a:
            a["metric"] = a.get("data_metrics", "")
        if "why_reason" not in a:
            a["why_reason"] = a.get("why_explanation", "")
        if "action_label" not in a:
            a["action_label"] = a.get("primary_button_label", "Take Action")
        if "impact" not in a:
            a["impact"] = "High Impact" if a.get("priority") in ["critical", "high"] else "Medium Impact"

    prio_weights = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    actions.sort(key=lambda a: prio_weights.get(a["priority"], 99))

    crit_count = sum(1 for a in actions if a["priority"] == "critical")
    high_count = sum(1 for a in actions if a["priority"] == "high")
    med_count = sum(1 for a in actions if a["priority"] == "medium")
    low_count = sum(1 for a in actions if a["priority"] == "low")

    now_str = datetime.now().strftime("%b %d, %Y, %I:%M %p")
    if close_after:
        conn.close()

    return {
        "status": "success",
        "summary": {
            "total": len(actions),
            "critical": crit_count,
            "high": high_count,
            "medium": med_count,
            "low": low_count
        },
        "actions": actions,
        "items": actions,
        "last_analyzed": now_str
    }


@app.get("/api/action-center")
def get_action_center(user: dict = Depends(get_authenticated_user)):
    action_center_limiter.check_and_record(user["id"])
    with ConcurrencyGuard(resource_type="act_center", user_id=user["id"], op_name="action center analysis"):
        return generate_action_center_items(user["id"])


# ============================================================
# SPA CLIENT-SIDE FALLBACK ROUTE
# ============================================================

@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"], include_in_schema=False)
def serve_spa_frontend(full_path: str, request: Request):
    clean_path = full_path.lstrip("/")
    path_parts = [seg for seg in clean_path.split("/") if seg]
    if ".." in path_parts or any(seg.startswith(".") and seg != ".well-known" for seg in path_parts):
        raise HTTPException(status_code=404, detail="Not found")
    # Strictly protect API routes, auth endpoints, health, docs, redoc, and schema from being caught by SPA fallback
    if (
        clean_path.startswith("api/")
        or clean_path == "api"
        or clean_path.startswith("auth/")
        or clean_path == "auth"
        or clean_path == "health"
        or clean_path.startswith("health/")
        or clean_path == "docs"
        or clean_path.startswith("docs/")
        or clean_path == "redoc"
        or clean_path.startswith("redoc/")
        or clean_path == "openapi.json"
        or clean_path.startswith("openapi.json/")
    ):
        raise HTTPException(status_code=404, detail=f"API route not found: /{clean_path}")

    # SPA client-side routing fallback ONLY serves index.html for GET and HEAD requests.
    # Non-GET requests to unmapped endpoints must return HTTP 404, never fallback or 405.
    if request.method not in ("GET", "HEAD"):
        raise HTTPException(status_code=404, detail=f"Route not found: /{clean_path}")

    # Check if a static file directly in dist exists with strict directory traversal confinement
    if clean_path and DIST_DIR.exists():
        dist_root = DIST_DIR.resolve()
        direct_file = (dist_root / clean_path).resolve()
        if direct_file.is_relative_to(dist_root) and direct_file.is_file():
            return FileResponse(str(direct_file))

    # Fallback to SPA index.html for client-side routing
    if DIST_INDEX_FILE.exists():
        return FileResponse(str(DIST_INDEX_FILE))

    raise HTTPException(
        status_code=404,
        detail="Frontend build (dist/index.html) not found. Run 'npm run build' first."
    )


# ============================================================
# SERVER EXECUTION
# ============================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "ai_backend:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
        app_dir=str(BASE_DIR)
    )