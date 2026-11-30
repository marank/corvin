"""The template's fonts for HTML previews.

The PDF takes its fonts from fontconfig on the server. HTML previews get @font-face rules
for the files fontconfig picks there, served through the API, so the browser shows the
same fonts (also the substitute for a name the server does not have, e.g. Helvetica).
"""

import hashlib
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.urls import reverse

# CSS font-weight → fontconfig weight (FcWeightFromOpenType at the CSS steps).
FC_WEIGHTS = {100: 0, 200: 40, 300: 50, 400: 80, 500: 100, 600: 180, 700: 200, 800: 205, 900: 210}
FC_MEDIUM = 100
FC_BOLD = 200
FC_ITALIC = 100

# fontconfig's fontformat → CSS format(); other formats (Type 1, bitmaps) browsers can't load.
CSS_FORMATS = {"TrueType": "truetype", "CFF": "opentype"}
CONTENT_TYPES = {".ttf": "font/ttf", ".otf": "font/otf"}


@dataclass(frozen=True)
class FontFace:
    path: str
    weight: float  # fontconfig units
    slant: int
    format: str


def font_key(path: str) -> str:
    """The id a font file is served under; no paths in URLs."""
    return hashlib.sha256(path.encode()).hexdigest()[:24]


def _fontconfig(tool: str, *args: str) -> str | None:
    executable = shutil.which(tool)
    if executable is None:  # e.g. native development on Windows
        return None
    try:
        result = subprocess.run(  # noqa: S603  # fixed tool, arguments as a list
            [executable, *args], capture_output=True, text=True, timeout=5, check=True
        )
    except OSError, subprocess.SubprocessError:
        return None
    return result.stdout


def _pattern(family: str, fc_weight: int, italic: bool) -> str:
    escaped = re.sub(r"([\\\-:,])", r"\\\1", family)
    return f"{escaped}:weight={fc_weight}:slant={FC_ITALIC if italic else 0}"


@lru_cache(maxsize=1024)
def match_font(family: str, fc_weight: int, italic: bool) -> FontFace | None:
    """The face fontconfig, and so the PDF, uses for this family, weight and style."""
    output = _fontconfig(
        "fc-match",
        "-f",
        "%{file}\t%{weight}\t%{slant}\t%{fontformat}",
        _pattern(family, fc_weight, italic),
    )
    parts = (output or "").split("\t")
    if len(parts) != 4:
        return None
    path, weight, slant, fmt = parts
    try:  # a variable font's weight is a range: not served
        return FontFace(path, float(weight), int(float(slant)), fmt)
    except ValueError:
        return None


@lru_cache(maxsize=1)
def installed_fonts() -> dict[str, Path]:
    """Every font file fontconfig knows that a browser can load, by font_key."""
    output = _fontconfig("fc-list", "-f", "%{file}\n") or ""
    paths = {Path(line) for line in output.splitlines() if line}
    return {font_key(str(path)): path for path in paths if path.suffix.lower() in CONTENT_TYPES}


def _css_string(value: str) -> str:
    """A CSS string literal that can't end the string or the <style> element."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", value)
    escaped = cleaned.replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")
    return f'"{escaped}"'


def _face_rule(family: str, face: FontFace, css_weight: int, italic: bool) -> str:
    url = reverse("document-font", args=[font_key(face.path)])
    return (
        f"@font-face {{ font-family: {_css_string(family)}; "
        f'src: url("{url}") format("{CSS_FORMATS[face.format]}"); '
        f"font-weight: {css_weight}; font-style: {'italic' if italic else 'normal'}; }}"
    )


def _own_face(family: str, fc_weight: int, italic: bool) -> FontFace | None:
    """The face to serve, or None where the browser should synthesize it like fontconfig.

    A family without an italic or bold of its own gets the upright or lighter face, which
    fontconfig slants or emboldens; without a rule for it the browser does the same.
    """
    face = match_font(family, fc_weight, italic)
    if face is None or face.format not in CSS_FORMATS:
        return None
    upright = match_font(family, fc_weight, False) if italic else None
    if upright is not None and face.path == upright.path:
        return None
    if fc_weight >= FC_BOLD and face.weight <= FC_MEDIUM:
        return None
    return face


def _family_rules(family: str) -> list[str]:
    return [
        _face_rule(family, face, css_weight, italic)
        for css_weight, fc_weight in FC_WEIGHTS.items()
        for italic in (False, True)
        if (face := _own_face(family, fc_weight, italic)) is not None
    ]


def font_face_css(families: Iterable[str]) -> str:
    """@font-face rules for the given font names, as the PDF renders them."""
    names = dict.fromkeys(name.strip() for name in families if name.strip())
    return "\n".join(rule for name in names for rule in _family_rules(name))
