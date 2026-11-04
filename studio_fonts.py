"""Font declarations shared by studio pagination and document rendering."""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=2)
def studio_font_css(*, embedded=False):
    fonts = Path(__file__).resolve().parent / "static/redesign/fonts"

    def source(name):
        path = fonts / name
        if embedded:
            return "data:font/ttf;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        return path.as_uri()

    regular = source("plex-arabic-regular.ttf")
    semibold = source("plex-arabic-semibold.ttf")
    return (f"@font-face{{font-family:'Studio Arabic';font-weight:400;src:url('{regular}')}}"
            f"@font-face{{font-family:'IBM Plex Sans Arabic';font-weight:400;src:url('{regular}')}}"
            f"@font-face{{font-family:'IBM Plex Sans Arabic';font-weight:600;src:url('{semibold}')}}")
