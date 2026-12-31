"""Receivers choose types of alerts (ISP down, XDR threats, ...) instead of broad topics: the topics already chosen become their types.

Revision ID: 0101
Revises: 0100
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0101"
down_revision = "0100"
branch_labels = None
depends_on = None

TYPES = {"network": ["isp_down", "isp_one", "isp_long", "isp_flap", "isp_cap", "web", "wifi"], "devices": ["dev_down", "dev_flap", "site_multi"], "security": ["xdr", "ndr", "ndr_traffic"], "tickets": ["tk_sla", "tk_trend"]}


def _map(change):
    db = op.get_bind()
    for rid, topics in db.execute(sa.text("select id, topics from notify_recipient")).all():
        db.execute(sa.text("update notify_recipient set topics = cast(:t as varchar[]) where id = :i"), {"t": sorted(change(topics or [])), "i": rid})


def upgrade():
    _map(lambda ts: {k for t in ts for k in TYPES.get(t, [t])})


def downgrade():
    back = {k: t for t, ks in TYPES.items() for k in ks}
    _map(lambda ts: {back.get(k, k) for k in ts})
