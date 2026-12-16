"""Pure tests (no database): a Config built in memory with the shifts and parameters of seed/defaults.json."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ITOC_JWT_SECRET", "test-secret-" + "x" * 40)
os.environ.setdefault("ITOC_SECRET_KEY", "")

from app.store import Config  # noqa: E402
from app.timeutil import ShiftClock  # noqa: E402

SHIFTS = [{"no": 1, "code": "P", "name": "Pagi", "start": 8}, {"no": 2, "code": "S", "name": "Sore", "start": 15}, {"no": 3, "code": "M", "name": "Malam", "start": 22}]
TEAMS = [{"code": str(i), "label": f"Team {i}", "offset": i - 1, "sort": i} for i in range(1, 5)]
ROTATION = {"pattern": "PPSSMMOO", "anchor": "2026-10-01", "team_step": 2, "off_code": "O"}
OFFICE = {"units": ["EOS", "IT Care"], "days": [1, 2, 3, 4, 5], "start": "08:00", "end": "17:00", "break_start": "12:00", "break_end": "13:00"}


def make_cfg(**params) -> Config:
    p = {"tz_offset_hours": 7, "rotation": ROTATION, "sd.office_hours": OFFICE, "sd.unassigned": "Not Assigned", **params}
    people = [{"name": "Budi EOS", "sys": "budi", "unit": "EOS", "is_shared": False, "branch": "Branch Parepare"},
              {"name": "Ani ITOC", "sys": "ani", "unit": "Team 1", "is_shared": False, "branch": ""}]
    return Config(params=p, shifts=SHIFTS, teams=TEAMS, sites=["Head Office", "Branch Parepare"], people=people, isps=[],
                  sla={"High": 4.0, "Medium": 8.0, "Low": 24.0}, modules=[], roles={}, formulas=[], sources={},
                  clock=ShiftClock(SHIFTS, TEAMS, ROTATION))


@pytest.fixture
def cfg():
    return make_cfg()
