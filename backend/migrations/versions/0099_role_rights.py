"""Role rights match what each role is described to do. Only roles still in the known old state are changed, and what they were is kept in the audit log
(the downgrade restores from it).

  admin      shift coordinator: writes handovers and incidents, uploads data, reads Admin; no longer changes settings, users or integrations (Super Admin does)
  itoc       shift operator: writes handovers and incidents
  itcare/eos also see the devices of their own location (the location lock applies)
  manajemen  opens the dashboard in the Management view

Revision ID: 0099
Revises: 0098
Create Date: 2026-12-24
"""
import json
from alembic import op
import sqlalchemy as sa

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None

ACTION = "Role rights updated by migration 0099"
DEVICES = ["devices", "devnet", "devcctv", "devops"]


def upgrade():
    db = op.get_bind()
    roles = {r.key: r for r in db.execute(sa.text("SELECT key, modules, can_write, is_admin, admin_view FROM role"))}
    before, users = {}, []

    def change(key, modules=None, **flags):
        r = roles[key]
        before[key] = {"modules": list(r.modules or []), "can_write": r.can_write, "is_admin": r.is_admin}
        new = {"can_write": r.can_write, "is_admin": r.is_admin, **flags}
        db.execute(sa.text("UPDATE role SET modules = :m, can_write = :w, is_admin = :a WHERE key = :k"),
                   {"m": modules if modules is not None else list(r.modules or []), "w": new["can_write"], "a": new["is_admin"], "k": key})

    a = roles.get("admin")
    # someone else must still be able to administer the application
    others = db.execute(sa.text("SELECT count(*) FROM app_user u JOIN role r ON r.key = u.role_key WHERE u.active AND r.is_admin AND r.key <> 'admin'")).scalar()
    if a is not None and a.admin_view and a.is_admin and others:
        change("admin", is_admin=False, can_write=True)
    elif a is not None and a.admin_view and not a.is_admin and not a.can_write:
        change("admin", can_write=True)
    o = roles.get("itoc")
    if o is not None and not o.can_write and not o.is_admin and "ringkasan" in (o.modules or []):
        change("itoc", modules=list(o.modules) + (["serahterima"] if "serahterima" not in o.modules else []), can_write=True)
    for k in ("itcare", "eos"):
        r = roles.get(k)
        if r is not None and "network" in (r.modules or []) and "devices" not in r.modules:
            change(k, modules=list(r.modules) + [m for m in DEVICES if m not in r.modules])
    if db.execute(sa.text("SELECT 1 FROM layout_profile WHERE key = 'management'")).scalar():
        users = [u for (u,) in db.execute(sa.text("UPDATE app_user SET profile = 'management' WHERE role_key = 'manajemen' AND profile = 'default' RETURNING username"))]
    if before or users:
        db.execute(sa.text("INSERT INTO audit_log (at, username, action, detail) VALUES (now() AT TIME ZONE 'Asia/Jakarta', 'system', :a, CAST(:d AS jsonb))"),
                   {"a": ACTION, "d": json.dumps({"before": before, "management_view": users})})


def downgrade():
    db = op.get_bind()
    d = db.execute(sa.text("SELECT detail FROM audit_log WHERE action = :a ORDER BY id DESC LIMIT 1"), {"a": ACTION}).scalar()
    if not d:
        return
    for k, r in (d.get("before") or {}).items():
        db.execute(sa.text("UPDATE role SET modules = :m, can_write = :w, is_admin = :a WHERE key = :k"), {"m": r["modules"], "w": r["can_write"], "a": r["is_admin"], "k": k})
    for u in d.get("management_view") or []:
        db.execute(sa.text("UPDATE app_user SET profile = 'default' WHERE username = :u AND profile = 'management'"), {"u": u})
