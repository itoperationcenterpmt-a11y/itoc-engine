"""Chat command /network (alias /jaringan): the Quick Summary of network devices, added to the stored command list after /cctv.

Revision ID: 0102
Revises: 0101
Create Date: 2026-12-31
"""
import json

from alembic import op
from sqlalchemy import text

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None

NEW = {"name": "network", "aliases": ["jaringan"], "kind": "network", "scope": "duty", "branch_arg": True, "group": "area", "help": "status perangkat jaringan (AP, switch, radio, firewall)"}


def upgrade():
    c = op.get_bind()
    row = c.execute(text("SELECT value FROM app_parameter WHERE key = 'chat.commands'")).first()
    if not row or not isinstance(row[0], dict):
        return
    cmds = [x for x in row[0].get("commands", []) if isinstance(x, dict)]
    taken = {str(n).strip().lower().lstrip("/") for x in cmds for n in [x.get("name", "")] + list(x.get("aliases") or [])}
    if not cmds or "network" in taken:
        return
    new = {**NEW, "aliases": [a for a in NEW["aliases"] if a not in taken]}
    at = next((i + 1 for i, x in enumerate(cmds) if x.get("name") == "cctv"), len(cmds))
    c.execute(text("UPDATE app_parameter SET value = CAST(:v AS jsonb) WHERE key = 'chat.commands'"), {"v": json.dumps({**row[0], "commands": cmds[:at] + [new] + cmds[at:]}, ensure_ascii=False)})


def downgrade():
    pass
