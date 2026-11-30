"""A more general name for the Personnel menu (schedule, handover, incidents) and a plainer note on Incidents.

Only earlier default texts are changed.

Revision ID: 0091
Revises: 0090
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None


def upgrade():
    c = op.get_bind()
    c.execute(sa.text("UPDATE module SET label = 'Operations' WHERE key = 'jadwal' AND label IN ('Shift Operations', 'Personnel')"))
    c.execute(sa.text("UPDATE module SET note = 'Record and follow up disruptions across shifts.' WHERE key = 'incidents' AND note = 'Major incident war room and cross-shift timeline.'"))


def downgrade():
    op.get_bind().execute(sa.text("UPDATE module SET label = 'Shift Operations' WHERE key = 'jadwal' AND label = 'Operations'"))
