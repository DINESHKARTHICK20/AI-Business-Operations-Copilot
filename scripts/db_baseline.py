"""
Shared dynamic database baseline snapshot & post-test parity verification utility.

Captures live record counts, primary-key high-water marks, integrity invariants,
and exact Decimal financial totals before a test run, then compares the post-test
database state against that dynamic pre-test baseline with zero hardcoded numbers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import inspect as sa_inspect, text
from sqlalchemy.engine import Engine

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


CORE_COUNT_TABLES: Tuple[str, ...] = (
    "users",
    "customers",
    "products",
    "invoices",
    "invoice_items",
    "employees",
    "profit_products",
    "expenses",
    "business_activities",
    "notifications",
    "legacy_orphans_archive",
)

OPTIONAL_OPERATIONAL_TABLES: Tuple[str, ...] = (
    "user_sessions",
    "rate_limits",
    "invoice_sequences",
    "concurrency_leases",
)

INT_PK_TABLES: Tuple[str, ...] = (
    "users",
    "customers",
    "products",
    "invoice_items",
    "employees",
    "profit_products",
    "expenses",
    "business_activities",
    "notifications",
    "legacy_orphans_archive",
)


def _list_tables(conn, is_mysql: bool) -> set[str]:
    if is_mysql:
        return {str(r[0]) for r in conn.execute(text("SHOW TABLES")).fetchall()}
    return {
        str(r[0])
        for r in conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        ).fetchall()
    }


def _to_decimal_str(val: Any) -> str:
    return f"{Decimal(str(val if val is not None else '0')):.2f}"


def _sha256_str(val: Any) -> str:
    return hashlib.sha256(str(val if val is not None else "").encode("utf-8")).hexdigest()


def _hash_sorted_rows(rows: Iterable[Tuple[Any, ...]]) -> str:
    hasher = hashlib.sha256()
    for row in rows:
        parts = []
        for col in row:
            if isinstance(col, Decimal):
                parts.append(f"{col:.2f}")
            elif isinstance(col, float):
                parts.append(f"{col:.6f}")
            else:
                parts.append(str(col if col is not None else "<NULL>"))
        hasher.update(("|".join(parts) + "\n").encode("utf-8"))
    return hasher.hexdigest()


def _classify_hash_scheme(pw_hash: Optional[str]) -> str:
    h = (pw_hash or "").strip()
    if h.startswith(("$2a$", "$2b$", "$2y$")):
        return "bcrypt"
    if h.startswith("$bizops-sha256-v1$"):
        return "versioned"
    parts = h.split(":")
    if len(parts) == 2 and len(parts[0]) == 32 and len(parts[1]) == 64:
        try:
            bytes.fromhex(parts[0])
            bytes.fromhex(parts[1])
            return "pbkdf2"
        except ValueError:
            pass
    return "other_or_empty"


def capture_db_baseline(
    engine: Engine,
    include_optional: bool = True,
    include_id_digests: bool = True,
) -> Dict[str, Any]:
    """Dynamically captures counts, ownership, FK integrity, privacy-safe content checksums, auth state & financial totals."""
    is_mysql = engine.dialect.name.startswith("mysql")
    baseline: Dict[str, Any] = {
        "dialect": engine.dialect.name,
        "database": None,
        "alembic_revision": None,
        "counts": {},
        "total_core_records": 0,
        "max_ids": {},
        "financial": {},
        "integrity": {},
        "tenant_ownership": {},
        "content_checksums": {},
        "auth_security": {},
        "schema": {},
    }

    with engine.connect() as conn:
        tables = _list_tables(conn, is_mysql=is_mysql)
        sorted_tables = sorted(tables)
        data_table_names = [t for t in sorted_tables if t != "alembic_version"]
        if is_mysql:
            baseline["database"] = conn.execute(text("SELECT DATABASE()")).scalar()
        if "alembic_version" in tables:
            baseline["alembic_revision"] = conn.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).scalar()

        inspector = sa_inspect(conn)
        schema_columns: Dict[str, List[Dict[str, Any]]] = {}
        schema_fks: Dict[str, List[Dict[str, Any]]] = {}
        schema_indexes: Dict[str, List[Dict[str, Any]]] = {}
        for tbl in sorted_tables:
            cols = inspector.get_columns(tbl)
            schema_columns[tbl] = [
                {
                    "name": c.get("name"),
                    "type": str(c.get("type")),
                    "nullable": bool(c.get("nullable", True)),
                    "default": str(c.get("default")) if c.get("default") is not None else None,
                }
                for c in cols
            ]
            fks = inspector.get_foreign_keys(tbl)
            schema_fks[tbl] = sorted(
                [
                    {
                        "name": fk.get("name"),
                        "constrained_columns": list(fk.get("constrained_columns") or []),
                        "referred_table": fk.get("referred_table"),
                        "referred_columns": list(fk.get("referred_columns") or []),
                        "ondelete": (fk.get("options") or {}).get("ondelete"),
                    }
                    for fk in fks
                ],
                key=lambda item: (str(item.get("name") or ""), str(item.get("constrained_columns"))),
            )
            idxs = inspector.get_indexes(tbl)
            schema_indexes[tbl] = sorted(
                [
                    {
                        "name": idx.get("name"),
                        "column_names": list(idx.get("column_names") or []),
                        "unique": bool(idx.get("unique", False)),
                    }
                    for idx in idxs
                ],
                key=lambda item: str(item.get("name") or ""),
            )

        baseline["schema"] = {
            "total_tables": len(sorted_tables),
            "data_tables": len(data_table_names),
            "all_tables": sorted_tables,
            "data_table_names": data_table_names,
            "total_foreign_keys": sum(len(v) for v in schema_fks.values()),
            "total_indexes": sum(len(v) for v in schema_indexes.values()),
            "columns": schema_columns,
            "foreign_keys": schema_fks,
            "indexes": schema_indexes,
        }

        for tbl in CORE_COUNT_TABLES:
            if tbl in tables:
                baseline["counts"][tbl] = int(conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0)
            else:
                baseline["counts"][tbl] = 0

        baseline["total_core_records"] = sum(
            baseline["counts"].get(t, 0) for t in CORE_COUNT_TABLES if t in tables
        )

        if include_optional:
            for tbl in OPTIONAL_OPERATIONAL_TABLES:
                if tbl in tables:
                    baseline["counts"][tbl] = int(conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0)

        for tbl in INT_PK_TABLES:
            if tbl in tables:
                baseline["max_ids"][tbl] = int(
                    conn.execute(text(f"SELECT COALESCE(MAX(id), 0) FROM {tbl}")).scalar() or 0
                )

        if "invoices" in tables:
            row = conn.execute(
                text("SELECT COALESCE(SUM(amount_num), 0), COALESCE(SUM(total), 0) FROM invoices")
            ).fetchone()
            paid = conn.execute(
                text("SELECT COALESCE(SUM(amount_num), 0) FROM invoices WHERE LOWER(status) = 'paid'")
            ).scalar()
            baseline["financial"]["sum_amount_num"] = _to_decimal_str(row[0] if row else 0)
            baseline["financial"]["sum_total"] = _to_decimal_str(row[1] if row else 0)
            baseline["financial"]["paid_revenue"] = _to_decimal_str(paid)
        else:
            baseline["financial"]["sum_amount_num"] = "0.00"
            baseline["financial"]["sum_total"] = "0.00"
            baseline["financial"]["paid_revenue"] = "0.00"

        if "products" in tables:
            prod_sum = conn.execute(text("SELECT COALESCE(SUM(price_num), 0) FROM products")).scalar()
            baseline["financial"]["sum_product_price"] = _to_decimal_str(prod_sum)
        else:
            baseline["financial"]["sum_product_price"] = "0.00"

        if include_id_digests:
            for tbl in ("users", "customers", "products", "invoices", "employees"):
                if tbl in tables:
                    rows = conn.execute(text(f"SELECT id FROM {tbl} ORDER BY id ASC")).fetchall()
                    baseline["integrity"][f"{tbl}_ids"] = [str(r[0]) for r in rows]

        # Foreign-key and cross-tenant relationship integrity checks
        if "invoice_items" in tables and "invoices" in tables:
            orphan_items = conn.execute(
                text(
                    "SELECT COUNT(*) FROM invoice_items ii LEFT JOIN invoices i "
                    "ON ii.invoice_id = i.id WHERE i.id IS NULL"
                )
            ).scalar()
            baseline["integrity"]["orphan_invoice_items"] = int(orphan_items or 0)
            cross_item_inv = conn.execute(
                text(
                    "SELECT COUNT(*) FROM invoice_items ii INNER JOIN invoices i "
                    "ON ii.invoice_id = i.id WHERE ii.user_id != i.user_id"
                )
            ).scalar()
            baseline["integrity"]["cross_tenant_invoice_item"] = int(cross_item_inv or 0)

        if "invoice_items" in tables and "products" in tables:
            orphan_item_prod = conn.execute(
                text(
                    "SELECT COUNT(*) FROM invoice_items ii LEFT JOIN products p "
                    "ON ii.product_id = p.id WHERE ii.product_id IS NOT NULL AND p.id IS NULL"
                )
            ).scalar()
            baseline["integrity"]["orphan_invoice_items_product"] = int(orphan_item_prod or 0)

        if "invoices" in tables and "customers" in tables:
            orphan_inv_cust = conn.execute(
                text(
                    "SELECT COUNT(*) FROM invoices i LEFT JOIN customers c "
                    "ON i.customer_id = c.id WHERE i.customer_id IS NOT NULL AND c.id IS NULL"
                )
            ).scalar()
            baseline["integrity"]["orphan_invoices_customer"] = int(orphan_inv_cust or 0)
            cross_inv_cust = conn.execute(
                text(
                    "SELECT COUNT(*) FROM invoices i INNER JOIN customers c "
                    "ON i.customer_id = c.id WHERE i.user_id != c.user_id"
                )
            ).scalar()
            baseline["integrity"]["cross_tenant_invoice_customer"] = int(cross_inv_cust or 0)

        if "products" in tables:
            dup_skus = conn.execute(
                text(
                    "SELECT COUNT(*) FROM (SELECT user_id, LOWER(TRIM(sku)) AS sk, COUNT(*) AS c "
                    "FROM products GROUP BY user_id, LOWER(TRIM(sku)) HAVING c > 1) t"
                )
            ).scalar()
            baseline["integrity"]["duplicate_tenant_skus"] = int(dup_skus or 0)

        if "users" in tables:
            dup_emails = conn.execute(
                text(
                    "SELECT COUNT(*) FROM (SELECT LOWER(email) AS em, COUNT(*) AS c "
                    "FROM users GROUP BY LOWER(email) HAVING c > 1) t"
                )
            ).scalar()
            baseline["integrity"]["duplicate_emails"] = int(dup_emails or 0)

        # Tenant ownership distribution + orphaned user_id checks
        tenant_tables = ("customers", "products", "invoices", "employees", "profit_products", "notifications")
        if "users" in tables:
            for tbl in tenant_tables:
                if tbl not in tables:
                    continue
                dist_rows = conn.execute(
                    text(f"SELECT user_id, COUNT(*) FROM {tbl} GROUP BY user_id ORDER BY user_id ASC")
                ).fetchall()
                baseline["tenant_ownership"][f"{tbl}_by_user"] = {
                    str(r[0] if r[0] is not None else "NULL"): int(r[1]) for r in dist_rows
                }
                orphan_u = conn.execute(
                    text(
                        f"SELECT COUNT(*) FROM {tbl} t LEFT JOIN users u "
                        "ON t.user_id = u.id WHERE t.user_id IS NULL OR u.id IS NULL"
                    )
                ).scalar()
                baseline["integrity"][f"orphan_user_{tbl}"] = int(orphan_u or 0)

        # Privacy-safe row-content checksums (no PII, plaintext emails, or raw credential hashes serialized)
        if "users" in tables:
            u_rows = conn.execute(
                text("SELECT id, email, password_hash, company, biz_type, is_active, is_verified FROM users ORDER BY id ASC")
            ).fetchall()
            hashed_u = [
                (r[0], _sha256_str(str(r[1] or "").lower()), _sha256_str(r[2]), r[3], r[4], int(bool(r[5])), int(bool(r[6])))
                for r in u_rows
            ]
            baseline["content_checksums"]["users"] = _hash_sorted_rows(hashed_u)

            schemes = {"bcrypt": 0, "pbkdf2": 0, "versioned": 0, "other_or_empty": 0}
            active_u = 0
            verified_u = 0
            for r in u_rows:
                schemes[_classify_hash_scheme(r[2])] += 1
                if r[5]:
                    active_u += 1
                if r[6]:
                    verified_u += 1
            baseline["auth_security"]["users_total"] = len(u_rows)
            baseline["auth_security"]["active_users"] = active_u
            baseline["auth_security"]["verified_users"] = verified_u
            baseline["auth_security"]["hash_schemes"] = schemes

        content_queries = {
            "customers": "SELECT id, user_id, name, company, status, ltv, orders, churn, total_spend FROM customers ORDER BY id ASC",
            "products": "SELECT id, user_id, name, sku, category, stock, reorder, price, price_num, status FROM products ORDER BY id ASC",
            "invoices": "SELECT id, user_id, customer_id, invoice_number, client, subtotal, tax, discount, amount_num, total, status, issued, due FROM invoices ORDER BY id ASC",
            "invoice_items": "SELECT id, user_id, invoice_id, product_id, product_name, quantity, unit_price, line_total FROM invoice_items ORDER BY id ASC",
            "employees": "SELECT id, user_id, name, role, dept, salary, status, attendance, performance FROM employees ORDER BY id ASC",
            "profit_products": "SELECT id, user_id, name, category, buy, sell, qty FROM profit_products ORDER BY id ASC",
            "business_activities": "SELECT id, user_id, icon, text, category, created_at FROM business_activities ORDER BY id ASC",
        }
        for tbl, sql_q in content_queries.items():
            if tbl in tables:
                baseline["content_checksums"][tbl] = _hash_sorted_rows(conn.execute(text(sql_q)).fetchall())

        if "notifications" in tables:
            desc_col = "`desc`" if is_mysql else '"desc"'
            read_col = "`read`" if is_mysql else '"read"'
            n_rows = conn.execute(
                text(f"SELECT id, user_id, type, title, {desc_col}, {read_col} FROM notifications ORDER BY id ASC")
            ).fetchall()
            baseline["content_checksums"]["notifications"] = _hash_sorted_rows(n_rows)

        if "user_sessions" in tables:
            s_rows = conn.execute(
                text("SELECT token, user_id, expires_at, revoked_at FROM user_sessions ORDER BY token ASC")
            ).fetchall()
            active_sess = sum(1 for r in s_rows if r[3] is None)
            revoked_sess = sum(1 for r in s_rows if r[3] is not None)
            baseline["auth_security"]["sessions_total"] = len(s_rows)
            baseline["auth_security"]["active_sessions"] = active_sess
            baseline["auth_security"]["revoked_sessions"] = revoked_sess
            baseline["auth_security"]["sessions_digest"] = _hash_sorted_rows(
                [(_sha256_str(r[0]), r[1], r[2], r[3]) for r in s_rows]
            )

        if "rate_limits" in tables:
            rl_rows = conn.execute(
                text("SELECT rate_key, attempts, expires_at FROM rate_limits ORDER BY rate_key ASC")
            ).fetchall()
            baseline["auth_security"]["rate_limits_count"] = len(rl_rows)
            baseline["auth_security"]["rate_limits_digest"] = _hash_sorted_rows(rl_rows)

        if "invoice_sequences" in tables:
            seq_rows = conn.execute(
                text("SELECT user_id, last_number FROM invoice_sequences ORDER BY user_id ASC")
            ).fetchall()
            baseline["integrity"]["invoice_sequences_digest"] = _hash_sorted_rows(seq_rows)

    return baseline


def compare_db_baselines(
    pre: Dict[str, Any],
    post: Dict[str, Any],
    ignore_tables: Iterable[str] = (),
) -> Tuple[bool, Dict[str, Any]]:
    """Compares post-test baseline against pre-test baseline across counts, ownership, FK, content, auth & financials."""
    ignored = set(ignore_tables)
    diffs: Dict[str, Any] = {}

    for section in ("counts", "max_ids", "financial", "integrity", "tenant_ownership", "content_checksums", "auth_security"):
        pre_sec = pre.get(section, {})
        post_sec = post.get(section, {})
        all_keys = sorted(set(pre_sec.keys()) | set(post_sec.keys()))
        sec_diffs = {}
        for k in all_keys:
            base_name = k[:-4] if k.endswith("_ids") else k
            if k.endswith("_by_user"):
                base_name = k[:-8]
            elif k.startswith("orphan_user_"):
                base_name = k[12:]
            if k in ignored or base_name in ignored:
                continue
            if pre_sec.get(k) != post_sec.get(k):
                sec_diffs[k] = {"before": pre_sec.get(k), "after": post_sec.get(k)}
        if sec_diffs:
            diffs[section] = sec_diffs

    if pre.get("alembic_revision") != post.get("alembic_revision"):
        diffs["alembic_revision"] = {
            "before": pre.get("alembic_revision"),
            "after": post.get("alembic_revision"),
        }

    if pre.get("schema") and post.get("schema"):
        if pre["schema"] != post["schema"]:
            schema_diff = {}
            for sk in ("total_tables", "data_tables", "all_tables", "total_foreign_keys", "total_indexes"):
                if pre["schema"].get(sk) != post["schema"].get(sk):
                    schema_diff[sk] = {"before": pre["schema"].get(sk), "after": post["schema"].get(sk)}
            for sub in ("columns", "foreign_keys", "indexes"):
                if pre["schema"].get(sub) != post["schema"].get(sub):
                    schema_diff[sub] = {"changed_tables": [
                        t for t in sorted(set((pre["schema"].get(sub) or {}).keys()) | set((post["schema"].get(sub) or {}).keys()))
                        if (pre["schema"].get(sub) or {}).get(t) != (post["schema"].get(sub) or {}).get(t)
                    ]}
            if schema_diff:
                diffs["schema"] = schema_diff

    return len(diffs) == 0, diffs


def _load_target_engine(use_mysql: bool = True) -> Engine:
    import backend.database as db_mod
    if use_mysql and db_mod.mysql_engine is not None:
        return db_mod.mysql_engine
    return db_mod.engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture or verify dynamic DB baseline parity.")
    parser.add_argument("--capture", type=Path, help="Capture baseline JSON to path")
    parser.add_argument("--verify", type=Path, help="Compare current DB state against pre-test JSON")
    parser.add_argument("--sqlite", action="store_true", help="Inspect configured SQLite engine instead of MySQL")
    parser.add_argument(
        "--ignore-tables",
        default="",
        help="Comma-separated operational tables to ignore during diff (if any)",
    )
    args = parser.parse_args()

    engine = _load_target_engine(use_mysql=not args.sqlite)
    try:
        current = capture_db_baseline(engine)
    finally:
        engine.dispose()

    if args.capture:
        args.capture.parent.mkdir(parents=True, exist_ok=True)
        args.capture.write_text(json.dumps(current, indent=2), encoding="utf-8")
        print(json.dumps({"captured": str(args.capture), "counts": current["counts"], "financial": current["financial"]}, indent=2))
        return 0

    if args.verify:
        pre = json.loads(args.verify.read_text(encoding="utf-8"))
        ignore = tuple(x.strip() for x in args.ignore_tables.split(",") if x.strip())
        ok, diffs = compare_db_baselines(pre, current, ignore_tables=ignore)
        print(json.dumps({"parity_ok": ok, "diffs": diffs, "counts": current["counts"], "financial": current["financial"]}, indent=2))
        return 0 if ok else 1

    print(json.dumps(current, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
