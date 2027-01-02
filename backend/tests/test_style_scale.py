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
    for name in ("app.css", "skins.css"):
        for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", (FRONT / name).read_text(encoding="utf-8")):
            if not FITTED.search(sel):
                yield sel.strip()[-60:], body


def test_themes_are_the_same_on_the_server_and_in_the_browser():
    from app.routers.dashboard import SKINS
    js = (FRONT / "theme.js").read_text(encoding="utf-8")
    assert tuple(re.findall(r'\["(\w+)", "', js.split("const SKINS = ")[1].split(";")[0])) == SKINS
    css = (FRONT / "skins.css").read_text(encoding="utf-8")
    assert all(f'data-skin="{k}"' in css for k in SKINS if k != "default")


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
