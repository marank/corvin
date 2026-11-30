from django.template import Context, Template
from django.utils.safestring import mark_safe


def render(source: str, **context: object) -> str:
    return Template(source).render(Context(context))


def test_paragraphize_wraps_each_typed_line():
    text = "Erste Zeile\r\n\n  Zweite Zeile  \nDritte"
    assert render("{{ text|paragraphize }}", text=text) == (
        "<p>Erste Zeile</p><p>Zweite Zeile</p><p>Dritte</p>"
    )


def test_paragraphize_escapes_plain_text_but_keeps_markup_of_safe_text():
    assert render("{{ text|paragraphize }}", text="a < b") == "<p>a &lt; b</p>"
    assert render("{{ text|paragraphize }}", text=mark_safe("<b>fett</b>")) == "<p><b>fett</b></p>"
    assert render(
        "{% autoescape off %}{{ text|paragraphize }}{% endautoescape %}", text="<i>x</i>"
    ) == ("<p><i>x</i></p>")


def test_paragraphize_of_nothing_is_empty():
    assert render("{{ missing|paragraphize }}") == ""
