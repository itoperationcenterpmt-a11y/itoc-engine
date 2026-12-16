"""Indexes for range queries that scanned the whole table: wifi_session by started_at (its primary key leads with mac), open Zabbix events,
ticket resolved_at, and the audit log by user.

Revision ID: 0098
Revises: 0097
Create Date: 2026-12-09
"""
from alembic import op

revision = "0098"
down_revision = "0097"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE INDEX IF NOT EXISTS ix_wifi_session_started ON wifi_session (started_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_ticket_resolved_at ON ticket (resolved_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_zbx_event_open ON zbx_event (hostid) WHERE end_at IS NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_audit_user_at ON audit_log (username, at DESC)")


def downgrade():
    for n in ("ix_audit_user_at", "ix_zbx_event_open", "ix_ticket_resolved_at", "ix_wifi_session_started"):
        op.execute(f"DROP INDEX IF EXISTS {n}")
