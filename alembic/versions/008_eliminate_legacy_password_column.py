"""Remove redundant legacy password column from users table (SEC-15)

Revision ID: 008_remove_legacy_password
Revises: 007_invoice_id_protection
Create Date: 2026-12-01 10:15:00
"""
import re
from typing import Sequence, Union
from alembic import context, op
import sqlalchemy as sa

revision: str = '008_remove_legacy_password'
down_revision: Union[str, None] = '007_invoice_id_protection'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BCRYPT_RE = re.compile(r"^\$2[aby]\$(?:0[4-9]|[12]\d|3[01])\$[./A-Za-z0-9]{53}$")
V1_PREFIX = "$bizops-sha256-v1$"
LEGACY_PBKDF2_RE = re.compile(r"^[0-9a-fA-F]{16,64}:[0-9a-fA-F]{64}$")


def _is_supported_secure_hash(val: object) -> bool:
    if not isinstance(val, str):
        return False
    cleaned = val.strip()
    if not cleaned or len(cleaned) > 255 or "\x00" in cleaned:
        return False
    if cleaned.startswith(V1_PREFIX):
        return bool(BCRYPT_RE.match(cleaned[len(V1_PREFIX):]))
    if BCRYPT_RE.match(cleaned):
        return True
    if LEGACY_PBKDF2_RE.match(cleaned):
        return True
    return False


def upgrade() -> None:
    if context.is_offline_mode():
        op.drop_column('users', 'password')
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_columns = [c['name'] for c in inspector.get_columns('users')]

    if 'password_hash' not in user_columns:
        raise RuntimeError("Aborting SEC-15 migration: users.password_hash column does not exist.")

    # Fail-closed compatibility audit before dropping legacy users.password column:
    # refuse migration if any account lacks an approved secure hash in password_hash.
    rows = bind.execute(sa.text("SELECT id, password_hash FROM users")).fetchall()
    incompatible_ids = [int(r[0]) for r in rows if not _is_supported_secure_hash(r[1])]
    if incompatible_ids:
        raise RuntimeError(
            f"Aborting SEC-15 migration: {len(incompatible_ids)} account(s) lack a valid "
            f"password_hash (IDs={incompatible_ids}). Resolve or migrate credentials safely first."
        )

    if 'password' in user_columns:
        with op.batch_alter_table('users') as batch_op:
            batch_op.drop_column('password')


def downgrade() -> None:
    if context.is_offline_mode():
        op.add_column(
            'users',
            sa.Column('password', sa.String(length=255), server_default='', nullable=False)
        )
        return

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_columns = [c['name'] for c in inspector.get_columns('users')]

    # Schema-only downgrade: never populates plaintext credentials into legacy password column.
    if 'password' not in user_columns:
        with op.batch_alter_table('users') as batch_op:
            batch_op.add_column(
                sa.Column('password', sa.String(length=255), server_default='', nullable=False)
            )
