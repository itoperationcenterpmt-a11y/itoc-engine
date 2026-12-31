"""TV View settings: screens per menu while rotating, and what the Overview shows on the TV for each dashboard view.

Revision ID: 0092
Revises: 0091
Create Date: 2026-11-29
"""
import json
from alembic import op
import sqlalchemy as sa

revision = "0092"
down_revision = "0091"
branch_labels = None
depends_on = None

PARAMS = [
    ("ui.wall_max_screens", 2, "Wall Mode: screens per menu while rotating", "number", {"min": 1, "max": 6, "step": 1},
     "How many screens of one menu are shown before the TV moves to the next menu.", 84),
    ("ui.wall_boards", {}, "Wall Mode: Overview board per dashboard view", "json", {},
     "Set under Admin > System > TV View. Empty = the standard setup of each view.", 85),
]


def upgrade():
    c = op.get_bind()
    for key, value, label, editor, ui, description, sort in PARAMS:
        c.execute(sa.text("""INSERT INTO app_parameter (key, value, label, "group", editor, ui, description, sort)
            VALUES (:k, CAST(:v AS jsonb), :l, 'tampilan', :e, CAST(:u AS jsonb), :d, :s) ON CONFLICT (key) DO NOTHING"""),
                  {"k": key, "v": json.dumps(value), "l": label, "e": editor, "u": json.dumps(ui), "d": description, "s": sort})


def downgrade():
    op.get_bind().execute(sa.text("DELETE FROM app_parameter WHERE key IN ('ui.wall_max_screens', 'ui.wall_boards')"))
