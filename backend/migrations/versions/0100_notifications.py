"""Notification engine: recipients, one outbox with retries and history, report archive, and rules.

- notify_recipient: Telegram chats, WhatsApp numbers / groups and email addresses with their topics and branches.
- notify_message: outbox and delivery history. Existing webhooks and scheduled reports go through it as well.
- notify_state: rules, worker heartbeat, last Telegram update.
- report_archive, report_archive_file: every scheduled report as it was sent.
- report_schedule.targets: registered recipients of a schedule.
- Findings already stored are marked as notified, so the first run does not send the backlog.

Revision ID: 0100
Revises: 0099
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0100"
down_revision = "0099"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notify_recipient",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("channel", sa.String(12), nullable=False),
        sa.Column("target", sa.String(160), nullable=False),
        sa.Column("topics", ARRAY(sa.String), nullable=False, server_default="{}"),
        sa.Column("sites", ARRAY(sa.String), nullable=False, server_default="{}"),
        sa.Column("alerts", sa.String(10), nullable=False, server_default="critical"),
        sa.Column("digest", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("escalation", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("commands", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("channel", "target", name="ux_notify_recipient_target"),
    )
    op.create_table(
        "report_archive",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("schedule_id", sa.Integer, nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("period", sa.String(120), nullable=False, server_default=""),
        sa.Column("frequency", sa.String(20), nullable=False, server_default=""),
        sa.Column("site", sa.String(120), nullable=True),
        sa.Column("html", sa.Text, nullable=False),
    )
    op.create_index("ix_report_archive_created_at", "report_archive", ["created_at"])
    op.create_index("ix_report_archive_schedule_id", "report_archive", ["schedule_id"])
    op.create_table(
        "report_archive_file",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("archive_id", sa.Integer, sa.ForeignKey("report_archive.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("mime", sa.String(120), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
    )
    op.create_index("ix_report_archive_file_archive_id", "report_archive_file", ["archive_id"])
    op.create_table(
        "notify_message",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("channel", sa.String(12), nullable=False),
        sa.Column("recipient_id", sa.Integer, sa.ForeignKey("notify_recipient.id", ondelete="SET NULL"), nullable=True),
        sa.Column("webhook_id", sa.Integer, sa.ForeignKey("webhook.id", ondelete="SET NULL"), nullable=True),
        sa.Column("to_name", sa.String(160), nullable=False, server_default=""),
        sa.Column("target", sa.Text, nullable=False, server_default=""),
        sa.Column("event", sa.String(30), nullable=False, server_default=""),
        sa.Column("subject", sa.String(240), nullable=False, server_default=""),
        sa.Column("body", sa.Text, nullable=False, server_default=""),
        sa.Column("html", sa.Text, nullable=True),
        sa.Column("data", JSONB, nullable=True),
        sa.Column("refs", JSONB, nullable=False, server_default="[]"),
        sa.Column("archive_id", sa.Integer, sa.ForeignKey("report_archive.id", ondelete="SET NULL"), nullable=True),
        sa.Column("schedule_id", sa.Integer, nullable=True),
        sa.Column("period", sa.String(60), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
        sa.Column("step", sa.Integer, nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_try", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=True),
        sa.Column("sent_at", sa.DateTime, nullable=True),
        sa.Column("detail", sa.String(300), nullable=True),
    )
    for c in ("created_at", "recipient_id", "schedule_id", "status"):
        op.create_index("ix_notify_message_" + c, "notify_message", [c])
    op.create_table("notify_state", sa.Column("key", sa.String(40), primary_key=True), sa.Column("value", JSONB, nullable=False))
    op.add_column("report_schedule", sa.Column("targets", JSONB, nullable=False, server_default="[]"))
    op.execute("UPDATE insight SET notified = true WHERE notified = false")
    c = op.get_bind()
    for key, val, label, desc, sort in (
            ("retention.notify_days", "90", "Keep delivery history (days, 0 = for ever)", "Messages sent by email, Telegram, WhatsApp and webhooks.", 92),
            ("retention.report_archive_days", "365", "Keep archived scheduled reports (days, 0 = for ever)", "Monthly reports are always kept.", 93)):
        c.execute(sa.text("""INSERT INTO app_parameter (key, value, label, "group", editor, ui, description, sort)
            VALUES (:k, CAST(:v AS jsonb), :l, 'umum', 'number', '{"min": 0, "max": 3650, "step": 1}'::jsonb, :d, :s) ON CONFLICT (key) DO NOTHING"""),
                  {"k": key, "v": val, "l": label, "d": desc, "s": sort})


def downgrade():
    op.execute("DELETE FROM app_parameter WHERE key IN ('retention.notify_days', 'retention.report_archive_days')")
    op.drop_column("report_schedule", "targets")
    for t in ("notify_state", "notify_message", "report_archive_file", "report_archive", "notify_recipient"):
        op.drop_table(t)
