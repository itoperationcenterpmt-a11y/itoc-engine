"""Insights: the analysis runs every 5 minutes, the description of the page still said 30

Revision ID: 0103
Revises: 0102
"""
from alembic import op

revision = "0103"
down_revision = "0102"


def upgrade():
    op.execute("UPDATE module SET note = replace(note, 'every 30 minutes', 'every 5 minutes') WHERE key = 'insight'")


def downgrade():
    op.execute("UPDATE module SET note = replace(note, 'every 5 minutes', 'every 30 minutes') WHERE key = 'insight'")
