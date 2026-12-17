import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from alembic import context

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.database import Base, DATABASE_URL, IS_POSTGRES, normalize_database_url
import backend.models  # Ensure all models are registered

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url():
    """Returns database URL from transient migration env override, environment, or alembic config."""
    db_url = normalize_database_url(
        os.environ.get("ALEMBIC_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or os.environ.get("MYSQL_URL")
        or ""
    )
    if db_url:
        return db_url
    return config.get_main_option("sqlalchemy.url")


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    url = get_url()
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = url

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    expected_db = (os.environ.get("ALEMBIC_EXPECTED_DB") or "").strip()
    expected_user = (os.environ.get("ALEMBIC_EXPECTED_USER") or "").strip()
    if expected_db or expected_user:
        from sqlalchemy import text as sa_text
        with connectable.connect() as check_conn:
            actual_db, actual_user_host = check_conn.execute(
                sa_text("SELECT DATABASE(), CURRENT_USER()")
            ).fetchone()
            actual_user = str(actual_user_host or "").split("@", 1)[0]
            if expected_db and str(actual_db or "") != expected_db:
                raise RuntimeError(
                    f"ALEMBIC SAFETY ABORT: Connected database '{actual_db}' != expected '{expected_db}'"
                )
            if expected_user and actual_user != expected_user:
                raise RuntimeError(
                    f"ALEMBIC SAFETY ABORT: Connected account '{actual_user}' != expected '{expected_user}'"
                )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
