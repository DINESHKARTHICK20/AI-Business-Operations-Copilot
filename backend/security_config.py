"""
SEC-14: Centralized Secret Management, Cryptographic Validation & Log Sanitization
AI Business Operations Copilot

Guarantees:
- Zero hardcoded or predictable fallback secrets in application code
- Consistent loading from process environment or project .env across all OS workers
- Strict validation against missing, empty, short, low-entropy, or placeholder values
- Separate keys enforced for SECRET_KEY vs RATE_LIMIT_SALT (plus optional SECRET_KEY_PREVIOUS)
- Fail-closed optional ADMIN_API_KEY (maintenance endpoint disabled unless strongly configured)
- Automatic credential & secret redaction for logs and error strings
"""

import os
import re
import hmac
import hashlib
import logging
from pathlib import Path
from typing import Optional, List
from dotenv import load_dotenv

logger = logging.getLogger("bizops.security_config")

ROOT_DIR = Path(__file__).resolve().parent.parent

# Load root .env once without overriding explicit process environment variables
# (unless a test harness disables dotenv loading via BIZOPS_DISABLE_DOTENV=1).
if os.environ.get("BIZOPS_DISABLE_DOTENV", "").strip().lower() not in ("1", "true", "yes"):
    load_dotenv(ROOT_DIR / ".env", override=False)
    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

MIN_SECRET_LENGTH = 32
MIN_UNIQUE_CHARS = 10

KNOWN_INSECURE_SECRETS = {
    "bizops_prod_secret_key_change_in_production_2026",
    "bizops_prod_admin_secret_key_2026",
    "bizops_rate_limit_salt_sec08_v2",
    "changeme",
    "change_me",
    "change-me",
    "change_in_production",
    "secret",
    "secret_key",
    "default",
    "default_secret",
    "dev",
    "dev-secret",
    "development",
    "password",
    "admin",
    "admin_key",
    "test",
    "test_secret",
    "placeholder",
    "your-secret-key",
    "your_secret_key",
    "your_secret_key_here",
    "replace_with_random_secret",
}

INSECURE_PREFIXES = (
    "bizops_prod_",
    "bizops_rate_limit_",
    "replace_with_",
    "your_",
    "change_me",
    "changeme",
    "<replace",
    "<your",
    "example_",
    "placeholder_",
)


def is_production_mode() -> bool:
    """Return True if ENVIRONMENT evaluates to production."""
    return os.environ.get("ENVIRONMENT", "development").strip().lower() == "production"


def check_secret_strength(value: Optional[str], var_name: str = "SECRET") -> Optional[str]:
    """
    Validate a cryptographic secret value without ever echoing the raw secret.
    Returns None if valid, or a non-sensitive diagnostic reason string if invalid.
    """
    if value is None:
        return f"{var_name} is not configured."
    cleaned = str(value).strip()
    if not cleaned:
        return f"{var_name} is empty."

    lowered = cleaned.lower()
    if lowered in KNOWN_INSECURE_SECRETS or any(lowered.startswith(p) for p in INSECURE_PREFIXES):
        return f"{var_name} uses a known insecure default or placeholder value."
    if "placeholder" in lowered or "changeme" in lowered or "change_in_production" in lowered:
        return f"{var_name} appears to contain a placeholder value."

    if len(cleaned) < MIN_SECRET_LENGTH:
        return f"{var_name} is too short ({len(cleaned)} chars; minimum {MIN_SECRET_LENGTH} required)."

    if len(set(cleaned)) < MIN_UNIQUE_CHARS:
        return f"{var_name} has insufficient entropy (too few distinct characters)."

    # Reject trivial repeating or single-sequence values even if >= 32 chars
    if len(set(cleaned[i] for i in range(0, len(cleaned), 2))) <= 2:
        return f"{var_name} fails entropy validation (trivial repeating pattern)."

    return None


def require_validated_secret(var_name: str) -> str:
    """
    Load and strictly validate a required symmetric secret from environment configuration.
    Raises RuntimeError on startup if missing, empty, weak, or a known placeholder.
    Never substitutes hardcoded fallback values.
    """
    raw = os.environ.get(var_name)
    reason = check_secret_strength(raw, var_name=var_name)
    if reason:
        raise RuntimeError(
            f"SECURITY CONFIGURATION ERROR: {reason} "
            f"Set a cryptographically random value (>= 32 chars, e.g. from python -c "
            f"'import secrets; print(secrets.token_urlsafe(48))') in .env or process environment."
        )
    return str(raw).strip()


def validate_all_required_secrets() -> tuple[str, str]:
    """
    Validate all mandatory signing and HMAC secrets on backend startup.
    Returns (SECRET_KEY, RATE_LIMIT_SALT).
    """
    secret_key = require_validated_secret("SECRET_KEY")
    rate_limit_salt = require_validated_secret("RATE_LIMIT_SALT")

    if hmac.compare_digest(secret_key.encode("utf-8"), rate_limit_salt.encode("utf-8")):
        raise RuntimeError(
            "SECURITY CONFIGURATION ERROR: RATE_LIMIT_SALT must be distinct from SECRET_KEY."
        )

    return secret_key, rate_limit_salt


def get_previous_secret_keys() -> List[str]:
    """
    Return optional validated prior SECRET_KEY values for controlled secret rotation.
    Empty or invalid placeholder values are ignored (never weaken verification).
    """
    raw = os.environ.get("SECRET_KEY_PREVIOUS", "").strip()
    if not raw:
        return []
    valid: List[str] = []
    for candidate in raw.split(","):
        cleaned = candidate.strip()
        if cleaned and check_secret_strength(cleaned, "SECRET_KEY_PREVIOUS") is None:
            valid.append(cleaned)
    return valid


