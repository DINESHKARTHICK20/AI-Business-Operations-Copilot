"""Add idempotency_payload_hash column to invoices for payload conflict detection (DEF-005)

Revision ID: 009_invoice_idempotency_hash
Revises: 008_remove_legacy_password
Create Date: 2026-12-05 15:35:00
"""
from typing import Sequence, Union
from alembic import context, op
import sqlalchemy as sa

revision: str = '009_invoice_idempotency_hash'
down_revision: Union[str, None] = '008_remove_legacy_password'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if context.is_offline_mode():
        op.add_column('invoices', sa.Column('idempotency_payload_hash', sa.String(length=64), nullable=True))
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    inv_columns = [c['name'] for c in inspector.get_columns('invoices')]
    if 'idempotency_payload_hash' not in inv_columns:
        op.add_column('invoices', sa.Column('idempotency_payload_hash', sa.String(length=64), nullable=True))


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_column('invoices', 'idempotency_payload_hash')
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    inv_columns = [c['name'] for c in inspector.get_columns('invoices')]
    if 'idempotency_payload_hash' in inv_columns:
        with op.batch_alter_table('invoices') as batch_op:
            batch_op.drop_column('idempotency_payload_hash')
