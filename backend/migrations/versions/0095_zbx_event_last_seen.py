"""zbx_event.last_seen_at: when an open Zabbix event was last seen, so an event that vanishes from Zabbix (trigger or template deleted, host removed) can be closed at that moment instead of staying open for ever.

Revision ID: 0095
Revises: 0094
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("zbx_event", sa.Column("last_seen_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("zbx_event", "last_seen_at")
