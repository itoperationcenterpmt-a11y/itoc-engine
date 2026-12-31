"""Management Summary page, clearer menu names, and a calmer Monitoring Wall.

Only values that still carry the earlier default are changed, so names and wall settings an admin has customised stay.

Revision ID: 0090
Revises: 0089
Create Date: 2026-11-29
"""
import json
from alembic import op
import sqlalchemy as sa

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None

RENAME = [("devnet", "Network", "Network Devices"), ("cctv", "Surveillance", "CCTV Inventory"), ("jadwal", "Personnel", "Shift Operations"), ("kelengkapan", "Data", "Data Completeness")]
OLD_TABS = ["ringkasan", "network", "noc", "servicedesk", "cyber", "devices"]
NEW_TABS = ["ringkasan", "noc", "devices"]


def upgrade():
    c = op.get_bind()
    c.execute(sa.text("""INSERT INTO module (key, label, parent, icon, sort, enabled, filters, note, why)
        VALUES ('executive', 'Management Summary', NULL, 'report', 1, true, CAST(:f AS jsonb), '', '') ON CONFLICT (key) DO NOTHING"""),
              {"f": '{"p":1,"s":0,"l":1,"c":0}'})
    c.execute(sa.text("UPDATE role SET modules = array_append(modules, 'executive') WHERE key = 'manajemen' AND NOT ('executive' = ANY(modules))"))
    for key, old, new in RENAME:
        c.execute(sa.text("UPDATE module SET label = :new WHERE key = :key AND label = :old"), {"key": key, "old": old, "new": new})
    c.execute(sa.text("UPDATE app_parameter SET value = CAST(:new AS jsonb) WHERE key = 'ui.wall_rotate_tabs' AND value = CAST(:old AS jsonb)"),
              {"old": json.dumps(OLD_TABS), "new": json.dumps(NEW_TABS)})
    # 5 s (too short to read) and the first default of 15 s become 25 s; any other value was chosen on purpose and stays
    c.execute(sa.text("UPDATE app_parameter SET value = CAST('25' AS jsonb) WHERE key = 'ui.wall_slide_sec' AND (value #>> '{}')::numeric IN (5, 15)"))


def downgrade():
    c = op.get_bind()
    c.execute(sa.text("UPDATE role SET modules = array_remove(modules, 'executive')"))
    c.execute(sa.text("DELETE FROM module WHERE key = 'executive'"))
    for key, old, new in RENAME:
        c.execute(sa.text("UPDATE module SET label = :old WHERE key = :key AND label = :new"), {"key": key, "old": old, "new": new})
