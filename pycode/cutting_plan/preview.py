"""Render the standalone cutting trial and the live tablet page from shared markup."""

import json
from pathlib import Path

from . import ROUTE as CUTTING_ROUTE
from .recut import BOOK_ROUTE, COLOURS_ROUTE, MARKED_ROUTE, SEARCH_ROUTE
from .recut_jobs import QUEUE_ROUTE

ROUTE = "/apps/szabasterv/proba"


def render_page() -> bytes:
    return Path(__file__).with_name("preview.html").read_bytes()


def _replace_section(markup: str, start: str, end: str, replacement: str = "") -> str:
    first = markup.index(start)
    last = markup.index(end, first) + len(end)
    return markup[:first] + replacement + markup[last:]


def render_live_page(role: str = "plan", *, can_manage: bool = False) -> bytes:
    markup = render_page().decode("utf-8")
    markup = _replace_section(markup, "/* CUTTING_SAMPLE_START */", "/* CUTTING_SAMPLE_END */",
                              "const SAMPLE199 = null;")
    markup = _replace_section(markup, "<!-- CUTTING_DEMO_BANNER_START -->", "<!-- CUTTING_DEMO_BANNER_END -->")
    config = json.dumps({
        "role": role,
        "canManage": can_manage,
        "endpoint": CUTTING_ROUTE + "/tablet-state" if can_manage else None,
        "recut": {"search": SEARCH_ROUTE, "book": BOOK_ROUTE, "colours": COLOURS_ROUTE,
                  "marked": MARKED_ROUTE, "queue": QUEUE_ROUTE},
    })
    scripts = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8")
                        for name in ("recut.js", "recut_jobs.js"))
    return markup.replace("<!-- CUTTING_LIVE_ASSETS -->",
                          f"<script>window.CUTTING_LIVE={config};</script><script>{scripts}</script>",
                          1).encode("utf-8")