def get_configured_admin_api_key() -> Optional[str]:
    """
    Return validated ADMIN_API_KEY if explicitly configured with strong entropy, else None.
    - Returns None when missing, empty, weak, placeholder, or matching SECRET_KEY/RATE_LIMIT_SALT.
    - Never returns any hardcoded default key.
    """
    raw = os.environ.get("ADMIN_API_KEY", "").strip()
    if not raw:
        return None
    if check_secret_strength(raw, "ADMIN_API_KEY") is not None:
        return None
    sk = os.environ.get("SECRET_KEY", "").strip()
    rls = os.environ.get("RATE_LIMIT_SALT", "").strip()
    if (sk and hmac.compare_digest(raw.encode("utf-8"), sk.encode("utf-8"))) or (
        rls and hmac.compare_digest(raw.encode("utf-8"), rls.encode("utf-8"))
    ):
        return None
    return raw


def sanitize_sensitive_text(text: Optional[str]) -> str:
    """
    Mask database URL credentials, bearer/session tokens, and configured secret literals
    before logging or returning sanitized error diagnostics.
    """
    if not text:
        return ""
    sanitized = str(text)
    # Mask URL credentials like mysql+pymysql://user:pass@host or :pass@host
    sanitized = re.sub(r"://([^:@/\s]+):([^@/\s]+)@", r"://\1:***@", sanitized)
    sanitized = re.sub(r":([^:@/\s]{3,})@([A-Za-z0-9.\-_]+)", r":***@\2", sanitized)
    sanitized = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*", r"\1[REDACTED]", sanitized)

    for env_var in ("SECRET_KEY", "SECRET_KEY_PREVIOUS", "RATE_LIMIT_SALT", "ADMIN_API_KEY", "SMTP_PASSWORD"):
        val = os.environ.get(env_var, "").strip()
        if val and len(val) >= 8 and val in sanitized:
            sanitized = sanitized.replace(val, "[REDACTED]")
    return sanitized


def validate_production_configuration() -> None:
    """
    Execute fail-closed production configuration audit at application startup.
    Checks required secrets, distinct key separation, and safe DB/CORS settings.
    """
    secret_key, rate_limit_salt = validate_all_required_secrets()

    raw_admin = os.environ.get("ADMIN_API_KEY", "").strip()
    if raw_admin:
        if hmac.compare_digest(raw_admin.encode("utf-8"), secret_key.encode("utf-8")) or hmac.compare_digest(
            raw_admin.encode("utf-8"), rate_limit_salt.encode("utf-8")
        ):
            if is_production_mode():
                raise RuntimeError(
                    "SECURITY CONFIGURATION ERROR: ADMIN_API_KEY must be distinct from SECRET_KEY and RATE_LIMIT_SALT."
                )

    if is_production_mode():
        use_mysql = os.environ.get("USE_MYSQL", "false").strip().lower() in ("true", "1", "yes")
        allow_prod_sqlite = os.environ.get("ALLOW_PRODUCTION_SQLITE", "").strip().lower() in ("1", "true", "yes")
        raw_db_url = (
            os.environ.get("DATABASE_URL")
            or os.environ.get("MYSQL_URL")
            or os.environ.get("MYSQL_DATABASE_URL")
            or ""
        ).strip()

        if use_mysql and not raw_db_url:
            raise RuntimeError(
                "SECURITY CONFIGURATION ERROR: USE_MYSQL=true in production requires DATABASE_URL or MYSQL_URL."
            )
        if not use_mysql and not allow_prod_sqlite:
            raise RuntimeError(
                "SECURITY CONFIGURATION ERROR: Production startup requires USE_MYSQL=true with configured MySQL DATABASE_URL."
            )
        if raw_db_url and any(tok in raw_db_url.lower() for tok in ("<replace", "changeme", "placeholder")):
            raise RuntimeError(
                "SECURITY CONFIGURATION ERROR: DATABASE_URL contains a placeholder value in production."
            )

        raw_cors = os.environ.get("CORS_ALLOWED_ORIGINS", os.environ.get("ALLOWED_ORIGINS", "")).strip()
        if raw_cors:
            from urllib.parse import urlparse

            has_non_local_https = False
            for entry in raw_cors.split(","):
                origin = entry.strip()
                if not origin:
                    continue
                if origin == "*" or origin.lower() == "null":
                    raise RuntimeError(
                        "SECURITY CONFIGURATION ERROR: Wildcard '*' and 'null' CORS origins are forbidden in production."
                    )
                parsed = urlparse(origin)
                host = (parsed.hostname or "").lower()
                is_loopback = host in ("localhost", "127.0.0.1", "::1")
                if parsed.scheme == "http" and not is_loopback:
                    raise RuntimeError(
                        f"SECURITY CONFIGURATION ERROR: Non-HTTPS CORS origin '{origin}' is forbidden in production."
                    )
                if parsed.scheme == "https" and not is_loopback:
                    has_non_local_https = True

            if has_non_local_https and os.environ.get("SESSION_COOKIE_SECURE", "").strip().lower() in ("false", "0", "no"):
                raise RuntimeError(
                    "SECURITY CONFIGURATION ERROR: SESSION_COOKIE_SECURE=false is forbidden for non-local HTTPS production origins."
                )
