"""Account email (SSO matches accounts by it) and the Incidents menu for the roles that have Personnel.

Revision ID: 0089
Revises: 0088
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa

revision = "0089"
down_revision = "0088"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("app_user", sa.Column("email", sa.String(160), nullable=True))   # NULL for existing accounts until an admin fills it in
    op.execute("CREATE UNIQUE INDEX ux_app_user_email ON app_user (lower(email))")
    # usernames that already are an address keep working with SSO
    op.execute("UPDATE app_user SET email = lower(username) WHERE username LIKE '%@%.%'")
    # Incidents is a sub-menu of Personnel: give it to every role that has Personnel ("*" roles have it already)
    op.execute("UPDATE role SET modules = array_append(modules, 'incidents') WHERE 'jadwal' = ANY(modules) AND NOT ('incidents' = ANY(modules))")


def downgrade():
    op.execute("UPDATE role SET modules = array_remove(modules, 'incidents')")
    op.drop_index("ux_app_user_email", table_name="app_user")
    op.drop_column("app_user", "email")
