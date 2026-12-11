"""Schema-aware migration integrity comparator for 008 -> 011 rollout.

Preserves strict db_baseline parity across ALL 15 pre-existing tables, ownership,
financial totals, auth state, and content checksums while separately validating the
expected schema deltas of revisions 009, 010, and 011.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.db_baseline import capture_db_baseline, compare_db_baselines

EXPECTED_NEW_INDEXES: Dict[str, tuple[str, list[str]]] = {
    "idx_invoices_user_status_issued": ("invoices", ["user_id", "status", "issued"]),
    "idx_invoice_items_user_invoice": ("invoice_items", ["user_id", "invoice_id"]),
    "idx_customers_user_churn": ("customers", ["user_id", "churn"]),
    "idx_products_user_status": ("products", ["user_id", "status"]),
    "idx_notifications_user_read": ("notifications", ["user_id", "read", "id"]),
}


def verify_upgrade_integrity(
    engine: Engine,
    pre_baseline: Dict[str, Any],
    expected_from_rev: str = "008_remove_legacy_password",
    expected_to_rev: str = "011_performance_indexes",
) -> Dict[str, Any]:
    """Compare post-upgrade DB against pre-upgrade baseline and validate exact schema additions."""
    post = capture_db_baseline(engine)
    _, diffs = compare_db_baselines(pre_baseline, post, ignore_tables=())

    # Strictly require that the ONLY baseline diff is alembic_revision moving from 008 -> 011
    rev_diff = diffs.pop("alembic_revision", None)
    if rev_diff != {"before": expected_from_rev, "after": expected_to_rev}:
        raise AssertionError(
            f"Unexpected alembic_revision transition: got {rev_diff}, expected {expected_from_rev} -> {expected_to_rev}"
        )
    if diffs:
        raise AssertionError(f"Unintended data/checksum/financial/auth drift detected during migration: {json.dumps(diffs)}")

    insp = inspect(engine)
    tables = sorted(insp.get_table_names())
    if "user_settings" not in tables or "alembic_version" not in tables:
        raise AssertionError(f"Missing required tables post-migration: {tables}")

    # Validate 009: invoices.idempotency_payload_hash
    inv_cols = {c["name"]: c for c in insp.get_columns("invoices")}
    if "idempotency_payload_hash" not in inv_cols:
        raise AssertionError("Missing invoices.idempotency_payload_hash column (migration 009)")
    col_009 = inv_cols["idempotency_payload_hash"]
    if not col_009.get("nullable", False):
        raise AssertionError("invoices.idempotency_payload_hash must remain nullable for legacy rows")

    # Validate 010: user_settings schema & FK
    us_cols = {c["name"] for c in insp.get_columns("user_settings")}
    if not {"id", "user_id", "theme", "accent_color", "default_page_size"}.issubset(us_cols):
        raise AssertionError(f"Incomplete user_settings schema: {sorted(us_cols)}")
    us_fks = insp.get_foreign_keys("user_settings")
    if not any(fk.get("referred_table") == "users" and fk.get("constrained_columns") == ["user_id"] for fk in us_fks):
        raise AssertionError(f"Missing user_settings FK to users(id): {us_fks}")

    # Validate 011: all 5 performance indexes with exact column order
    verified_indexes: Dict[str, list[str]] = {}
    for idx_name, (tbl_name, exp_cols) in EXPECTED_NEW_INDEXES.items():
        tbl_idxs = {i["name"]: i for i in insp.get_indexes(tbl_name)}
        if idx_name not in tbl_idxs:
            raise AssertionError(f"Missing expected index {idx_name} on {tbl_name}")
        actual_cols = tbl_idxs[idx_name]["column_names"]
        if list(actual_cols) != list(exp_cols):
            raise AssertionError(f"Index {idx_name} columns mismatch: got {actual_cols}, expected {exp_cols}")
        verified_indexes[f"{tbl_name}.{idx_name}"] = list(actual_cols)

    with engine.connect() as conn:
        us_rows = int(conn.execute(text("SELECT COUNT(*) FROM user_settings")).scalar() or 0)
        non_null_hashes = int(conn.execute(text("SELECT COUNT(*) FROM invoices WHERE idempotency_payload_hash IS NOT NULL")).scalar() or 0)
        if non_null_hashes != 0:
            raise AssertionError(f"Historical invoices unexpectedly modified with non-null hashes: {non_null_hashes}")

    return {
        "data_parity_preserved": True,
        "alembic_transition": f"{expected_from_rev} -> {expected_to_rev}",
        "total_tables_post_upgrade": len(tables),
        "user_settings_rows": us_rows,
        "legacy_non_null_hashes": non_null_hashes,
        "verified_indexes": verified_indexes,
    }


def rehearse_comparator_isolated() -> Dict[str, Any]:
    """Tests schema-aware migration comparator + negative tamper detection on bizops_test."""
    from scripts.isolated_test_env import activate_isolated_mysql_env, reset_test_mysql_tables

    activate_isolated_mysql_env(verify_live=True, verbose=False)
    from backend.database import engine, is_mysql_mode
    from backend.ai_backend import hash_password

    assert is_mysql_mode()
    try:
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "008_remove_legacy_password"], cwd=str(PROJECT_ROOT), env=os.environ.copy(), check=True, capture_output=True)
        reset_test_mysql_tables(engine, tables=("invoice_items", "invoices", "products", "customers", "users", "invoice_sequences"))

        pw = hash_password("CmpRehearse#2026!Qx")
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO users (id, name, company, email, password_hash, biz_type, is_active, is_verified) VALUES (801, 'Cmp Owner', 'Cmp Co', 'cmp@disposable.local', :pw, 'SaaS', 1, 1)"), {"pw": pw})
            conn.execute(text("INSERT INTO customers (id, user_id, name, email, company, status, total_spend, orders, churn) VALUES (811, 801, 'Cmp Client', 'cc@disposable.local', 'Cmp Buyer', 'Active', 2500.00, 1, 5)"))
            conn.execute(text("INSERT INTO invoices (id, invoice_number, user_id, customer_id, client, items, subtotal, tax, discount, amount, amount_num, total, status) VALUES ('inv_cmp_1', 'INV-801-0001', 801, 811, 'Cmp Client', 'Service', 2500.00, 0.0, 0.0, '₹2,500', 2500.00, 2500.00, 'Paid')"))

        pre_008 = capture_db_baseline(engine)
        assert pre_008["alembic_revision"] == "008_remove_legacy_password"

        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=str(PROJECT_ROOT), env=os.environ.copy(), check=True, capture_output=True)
        res = verify_upgrade_integrity(engine, pre_008)

        # Negative test: alter 1 rupee on existing invoice and confirm comparator detects tamper cleanly
        with engine.begin() as conn:
            conn.execute(text("UPDATE invoices SET amount_num = 2501.00 WHERE id = 'inv_cmp_1'"))
        tamper_caught = False
        try:
            verify_upgrade_integrity(engine, pre_008)
        except AssertionError:
            tamper_caught = True
        assert tamper_caught, "Expected schema-aware comparator to catch financial drift!"
        res["negative_tamper_detection"] = "PASS"
        return res
    finally:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=str(PROJECT_ROOT), env=os.environ.copy(), capture_output=True)
        reset_test_mysql_tables(engine)


def main() -> int:
    parser = argparse.ArgumentParser(description="Schema-aware migration integrity verification")
    parser.add_argument("--verify-upgrade", type=Path, help="Pre-migration baseline JSON captured via db_baseline.py")
    parser.add_argument("--rehearse-isolated", action="store_true", help="Rehearse positive and negative checks on bizops_test")
    args = parser.parse_args()

    if args.rehearse_isolated:
        print(json.dumps(rehearse_comparator_isolated(), indent=2))
        return 0

    if args.verify_upgrade:
        from backend.database import mysql_engine, engine
        pre = json.loads(args.verify_upgrade.read_text(encoding="utf-8"))
        target = mysql_engine if mysql_engine is not None else engine
        print(json.dumps(verify_upgrade_integrity(target, pre), indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
