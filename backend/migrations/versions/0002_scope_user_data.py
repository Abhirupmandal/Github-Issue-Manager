"""Scope repositories and analysis caches to one user.

Earlier versions made github_repo_id unique for the whole table and stored
analysis rows without an owner. This migration fixes both.

SQLite only: the repository table must be rebuilt to remove the old
single-column UNIQUE constraint.

Revision ID: 0002_scope_user_data
Revises: 0001_initial
Create Date: 2026-12-11
"""
import sqlalchemy as sa
from alembic import context, op

revision = '0002_scope_user_data'
down_revision = '0001_initial'
branch_labels = None
depends_on = None

REPOSITORY_COLUMNS = (
    'id, github_repo_id, name, full_name, description, language, '
    'is_private, is_monitored, user_id'
)


def _single_column_unique_index(table, column):
    """Detect an old inline UNIQUE constraint through SQLite PRAGMA data."""
    bind = op.get_bind()
    for row in bind.exec_driver_sql(f"PRAGMA index_list('{table}')"):
        if not row[2]:
            continue
        index_columns = [r[2] for r in bind.exec_driver_sql(f"PRAGMA index_info('{row[1]}')")]
        if index_columns == [column]:
            return True
    return False


def upgrade():
    if context.is_offline_mode():
        # The migration reads the current schema to decide what to change.
        raise RuntimeError('Run 0002_scope_user_data online, not with --sql.')
    bind = op.get_bind()
    if bind.dialect.name != 'sqlite':
        raise RuntimeError('This migration supports SQLite only.')

    if not _single_column_unique_index('repository', 'github_repo_id'):
        print("'repository' already allows one row per user.")
    else:
        op.execute("""
            CREATE TABLE repository_new (
                id INTEGER NOT NULL PRIMARY KEY,
                github_repo_id VARCHAR(100) NOT NULL,
                name VARCHAR(100) NOT NULL,
                full_name VARCHAR(200) NOT NULL,
                description TEXT,
                language VARCHAR(50),
                is_private BOOLEAN,
                is_monitored BOOLEAN,
                user_id INTEGER NOT NULL,
                CONSTRAINT uq_repository_user_github_id UNIQUE (user_id, github_repo_id)
            )
        """)
        op.execute(f"""
            INSERT INTO repository_new ({REPOSITORY_COLUMNS})
            SELECT {REPOSITORY_COLUMNS} FROM repository
        """)
        op.execute('DROP TABLE repository')
        op.execute('ALTER TABLE repository_new RENAME TO repository')

    columns = {column['name'] for column in sa.inspect(bind).get_columns('issue_analysis')}
    if 'user_id' in columns:
        print("'issue_analysis' already has user_id.")
    else:
        op.execute('ALTER TABLE issue_analysis ADD COLUMN user_id INTEGER REFERENCES user(id)')
        # Old cache rows have no owner, so no user can use them.
        op.execute('DELETE FROM issue_analysis')

    op.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS uq_issue_analysis_user_issue '
        'ON issue_analysis (user_id, repo_full_name, issue_number)'
    )


def downgrade():
    raise NotImplementedError(
        'This migration cannot be reversed safely: old analysis rows have no '
        'owner, and two users may already monitor the same repository.'
    )
