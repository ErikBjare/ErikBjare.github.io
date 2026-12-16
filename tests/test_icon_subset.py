#!/usr/bin/env python3
"""Fail when the built site uses a Font Awesome class that the self-hosted subset does not define.

    python3 tests/test_icon_subset.py [_site]

Fix a failure by re-running scripts/build_icon_subset.py (it rescans the templates) and committing its output.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Classes in templates that are not Font Awesome icons. fa-copyright-mark (footer) has never existed in FA,
# so it renders nothing today with the CDN kit too; use fa-copyright if the footer should show the icon.
NOT_FA = {"fa-copyright-mark"}
site = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site")
css = (ROOT / "css" / "fa-subset.css").read_text()
defined = set(re.findall(r"\.(fa-[a-z0-9-]+)", css))
used: dict[str, str] = {}
pages = list(site.rglob("*.html"))
assert pages, f"no built pages under {site}"
for page in pages:
    for cls in re.findall(r'class="([^"]*)"', page.read_text(errors="replace")):
        if re.search(r"(?:^|\s)fa[bsr]?(?:\s|$)|(?:^|\s)fa-(?:solid|brands|regular)(?:\s|$)", cls):
            for tok in re.findall(r"(?:^|(?<=\s))fa-[a-z0-9-]+", cls):
                used.setdefault(tok, str(page.relative_to(site)))
missing = {t: p for t, p in used.items() if t not in defined and t not in NOT_FA}
for font in ("fa-solid-900", "fa-brands-400", "fa-regular-400"):
    assert f"/fonts/{font}-subset.woff2" in css, f"{font} @font-face missing from fa-subset.css"
    assert (ROOT / "fonts" / f"{font}-subset.woff2").is_file(), f"{font}-subset.woff2 missing"
if missing:
    for t, p in sorted(missing.items()):
        print(f"icon class .{t} (first seen in {p}) is not in css/fa-subset.css")
    sys.exit("run scripts/build_icon_subset.py and commit its output")
print(f"ok: {len(used)} icon classes used, all defined in the subset")
