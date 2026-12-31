"""Add NODE (Network & Security) data source connector.

Revision ID: 0102
Revises: 0101
Create Date: 2026-12-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        INSERT INTO data_source (key, label, mode, enabled, interval_min, config, tip, cursor)
        VALUES (
            'node',
            'NODE (Network & Security)',
            'api',
            false,
            60,
            '{"base_url": "", "verify_tls": true, "backfill_days": 4}'::jsonb,
            'NODE API (http://host:8989): pulls daily cybersecurity summaries (/api/v1/security/daily) and SOC telemetry.',
            '{}'::jsonb
        )
        ON CONFLICT (key) DO NOTHING
    """))


def downgrade():
    op.execute(sa.text("DELETE FROM data_source WHERE key = 'node'"))
