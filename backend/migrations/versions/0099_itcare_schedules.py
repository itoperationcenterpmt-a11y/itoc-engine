"""IT Care is a unit, no longer "the Head Office": scheduled Duty Reports that were set to the Head Office location kept meaning IT Care, so they are stored with the site "IT Care".
The EOS engineer who sits in the Head Office now has an EOS report of his own.

Revision ID: 0099
Revises: 0098
Create Date: 2026-12-10
"""
from alembic import op

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE report_schedule SET site = 'IT Care' WHERE report_kind = 'shift_summary' AND site IN (SELECT name FROM site WHERE kind = 'ho')")


def downgrade():
    op.execute("UPDATE report_schedule SET site = (SELECT name FROM site WHERE kind = 'ho' ORDER BY sort LIMIT 1) WHERE report_kind = 'shift_summary' AND site = 'IT Care'")
