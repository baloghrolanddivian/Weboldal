"""Isolated, browser-local UX trial; never reads or writes production records."""

from pathlib import Path

ROUTE = "/apps/szabasterv/proba"


def render_page() -> bytes:
    return Path(__file__).with_name("preview.html").read_bytes()
