"""Initial schema for the current models.

This migration also runs on a database created before Alembic existed. In
that case it adds only the tables and indexes that are missing, and
0002_scope_user_data fixes the old per-table constraints.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-11
"""
import sqlalchemy as sa
from alembic import context, op

revision = '0001_initial'
down_revision = None
branch_labels = None
depends_on = None


def _has_table(name):
    # Offline mode has no connection to inspect, so write the full schema.
    if context.is_offline_mode():
        return False
    return sa.inspect(op.get_bind()).has_table(name)


def _create_index_if_missing(name, table, columns, unique=False):
    if not context.is_offline_mode():
        existing = {index['name'] for index in sa.inspect(op.get_bind()).get_indexes(table)}
        if name in existing:
            return
    op.create_index(name, table, columns, unique=unique)


def upgrade():
    if not _has_table('user'):
        op.create_table(
            'user',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('github_id', sa.String(100), unique=True),
            sa.Column('username', sa.String(100), nullable=False, unique=True),
            sa.Column('name', sa.String(100)),
            sa.Column('email', sa.String(120), unique=True),
            sa.Column('avatar_url', sa.String(255)),
            sa.Column('password_hash', sa.String(255)),
            sa.Column('is_trial', sa.Boolean()),
            sa.Column('access_token', sa.String(500)),
            sa.Column('created_at', sa.DateTime(timezone=True)),
        )

    if not _has_table('repository'):
        op.create_table(
            'repository',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('github_repo_id', sa.String(100), nullable=False),
            sa.Column('name', sa.String(100), nullable=False),
            sa.Column('full_name', sa.String(200), nullable=False),
            sa.Column('description', sa.Text()),
            sa.Column('language', sa.String(50)),
            sa.Column('is_private', sa.Boolean()),
            sa.Column('is_monitored', sa.Boolean()),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
            sa.UniqueConstraint('user_id', 'github_repo_id', name='uq_repository_user_github_id'),
        )

    if not _has_table('settings'):
        op.create_table(
            'settings',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
            sa.Column('auto_mode', sa.Boolean()),
            sa.Column('agent_personality', sa.String(50)),
            sa.Column('rules_json', sa.Text()),
            sa.Column('notification_prefs', sa.Text()),
        )

    if not _has_table('issue_analysis'):
        op.create_table(
            'issue_analysis',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
            sa.Column('issue_number', sa.Integer(), nullable=False),
            sa.Column('repo_full_name', sa.String(200), nullable=False),
            sa.Column('summary', sa.Text()),
            sa.Column('label', sa.String(50)),
            sa.Column('priority', sa.String(20)),
            sa.Column('suggested_action', sa.Text()),
            sa.Column('ai_score', sa.Integer()),
            sa.Column('created_at', sa.DateTime(timezone=True)),
            sa.UniqueConstraint('user_id', 'repo_full_name', 'issue_number', name='uq_issue_analysis_user_issue'),
        )
        _create_index_if_missing('ix_issue_analysis_user_id', 'issue_analysis', ['user_id'])

    if not _has_table('activity_log'):
        op.create_table(
            'activity_log',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('action_type', sa.String(50), nullable=False),
            sa.Column('issue_number', sa.String(20)),
            sa.Column('repo_name', sa.String(100)),
            sa.Column('details', sa.Text()),
            sa.Column('timestamp', sa.DateTime(timezone=True)),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
        )

    if not _has_table('chat_message'):
        op.create_table(
            'chat_message',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
            sa.Column('role', sa.String(20), nullable=False),
            sa.Column('content', sa.Text(), nullable=False),
            sa.Column('timestamp', sa.DateTime(timezone=True)),
        )

    if not _has_table('security_case'):
        op.create_table(
            'security_case',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('finding_id', sa.String(300), nullable=False),
            sa.Column('source', sa.String(40), nullable=False),
            sa.Column('repository', sa.String(200), nullable=False),
            sa.Column('alert_number', sa.Integer(), nullable=False),
            sa.Column('title', sa.String(500), nullable=False),
            sa.Column('severity', sa.String(30), nullable=False),
            sa.Column('status', sa.String(30), nullable=False),
            sa.Column('evidence_url', sa.String(500)),
            sa.Column('linked_work_item_number', sa.Integer()),
            sa.Column('linked_work_item_title', sa.String(500)),
            sa.Column('linked_work_item_url', sa.String(500)),
            sa.Column('linked_work_item_kind', sa.String(20)),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
            sa.UniqueConstraint('user_id', 'finding_id', name='uq_security_case_user_finding'),
        )
        _create_index_if_missing('ix_security_case_user_id', 'security_case', ['user_id'])

    if not _has_table('auth_event'):
        op.create_table(
            'auth_event',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('event', sa.String(30), nullable=False),
            sa.Column('email', sa.String(120)),
            sa.Column('ip_address', sa.String(45)),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id')),
        )
        _create_index_if_missing('ix_auth_event_created_at', 'auth_event', ['created_at'])

    if not _has_table('app_session'):
        op.create_table(
            'app_session',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('token_hash', sa.String(64), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('revoked_at', sa.DateTime(timezone=True)),
        )
        _create_index_if_missing('ix_app_session_token_hash', 'app_session', ['token_hash'], unique=True)
        _create_index_if_missing('ix_app_session_user_id', 'app_session', ['user_id'])


def downgrade():
    for table in (
        'app_session',
        'auth_event',
        'security_case',
        'chat_message',
        'activity_log',
        'issue_analysis',
        'settings',
        'repository',
        'user',
    ):
        if _has_table(table):
            op.drop_table(table)
