import os
from logging.config import fileConfig

from alembic import context
from flask import current_app
import sqlalchemy as sa

config = context.config
# Flask-Migrate points config_file_name at migrations/alembic.ini by default,
# but this repository intentionally keeps its Alembic configuration in code.
# Only load logging configuration when an ini file is actually present.
if config.config_file_name and os.path.isfile(config.config_file_name):
    fileConfig(config.config_file_name)

target_metadata = current_app.extensions["migrate"].db.metadata


def get_engine():
    try:
        return current_app.extensions["migrate"].db.engine
    except (AttributeError, TypeError):
        return current_app.extensions["migrate"].db.get_engine()


def get_engine_url():
    return get_engine().url.render_as_string(hide_password=False).replace("%", "%%")


def run_migrations_offline():
    context.configure(
        url=get_engine_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = get_engine()
    with connectable.connect() as connection:
        # Alembic's default version_num is VARCHAR(32), but this project uses
        # descriptive revision IDs longer than 32 chars. Pre-create the internal
        # version table with sufficient width before the first revision runs.
        version_table = sa.Table(
            "alembic_version",
            sa.MetaData(),
            sa.Column("version_num", sa.String(length=128), primary_key=True),
        )
        version_table.create(connection, checkfirst=True)
        # Table.create(checkfirst=True) starts SQLAlchemy's implicit transaction.
        # Commit that bootstrap DDL before Alembic establishes its migration
        # transaction; otherwise Alembic may treat it as an external transaction
        # and the connection context rolls back every revision on close.
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
