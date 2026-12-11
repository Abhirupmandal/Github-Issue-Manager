"""Alembic environment for IssueAgent.

The database URL and metadata come from the Flask app, so this file has one
source of truth for the schema.
"""
from logging.config import fileConfig

from alembic import context

from backend.app import create_app
from backend.config import Config
from backend.extensions import db


class MigrationConfig(Config):
    # Alembic owns the schema during a migration. Do not create tables first.
    AUTO_CREATE_SCHEMA = False


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

app = create_app(MigrationConfig)
target_metadata = db.metadata


def get_url():
    return app.config['SQLALCHEMY_DATABASE_URI']


def run_migrations_offline():
    """Write the SQL to stdout instead of running it."""
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with app.app_context():
        with db.engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=True,
            )
            with context.begin_transaction():
                context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
