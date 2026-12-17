#!/usr/bin/env python3
"""Fail when the built site uses a Font Awesome class or glyph that the self-hosted subset does not ship.

    pip install fonttools brotli
    python3 tests/test_icon_subset.py [_site]

Two checks: (1) every `fa-*` class in a built page has a rule in css/fa-subset.css; (2) every codepoint those
rules draw (plus the Sass mailto glyph) exists in one of the committed fonts/*-subset.woff2, so regenerated CSS
with stale fonts fails too.

Fix a failure by re-running scripts/build_icon_subset.py (it rescans the sources) and committing its output.
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_icon_subset import stylesheet_codepoints  # noqa: E402

# Classes in templates that are not Font Awesome icons. fa-copyright-mark (footer) has never existed in FA,
# so it renders nothing today with the CDN kit too; use fa-copyright if the footer should show the icon.
NOT_FA = {"fa-copyright-mark"}
FONTS = ("fa-solid-900", "fa-brands-400", "fa-regular-400")
FA_STYLE = re.compile(r"(?:^|\s)fa[bsr]?(?:\s|$)|(?:^|\s)fa-(?:solid|brands|regular)(?:\s|$)")


class ClassCollector(HTMLParser):
    """Collects class attribute values regardless of quote style (single, double or unquoted)."""

    def __init__(self) -> None:
        super().__init__()
        self.classes: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.classes += [v for k, v in attrs if k == "class" and v]


def classes_in(html: str) -> list[str]:
    parser = ClassCollector()
    parser.feed(html)
    return parser.classes


def main() -> None:
    site = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site")
    css = (ROOT / "css" / "fa-subset.css").read_text()
    defined = set(re.findall(r"\.(fa-[a-z0-9-]+)", css))
    used: dict[str, str] = {}
    pages = list(site.rglob("*.html"))
    assert pages, f"no built pages under {site}"
    for page in pages:
        for cls in classes_in(page.read_text(errors="replace")):
            if FA_STYLE.search(cls):
                for tok in re.findall(r"(?:^|(?<=\s))fa-[a-z0-9-]+", cls):
                    used.setdefault(tok, str(page.relative_to(site)))
    missing = {t: p for t, p in used.items() if t not in defined and t not in NOT_FA}

    shipped: set[int] = set()
    for font in FONTS:
        assert f"/fonts/{font}-subset.woff2" in css, f"{font} @font-face missing from fa-subset.css"
        path = ROOT / "fonts" / f"{font}-subset.woff2"
        assert path.is_file(), f"{path.name} missing"
        shipped |= set(TTFont(path).getBestCmap())
    drawn = {int(cp, 16) for cp in re.findall(r'content:"\\([0-9a-f]+)"', css)} | stylesheet_codepoints()
    no_glyph = sorted(drawn - shipped)

    failed = False
    for t, p in sorted(missing.items()):
        print(f"icon class .{t} (first seen in {p}) is not in css/fa-subset.css")
        failed = True
    for cp in no_glyph:
        print(f"U+{cp:04X} is drawn by the subset CSS or _sass but is in none of fonts/*-subset.woff2")
        failed = True
    if failed:
        sys.exit("run scripts/build_icon_subset.py and commit its output (CSS and fonts together)")
    print(f"ok: {len(used)} icon classes used, all defined; {len(drawn)} glyphs all present in the subset fonts")


if __name__ == "__main__":
    main()
