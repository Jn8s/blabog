"""The two designs: theme.js runs before the page is drawn and works under the strict script policy."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()


def test_theme_script_comes_before_the_styles():
    assert -1 < HTML.index('src="/theme.js"') < HTML.index("<style>") < HTML.index('href="/bog.css"')


def test_no_inline_scripts():
    # script-src 'self' blocks them, so an inline script would silently do nothing
    for attrs in re.findall(r"<script([^>]*)>", HTML):
        assert "src=" in attrs or 'type="application/json"' in attrs


def test_every_font_in_the_css_is_downloaded():
    used = set(re.findall(r"/fonts/([\w-]+\.woff2)", HTML + (ROOT / "static/bog.css").read_text() + (ROOT / "soon.html").read_text()))
    assert used and used == set(re.findall(r"/files/([\w-]+\.woff2)", (ROOT / "fetch_fonts.py").read_text()))


def test_version_is_the_same_everywhere():
    v = (ROOT / "VERSION").read_text().strip()
    assert f'VERSION = "{v}"' in (ROOT / "app.py").read_text()
    assert f"Version {v}<" in HTML
    assert f"## {v} " in (ROOT / "CHANGELOG.md").read_text()
