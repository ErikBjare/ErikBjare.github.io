#!/usr/bin/env -S uv run --script
# /// script
# dependencies = ["fonttools", "brotli"]
# ///
"""Self-host a Font Awesome subset holding only the icons this site uses.

    python3 scripts/build_icon_subset.py    # rescan templates, rewrite css/fa-subset.css + fonts/fa-*-subset.woff2 (needs fonttools, brotli)

Before: every page loaded Font Awesome 6.1.1 all.min.css (render-blocking, third-party origin) plus the full
solid/brands webfonts, about 255-272 KB over the wire, for 26 icons. The subset CSS is a small same-origin
stylesheet and the fonts shrink to a few KB. Re-run after adding a new `fa-*` icon to a
template; tests/test_icon_subset.py fails the build when the built site uses an icon the subset lacks.

Upstream files are fetched from cdnjs at a pinned version and checked against their sha256.
Licence: Font Awesome Free (Icons CC BY 4.0, Fonts SIL OFL 1.1, Code MIT); the banner is kept in the CSS.
"""
from __future__ import annotations

import hashlib
import io
import re
import sys
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
CDN = "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.1.1/"
UPSTREAM = {
    "css/all.min.css": "0df5a33710e433de1f5415b1d47e4130ca7466aee5b81955f1045c4844bbb3ed",
    "webfonts/fa-solid-900.ttf": "03f2986c0824c68bdaf1e16947352f5fe417d03741806097fa9ea7131fe3a019",
    "webfonts/fa-brands-400.ttf": "e523f49c12b13a176014af1a46ae5a0545b136bf56d496426aa881026d0c318a",
    "webfonts/fa-regular-400.ttf": "4e96a7e098e36fd493194c64e973ba5237da65760c7b746217e63c830326a9ac",
}
FONTS = {"fa-solid-900": "fa-solid-900", "fa-brands-400": "fa-brands-400", "fa-regular-400": "fa-regular-400"}
OUT_CSS = ROOT / "css" / "fa-subset.css"
OUT_FONTS = ROOT / "fonts"
# Icon class names can come from any source file Jekyll renders (templates, Markdown pages anywhere, _data,
# _config.yml), so scan every tracked text source except build output, the generated subset and this tooling.
SCAN_SUFFIXES = {".html", ".pug", ".md", ".yml", ".yaml", ".json", ".xml", ".js", ".liquid"}
SKIP_DIRS = ("_site/", "node_modules/", "vendor/", ".git/", "scripts/", "tests/", "css/fa-subset.css")
ICON_RULE = re.compile(r'^(\.fa-[a-z0-9-]+:(?:before|after))(,\.fa-[a-z0-9-]+:(?:before|after))*$')


def fetch(path: str) -> bytes:
    data = urllib.request.urlopen(CDN + path, timeout=60).read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != UPSTREAM[path]:
        sys.exit(f"sha256 mismatch for {path}: {digest}")
    return data


def used_tokens() -> set[str]:
    tokens: set[str] = set()
    for f in sorted(ROOT.rglob("*")):
        rel = f.relative_to(ROOT).as_posix()
        if f.suffix in SCAN_SUFFIXES and f.is_file() and not rel.startswith(SKIP_DIRS):
            tokens |= set(re.findall(r"(?<![a-z0-9-])fa-[a-z0-9]+(?:-[a-z0-9]+)*", f.read_text(errors="replace")))
    return tokens


def top_level_rules(css: str):
    """Yield (prelude, body) for each top-level block; nested blocks (@media, @keyframes) stay inside body."""
    i = depth = 0
    start = 0
    while i < len(css):
        c = css[i]
        if c == "/" and css.startswith("/*", i):
            i = css.index("*/", i) + 2
            if depth == 0:
                start = i
            continue
        if c == "{":
            if depth == 0:
                brace = i
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                yield css[start:brace].strip(), css[brace + 1:i]
                start = i + 1
        i += 1


def stylesheet_codepoints() -> set[int]:
    """Codepoints the site's own Sass draws with a Font Awesome family, e.g. the mailto link icon
    (_sass/_link-icons.scss: font-family 'Font Awesome 5 Free'; content "\\2709")."""
    cps: set[int] = set()
    for f in ROOT.glob("_sass/**/*.scss"):
        for block in re.findall(r"\{[^{}]*\}", f.read_text(errors="replace")):
            if "Font Awesome" in block:
                cps |= {int(cp, 16) for cp in re.findall(r"content:\s*[\"']\\([0-9a-fA-F]{4,5})[\"']", block)}
    return cps


def main() -> None:
    css = fetch("css/all.min.css").decode()
    banner = css[: css.index("*/") + 2]
    tokens = used_tokens()
    out, codepoints, kept = [], stylesheet_codepoints(), set()
    print("codepoints from _sass:", ", ".join(f"U+{cp:04X}" for cp in sorted(codepoints)) or "none")
    for prelude, body in top_level_rules(css):
        if prelude == "@font-face":
            m = re.search(r"url\(\.\./webfonts/(fa-[a-z]+-\d+)\.woff2\)", body)
            if not m or m.group(1) not in FONTS or "FontAwesome" in body or "v4compat" in body:
                continue  # drop the v4 shim faces: no template uses the v4 "FontAwesome" family
            body = re.sub(r"src:[^;}]+", f'src:url(/fonts/{m.group(1)}-subset.woff2) format("woff2")', body)
            out.append(f"{prelude}{{{body}}}")
            continue
        if ICON_RULE.match(prelude):
            sels = [s for s in prelude.split(",") if s.split(":")[0][1:] in tokens]
            if not sels:
                continue
            kept |= {s.split(":")[0][1:] for s in sels}
            for cp in re.findall(r'content:"\\([0-9a-f]+)"', body):
                codepoints.add(int(cp, 16))
            out.append(f"{','.join(sels)}{{{body}}}")
            continue
        out.append(f"{prelude}{{{body}}}")
    OUT_CSS.write_text(banner + "\n/* Subset for erik.bjareholt.com: generated by scripts/build_icon_subset.py, do not edit. */\n"
                       + "".join(out) + "\n")
    OUT_FONTS.mkdir(parents=True, exist_ok=True)
    for name in FONTS:
        # Subset from the .ttf: the 6.1.1 woff2 files carry bytes after the brotli stream that fontTools rejects.
        font = TTFont(io.BytesIO(fetch(f"webfonts/{name}.ttf")))
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = []
        opts.name_IDs = ["*"]  # keep the licence/copyright name records
        opts.notdef_outline = True
        sub = subset.Subsetter(opts)
        have = set(font.getBestCmap())
        sub.populate(unicodes=sorted(codepoints & have) or [0x20])
        sub.subset(font)
        font.flavor = "woff2"
        font.recalcTimestamp = False  # keep upstream head.modified so re-runs are byte-identical
        font.save(OUT_FONTS / f"{name}-subset.woff2")
    unknown = sorted(t for t in tokens - kept if f".{t}" not in "".join(out))
    print(f"{len(kept)} icons, {len(codepoints)} glyphs; {OUT_CSS.relative_to(ROOT)} {OUT_CSS.stat().st_size} B")
    for name in FONTS:
        p = OUT_FONTS / f"{name}-subset.woff2"
        print(f"{p.relative_to(ROOT)} {p.stat().st_size} B")
    if unknown:
        print("not Font Awesome classes (ignored):", " ".join(unknown))


if __name__ == "__main__":
    main()
