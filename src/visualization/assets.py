"""Plain language:
    Bundle the browser controls and styles into a portable page.

Technical role:
    Resolve named template slots once from package-relative assets and caller-supplied
    strings.
"""

from pathlib import Path
import re


_ROOT = Path(__file__).resolve().parent
_SLOT = re.compile(r"\{\{([a-z_]+(?:\.(?:css|js))?)\}\}")
_SOURCE_NOTE = re.compile(r"/\* Plain language: [^\n]+\n \* Technical role: [^\n]+ \*/\n")
_PAGE_NOTE = re.compile(r"<!-- Plain language: [^\n]+\n     Technical role: [^\n]+ -->\n")


def render_page(page: str, **values: str) -> str:
    """Fill trusted template slots once. Embedded JSON is never parsed as a template."""
    folder = _ROOT / page
    template = (folder / "template.html").read_text(encoding="utf-8")

    def fill(match: re.Match[str]) -> str:
        name = match[1]
        if name.endswith((".css", ".js")):
            source = (folder / name).read_text(encoding="utf-8")
            # File introductions belong to the checkout, outside the historical HTML format.
            return _SOURCE_NOTE.sub("", source, count=1)
        return values[name]

    return _SLOT.sub(fill, _PAGE_NOTE.sub("", template, count=1))
