"""Availability target for devices, cameras, access points and speakers (was fixed at 95% in the code), now 90% and set under Admin > Targets & Parameters.

Revision ID: 0094
Revises: 0093
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None


def upgrade():
    op.get_bind().execute(sa.text("""INSERT INTO app_parameter (key, value, label, "group", editor, ui, description, sort)
        VALUES ('dev.avail_target', '0.9'::jsonb, 'Availability target: devices, cameras, access points and speakers', 'devices', 'percent',
                '{"min": 0.5, "max": 1, "step": 0.01}'::jsonb, 'Gauges and cards show Below target under this value. Also used by the reports.', 0)
        ON CONFLICT (key) DO NOTHING"""))


def downgrade():
    op.get_bind().execute(sa.text("DELETE FROM app_parameter WHERE key = 'dev.avail_target'"))
