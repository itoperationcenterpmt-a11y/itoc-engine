"""Schedules made before the pictures existed send them too; untick "Images in the message" to leave them out

Revision ID: 0104
Revises: 0103
"""
from alembic import op

revision = "0104"
down_revision = "0103"


def upgrade():
    op.execute("""UPDATE report_schedule SET attach = '["img"]'::jsonb || attach WHERE NOT attach ? 'img' AND report_kind <> 'servicedesk' AND channel <> 'webhook'""")


def downgrade():
    pass
