"""Shift report for ITOC, EOS and IT Care, and report schedules that send each period once.

- report_schedule: audience (ops | mgmt), attach (pdf, xlsx), last_period (the period last sent, so a missed run is caught up and none is sent twice).
- report_run: one row per scheduled run (period, sent or failed, channels).
- The EOS and IT Care roles may open Insights (shift report of their own location; the server keeps them on that location).
- Parameters: ui.auto_refresh_sec (silent refresh of the open page) and notify.sync_failed_repeat_h (reminder while a source stays down).

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("report_schedule", sa.Column("audience", sa.String(10), nullable=False, server_default="ops"))
    op.add_column("report_schedule", sa.Column("attach", JSONB, nullable=False, server_default="[]"))
    op.add_column("report_schedule", sa.Column("last_period", sa.String(60), nullable=True))
    op.execute("""UPDATE report_schedule SET attach = jsonb_build_array(fmt) WHERE fmt IN ('pdf', 'xlsx')""")
    op.create_table(
        "report_run",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("schedule_id", sa.Integer, sa.ForeignKey("report_schedule.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime, nullable=False),
        sa.Column("period", sa.String(60), nullable=False),
        sa.Column("ok", sa.Boolean, nullable=False),
        sa.Column("channels", sa.String(60), nullable=False, server_default=""),
        sa.Column("message", sa.Text, nullable=True),
    )
    op.create_index("ix_report_run_schedule_id", "report_run", ["schedule_id"])
    op.create_index("ix_report_run_at", "report_run", ["at"])
    op.execute("""UPDATE role SET modules = array_append(modules, 'insight') WHERE key IN ('eos', 'itcare') AND NOT ('insight' = ANY(modules)) AND NOT ('*' = ANY(modules))""")
    c = op.get_bind()
    c.execute(sa.text("""INSERT INTO app_parameter (key, value, label, "group", editor, ui, description, sort)
        VALUES ('ui.auto_refresh_sec', '90'::jsonb, 'Refresh the open page every (seconds, 0 = off)', 'tampilan', 'number',
                '{"min": 0, "max": 3600, "step": 10}'::jsonb, 'The page reloads its figures in the background while it is visible. Values under 30 count as 30. The TV / Wall view keeps its own refresh.', 85)
        ON CONFLICT (key) DO NOTHING"""))
    c.execute(sa.text("""INSERT INTO app_parameter (key, value, label, "group", editor, ui, description, sort)
        VALUES ('notify.sync_failed_repeat_h', '6'::jsonb, 'Sync failure: remind every (hours, 0 = only once)', 'umum', 'number',
                '{"min": 0, "max": 168, "step": 1}'::jsonb, 'A failing source is sent to the webhooks once when it fails, then at most once per this many hours, and once when it works again.', 90)
        ON CONFLICT (key) DO NOTHING"""))


def downgrade():
    op.execute("DELETE FROM app_parameter WHERE key IN ('ui.auto_refresh_sec', 'notify.sync_failed_repeat_h')")
    op.execute("""UPDATE role SET modules = array_remove(modules, 'insight') WHERE key IN ('eos', 'itcare')""")
    op.drop_index("ix_report_run_at", "report_run")
    op.drop_index("ix_report_run_schedule_id", "report_run")
    op.drop_table("report_run")
    op.drop_column("report_schedule", "last_period")
    op.drop_column("report_schedule", "attach")
    op.drop_column("report_schedule", "audience")
