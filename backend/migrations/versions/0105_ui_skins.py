"""Themes: each person may pick one (app_user.skin); ui.default_skin is used by everyone who has not

Revision ID: 0105
Revises: 0104
"""
import json
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "0105"
down_revision = "0104"


def upgrade():
    op.add_column("app_user", sa.Column("skin", sa.String(20), nullable=True))
    op.get_bind().execute(text('INSERT INTO app_parameter ("key", "value", label, "group", editor, ui, description, sort) '
                               "VALUES ('ui.default_skin', CAST(:v AS jsonb), 'Default theme', 'tampilan', 'text', '{}'::jsonb, 'default, command, lanes, or control.', 214) ON CONFLICT (\"key\") DO NOTHING"),
                          {"v": json.dumps("default")})


def downgrade():
    op.execute("DELETE FROM app_parameter WHERE \"key\" = 'ui.default_skin'")
    op.drop_column("app_user", "skin")
