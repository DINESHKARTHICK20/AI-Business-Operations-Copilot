"""Add persistent user_settings table for account, company, appearance, notification & AI preferences (DEF-003)

Revision ID: 010_user_settings_persistence
Revises: 009_invoice_idempotency_hash
Create Date: 2026-12-05 16:32:00
"""
from typing import Sequence, Union
from alembic import context, op
import sqlalchemy as sa

revision: str = '010_user_settings_persistence'
down_revision: Union[str, None] = '009_invoice_idempotency_hash'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if context.is_offline_mode():
        op.create_table(
            'user_settings',
            sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
            sa.Column('user_id', sa.BigInteger(), nullable=False),
            sa.Column('website', sa.String(length=255), server_default='', nullable=False),
            sa.Column('country', sa.String(length=100), server_default='India', nullable=False),
            sa.Column('phone', sa.String(length=50), server_default='', nullable=False),
            sa.Column('job_title', sa.String(length=120), server_default='', nullable=False),
            sa.Column('theme', sa.String(length=20), server_default='light', nullable=False),
            sa.Column('accent_color', sa.String(length=20), server_default='#4f46e5', nullable=False),
            sa.Column('compact_mode', sa.Boolean(), server_default=sa.text('0'), nullable=False),
            sa.Column('notify_inventory_alerts', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('notify_invoice_events', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('notify_ai_insights', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('ai_proactive_insights', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('ai_action_suggestions', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('default_page_size', sa.Integer(), server_default=sa.text('10'), nullable=False),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_user_settings_user_id', ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('user_id', name='uq_user_settings_user_id'),
            mysql_engine='InnoDB',
            mysql_charset='utf8mb4',
            mysql_collate='utf8mb4_unicode_ci',
        )
        op.create_index('ix_user_settings_user_id', 'user_settings', ['user_id'], unique=False)
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if 'user_settings' not in existing_tables:
        op.create_table(
            'user_settings',
            sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
            sa.Column('user_id', sa.BigInteger(), nullable=False),
            sa.Column('website', sa.String(length=255), server_default='', nullable=False),
            sa.Column('country', sa.String(length=100), server_default='India', nullable=False),
            sa.Column('phone', sa.String(length=50), server_default='', nullable=False),
            sa.Column('job_title', sa.String(length=120), server_default='', nullable=False),
            sa.Column('theme', sa.String(length=20), server_default='light', nullable=False),
            sa.Column('accent_color', sa.String(length=20), server_default='#4f46e5', nullable=False),
            sa.Column('compact_mode', sa.Boolean(), server_default=sa.text('0'), nullable=False),
            sa.Column('notify_inventory_alerts', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('notify_invoice_events', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('notify_ai_insights', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('ai_proactive_insights', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('ai_action_suggestions', sa.Boolean(), server_default=sa.text('1'), nullable=False),
            sa.Column('default_page_size', sa.Integer(), server_default=sa.text('10'), nullable=False),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_user_settings_user_id', ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('user_id', name='uq_user_settings_user_id'),
            mysql_engine='InnoDB',
            mysql_charset='utf8mb4',
            mysql_collate='utf8mb4_unicode_ci',
        )
        op.create_index('ix_user_settings_user_id', 'user_settings', ['user_id'], unique=False)


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_index('ix_user_settings_user_id', table_name='user_settings')
        op.drop_table('user_settings')
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if 'user_settings' in existing_tables:
        idx_names = {ix['name'] for ix in inspector.get_indexes('user_settings')}
        if 'ix_user_settings_user_id' in idx_names:
            op.drop_index('ix_user_settings_user_id', table_name='user_settings')
        op.drop_table('user_settings')
