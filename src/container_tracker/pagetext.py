"""What a reader would see on an HTML page."""

from selectolax.lexbor import LexborHTMLParser


def visible_text(page: str) -> str:
    """The page's words, without scripts, styles and templates, with single spaces."""
    tree = LexborHTMLParser(page)
    for hidden in tree.css("script, style, template"):
        hidden.decompose()
    return " ".join(tree.body.text(separator=" ").split()) if tree.body else ""
