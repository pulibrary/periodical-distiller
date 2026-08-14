"""Shared helpers for parsing and serializing HTML fragments with lxml.

HTML fragments from CEO3 (e.g. article content) may contain multiple
sibling top-level nodes and leading text, which lxml can't parse on its
own. These helpers wrap a fragment in a throwaway ``<div>`` container for
parsing, and reassemble a container's children (preserving leading text and
each child's tail text) back into a bare fragment string.
"""

from lxml import html as lxml_html
from lxml.html import HtmlElement


def parse_fragment(html: str) -> HtmlElement:
    """Parse an HTML fragment into a wrapper ``<div>`` element."""
    return lxml_html.fromstring(f"<div>{html}</div>")


def serialize_fragment(container: HtmlElement) -> str:
    """Serialize a wrapper container's children back to a fragment string."""
    parts = [container.text or ""]
    for child in container:
        parts.append(lxml_html.tostring(child, encoding="unicode"))
    return "".join(parts)


def replace_or_remove(old: HtmlElement, new: HtmlElement | None) -> None:
    """Replace `old` with `new` in the tree, or remove `old` if `new` is None.

    Preserves `old`'s tail text either way, by attaching it to the
    replacement (or, when removing, to the previous sibling's tail / the
    parent's leading text if `old` was the first child).
    """
    parent = old.getparent()
    if new is not None:
        new.tail = old.tail
        parent.replace(old, new)
        return

    prev = old.getprevious()
    if prev is not None:
        prev.tail = (prev.tail or "") + (old.tail or "")
    else:
        parent.text = (parent.text or "") + (old.tail or "")
    parent.remove(old)
