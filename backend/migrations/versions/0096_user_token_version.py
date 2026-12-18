"""app_user.token_version: login tokens carry it as claim "tv"; logout and password change bump it, so tokens issued before stop working.

Revision ID: 0096
Revises: 0095
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("app_user", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("app_user", "token_version")
