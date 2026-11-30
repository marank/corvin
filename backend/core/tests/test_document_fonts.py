import subprocess
from pathlib import Path

import pytest
from rest_framework.test import APIClient

from core.services import fonts
from core.services.fonts import font_face_css, font_key, installed_fonts, match_font
from core.services.pdf import render_document_html

FACES = {
    # (family, fontconfig weight, slant) → fc-match output
    ("Sans", 80, 0): "/f/Sans-Regular.ttf\t80\t0\tTrueType",
    ("Sans", 80, 100): "/f/Sans-Italic.ttf\t80\t100\tTrueType",
    ("Sans", 200, 0): "/f/Sans-Bold.otf\t200\t0\tCFF",
    # no italic of its own: fontconfig slants the upright face
    ("Sans", 200, 100): "/f/Sans-Bold.otf\t200\t110\tCFF",
    # no bold of its own for black: fontconfig emboldens the regular face
    ("Sans", 210, 0): "/f/Sans-Regular.ttf\t80\t0\tTrueType",
    ("Sans", 210, 100): "/f/Sans-Italic.ttf\t80\t100\tTrueType",
    # a format browsers can't load
    ("Sans", 50, 0): "/f/Sans-Light.pfb\t50\t0\tType 1",
}


def fake_fontconfig(tool, *args):
    if tool == "fc-list":
        return "/f/Sans-Regular.ttf\n/f/Sans-Bold.otf\n/f/Sans-Light.pfb\n"
    family, weight, slant = (part.split("=")[-1] for part in args[-1].split(":"))
    return FACES.get((family, int(weight), int(slant)), "")


@pytest.fixture(autouse=True)
def fresh_caches():
    match_font.cache_clear()
    installed_fonts.cache_clear()
    yield
    match_font.cache_clear()
    installed_fonts.cache_clear()


@pytest.fixture
def fontconfig(monkeypatch):
    monkeypatch.setattr(fonts, "_fontconfig", fake_fontconfig)


def rule(file, weight, style, fmt="truetype", family="Sans"):
    url = f"/api/v1/document-fonts/{font_key(file)}"
    return (
        f'@font-face {{ font-family: "{family}"; src: url("{url}") format("{fmt}"); '
        f"font-weight: {weight}; font-style: {style}; }}"
    )


def test_rules_mirror_the_faces_fontconfig_picks(fontconfig):
    css = font_face_css(["Sans", " Sans ", ""]).splitlines()
    assert css == [
        rule("/f/Sans-Regular.ttf", 400, "normal"),
        rule("/f/Sans-Italic.ttf", 400, "italic"),
        rule("/f/Sans-Bold.otf", 700, "normal", "opentype"),
    ]


def test_family_names_are_escaped(monkeypatch):
    calls = []

    def capture(tool, *args):
        calls.append(args[-1])
        return "/f/X.ttf\t80\t0\tTrueType" if ":weight=80:slant=0" in args[-1] else ""

    monkeypatch.setattr(fonts, "_fontconfig", capture)
    css = font_face_css(['A-B:C"</style>'])
    assert calls[0] == 'A\\-B\\:C"</style>:weight=0:slant=0'
    assert 'font-family: "A-B:C\\"\\3c /style>"' in css
    assert "</style>" not in css


def test_without_fontconfig_there_are_no_rules(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda tool: None)
    assert font_face_css(["Sans"]) == ""
    assert installed_fonts() == {}


def test_fontconfig_errors_and_odd_output_give_no_face(monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("fc-match", 5)

    monkeypatch.setattr("shutil.which", lambda tool: "/usr/bin/" + tool)
    monkeypatch.setattr("subprocess.run", fail)
    assert match_font("Sans", 80, False) is None

    monkeypatch.setattr(fonts, "_fontconfig", lambda *args: "/f/V.ttf\t[0 210]\t0\tTrueType")
    match_font.cache_clear()
    assert match_font("Sans", 80, False) is None  # variable font


def test_fontconfig_is_called_with_a_fixed_tool(monkeypatch):
    seen = {}

    def run(command, **kwargs):
        seen["command"] = command
        return subprocess.CompletedProcess(command, 0, stdout="/f/A.ttf\t80\t0\tTrueType")

    monkeypatch.setattr("shutil.which", lambda tool: "/usr/bin/" + tool)
    monkeypatch.setattr("subprocess.run", run)
    face = match_font("Sans", 80, False)
    assert face == fonts.FontFace("/f/A.ttf", 80.0, 0, "TrueType")
    assert seen["command"][0] == "/usr/bin/fc-match"


def test_only_loadable_files_are_served(fontconfig):
    assert installed_fonts() == {
        font_key("/f/Sans-Regular.ttf"): Path("/f/Sans-Regular.ttf"),
        font_key("/f/Sans-Bold.otf"): Path("/f/Sans-Bold.otf"),
    }


@pytest.mark.django_db
def test_font_view_serves_known_files_only(user, tmp_path, monkeypatch):
    font = tmp_path / "Sans-Regular.ttf"
    font.write_bytes(b"\x00\x01\x00\x00font")
    monkeypatch.setattr(fonts, "_fontconfig", lambda *args: f"{font}\n")
    client = APIClient()

    assert client.get(f"/api/v1/document-fonts/{font_key(str(font))}").status_code in (401, 403)

    client.force_authenticate(user)
    response = client.get(f"/api/v1/document-fonts/{font_key(str(font))}")
    assert response.status_code == 200
    assert response["Content-Type"] == "font/ttf"
    assert response.getvalue() == font.read_bytes()
    assert client.get("/api/v1/document-fonts/unknown").status_code == 404


@pytest.mark.django_db
def test_html_previews_get_the_fonts_pdfs_do_not(user, invoice_template, fontconfig):
    invoice_template.primary_font = "Sans"
    invoice_template.save()
    face = rule("/f/Sans-Regular.ttf", 400, "normal")

    assert face in render_document_html(invoice_template, {}, user, web_fonts=True)
    assert "@font-face" not in render_document_html(invoice_template, {}, user)

    client = APIClient()
    client.force_authenticate(user)
    preview = client.get(f"/api/v1/document-templates/{invoice_template.id}/preview/")
    assert face in preview.content.decode()
