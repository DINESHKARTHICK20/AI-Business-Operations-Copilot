"""Add composite tenant-scoped query performance indexes.

Revision ID: 011_performance_indexes
Revises: 010_user_settings_persistence
Create Date: 2026-12-09
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "011_performance_indexes"
down_revision: Union[str, Sequence[str], None] = "010_user_settings_persistence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_INDEXES = (
    ("idx_invoices_user_status_issued", "invoices", ["user_id", "status", "issued"]),
    ("idx_invoice_items_user_invoice", "invoice_items", ["user_id", "invoice_id"]),
    ("idx_customers_user_churn", "customers", ["user_id", "churn"]),
    ("idx_products_user_status", "products", ["user_id", "status"]),
    ("idx_notifications_user_read", "notifications", ["user_id", "read", "id"]),
)


def upgrade() -> None:
    if context.is_offline_mode():
        for idx_name, table_name, cols in _INDEXES:
            op.create_index(idx_name, table_name, cols)
        return

    bind = op.get_bind()
    insp = sa.inspect(bind)
    for idx_name, table_name, cols in _INDEXES:
        existing = {i["name"] for i in insp.get_indexes(table_name)}
        if idx_name not in existing:
            op.create_index(idx_name, table_name, cols)


def downgrade() -> None:
    if context.is_offline_mode():
        for idx_name, table_name, _cols in reversed(_INDEXES):
            op.drop_index(idx_name, table_name=table_name)
        return

    bind = op.get_bind()
    insp = sa.inspect(bind)
    for idx_name, table_name, _cols in reversed(_INDEXES):
        existing = {i["name"] for i in insp.get_indexes(table_name)}
        if idx_name in existing:
            op.drop_index(idx_name, table_name=table_name)
