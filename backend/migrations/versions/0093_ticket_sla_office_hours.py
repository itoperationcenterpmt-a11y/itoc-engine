"""Ticket SLA: office hours for EOS and IT Care, Normal priority rated as Low SLA, on-hold time from ManageEngine.

After upgrading, fetch the on-hold time of older tickets once:  python -m app.cli refresh-tickets --since=YYYY-MM-DD

Revision ID: 0093
Revises: 0092
Create Date: 2026-12-01
"""
import json
from alembic import op
import sqlalchemy as sa

revision = "0093"
down_revision = "0092"
branch_labels = None
depends_on = None

OFFICE = {"units": ["EOS", "IT Care"], "days": [1, 2, 3, 4, 5], "start": "08:00", "end": "17:00", "break_start": "12:00", "break_end": "13:00"}
PARAMS = [
    ("sd.office_hours", OFFICE, "SLA clock: units that count office hours, and the office hours", "json",
     "units = roster units on office hours (everyone else counts 24/7). days: 1 = Monday ... 7 = Sunday. Leave break_start and break_end empty for no break.", 18),
    ("sd.holidays", [], "SLA clock: holidays for office-hour units (one date per line, YYYY-MM-DD)", "list",
     "These days do not count for units on office hours.", 19),
    ("sd.sla_priority_fallback", {"Normal": "Low SLA"}, "SLA for tickets without an SLA name, by priority", "json",
     'For example {"Normal": "Low SLA"}. Priorities not listed here stay unrated.', 20),
]
CHECK = {"label": "No SLA name in ManageEngine, rated by priority", "rule": "sla_assumed"}
FORMULA = ("% within SLA target = tickets within target ÷ (within target + exceeded). Time used = Resolved − Created − On hold, compared to the minute. "
           "Units listed in sd.office_hours (EOS, IT Care) count office hours on working days without the break; others count 24/7. "
           "Target per SLA Name (Admin → Operations → Targets & Parameters). A ticket without an SLA name takes the SLA of its priority when sd.sla_priority_fallback lists it, "
           "otherwise it is not rated. Duration statistics stay in calendar hours.")
PERSON = "Gloriaza Yemima Lawrance Odyardy"


def upgrade():
    c = op.get_bind()
    for key, value, label, editor, description, sort in PARAMS:
        c.execute(sa.text("""INSERT INTO app_parameter (key, value, label, "group", editor, ui, description, sort)
            VALUES (:k, CAST(:v AS jsonb), :l, 'servicedesk', :e, '{}'::jsonb, :d, :s) ON CONFLICT (key) DO NOTHING"""),
                  {"k": key, "v": json.dumps(value), "l": label, "e": editor, "d": description, "s": sort})
    c.execute(sa.text("""UPDATE app_parameter SET value = value || CAST(:v AS jsonb)
        WHERE key = 'sd.quality_checks' AND NOT value @> '[{"rule": "sla_assumed"}]'::jsonb"""), {"v": json.dumps([CHECK])})
    c.execute(sa.text("""UPDATE data_source SET config = jsonb_set(config, '{api_fields,onhold_ms}', '"onhold_time.value"')
        WHERE key = 'manageengine' AND config ? 'api_fields' AND NOT (config -> 'api_fields') ? 'onhold_ms'"""))
    c.execute(sa.text("UPDATE formula SET text = :t WHERE key = 'tkSla'"), {"t": FORMULA})
    # EOS in Jakarta, listed like the other EOS at the representative office. Only where a roster already exists.
    c.execute(sa.text("""INSERT INTO person (name, sys_name, unit, job, branch, is_coordinator, is_shared, exclude_rank, active)
        SELECT CAST(:n AS text), CAST(:n AS text), 'EOS', 'EOS', 'Kantor Perwakilan', false, false, false, true
        WHERE EXISTS (SELECT 1 FROM person WHERE unit = 'EOS')
          AND NOT EXISTS (SELECT 1 FROM person WHERE lower(trim(coalesce(nullif(sys_name, ''), name))) = lower(CAST(:n AS text)))"""), {"n": PERSON})


def downgrade():
    c = op.get_bind()
    c.execute(sa.text("DELETE FROM app_parameter WHERE key IN ('sd.office_hours', 'sd.holidays', 'sd.sla_priority_fallback')"))
    c.execute(sa.text("""UPDATE app_parameter SET value = (SELECT coalesce(jsonb_agg(x), '[]'::jsonb) FROM jsonb_array_elements(value) x WHERE x ->> 'rule' <> 'sla_assumed')
        WHERE key = 'sd.quality_checks'"""))
    c.execute(sa.text("UPDATE data_source SET config = config #- '{api_fields,onhold_ms}' WHERE key = 'manageengine'"))
