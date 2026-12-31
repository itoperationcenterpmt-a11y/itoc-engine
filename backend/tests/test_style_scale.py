"""The style sheet keeps to one type scale and one spacing scale, so pages stay consistent as they grow."""
import re
from pathlib import Path

import pytest

FRONT = next((p / "frontend" for p in Path(__file__).resolve().parents if (p / "frontend" / "app.css").exists()), None)
pytestmark = pytest.mark.skipif(FRONT is None, reason="frontend not mounted")

TEXT = {"11", "12", "13", "15", "17", "20", "24", "32"}
SPACE = {"0", "1", "2", "4", "6", "8", "12", "16", "20", "24", "32"}
FITTED = re.compile(r"wall|\.wb-|wslide|\.lg-|\.lk-|vz-heat")      # TV wall, sign-in and heatmap are fitted to their box


def _rules():
    for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", (FRONT / "app.css").read_text(encoding="utf-8")):
        if not FITTED.search(sel):
            yield sel.strip()[-60:], body


def test_font_sizes_are_on_the_scale():
    off = [(s, v) for s, b in _rules() for v in re.findall(r"font(?:-size)?:[^;]*?([\d.]+)px\*var\(--fs\)", b) if "clamp" not in b and v not in TEXT]
    assert not off


def test_spacing_is_on_the_scale():
    off = []
    for s, b in _rules():
        for prop, val in re.findall(r"(?:^|[;\s])((?:row-|column-)?gap|(?:padding|margin)(?:-\w+)?):([^;]+)", b):
            if "(" in val or prop in ("padding-left", "padding-right"):       # env()/calc(), and room for an icon inside a field
                continue
            off += [(s, prop, v) for v in re.findall(r"([\d.]+)px", val) if float(v) <= 32 and v not in SPACE]     # above 32: page margins
    assert not off
