"""Jinja2 filters for HTML template rendering.

These filters are used in article.html.j2 to format CEO3 article data.
"""

from datetime import datetime
from urllib.parse import urlparse

from .html_fragment import parse_fragment, serialize_fragment


def format_date(date_string: str) -> str:
    """Format a CEO3 datetime string as a human-readable date.

    Args:
        date_string: Date string in format "YYYY-MM-DD HH:MM:SS"

    Returns:
        Formatted date string like "January 29, 2026"

    Examples:
        >>> format_date("2026-01-29 06:51:50")
        'January 29, 2026'
    """
    if not date_string:
        return ""
    try:
        dt = datetime.strptime(date_string, "%Y-%m-%d %H:%M:%S")
        return dt.strftime("%B %d, %Y").replace(" 0", " ")
    except ValueError:
        return date_string


def format_authors(authors: list) -> str:
    """Format a list of CEO3 author objects as a comma-separated string.

    Args:
        authors: List of author dicts/objects with 'name' attribute

    Returns:
        Comma-separated author names

    Examples:
        >>> format_authors([{"name": "John"}, {"name": "Jane"}])
        'John, Jane'
    """
    if not authors:
        return ""
    names = []
    for author in authors:
        if isinstance(author, dict):
            name = author.get("name", "")
        else:
            name = getattr(author, "name", "")
        if name:
            names.append(name)
    return ", ".join(names)


def parse_tags(tags: list) -> list[str]:
    """Extract tag names from a list of CEO3 tag objects.

    Args:
        tags: List of tag dicts/objects with 'name' attribute

    Returns:
        List of tag name strings

    Examples:
        >>> parse_tags([{"name": "news"}, {"name": "top"}])
        ['news', 'top']
    """
    if not tags:
        return []
    names = []
    for tag in tags:
        if isinstance(tag, dict):
            name = tag.get("name", "")
        else:
            name = getattr(tag, "name", "")
        if name:
            names.append(name)
    return names


def parse_media_caption(content: str) -> dict:
    """Parse dominant media content to extract caption and credit.

    CEO3 dominant media content uses h5 for caption and h6 for credit:
    <h5>Caption text</h5><h6>Credit / Source</h6>

    Args:
        content: HTML content from dominantMedia.content field

    Returns:
        Dict with 'caption' and 'credit' keys (may be empty strings)

    Examples:
        >>> parse_media_caption('<h5>A photo.</h5><h6>John Doe / Daily Prince</h6>')
        {'caption': 'A photo.', 'credit': 'John Doe / Daily Prince'}
    """
    result = {"caption": "", "credit": ""}
    if not content:
        return result

    container = parse_fragment(content)

    caption_el = container.find(".//h5")
    if caption_el is not None:
        result["caption"] = caption_el.text_content().strip()

    credit_el = container.find(".//h6")
    if credit_el is not None:
        result["credit"] = credit_el.text_content().strip()

    return result


def clean_content(html: str) -> str:
    """Sanitize HTML content by removing scripts and interactive embeds.

    Removes:
    - <script> tags and their content
    - <iframe> tags
    - <noscript> tags and their content

    This filter does NOT replace Flourish embeds - that's handled separately
    by the HTMLTransformer which replaces them with local chart images.

    Args:
        html: Raw HTML content from CEO3

    Returns:
        Sanitized HTML safe for static rendering

    Examples:
        >>> clean_content('<p>Hello</p><script>alert("x")</script>')
        '<p>Hello</p>'
    """
    if not html:
        return ""

    container = parse_fragment(html)

    for element in container.xpath(".//script | .//iframe | .//noscript"):
        element.drop_tree()

    return serialize_fragment(container).strip()


def extract_footnotes(
    html: str,
    internal_netlocs: frozenset[str] = frozenset(
        {"dailyprincetonian.com", "www.dailyprincetonian.com"}
    ),
    start: int = 1,
) -> tuple[str, list[str]]:
    """Convert external hyperlinks into inline footnote markers.

    Links whose host is NOT one of ``internal_netlocs`` are unwrapped (their
    inner text/markup is kept in place) and followed by a literal ``[n]``
    marker; the link's href is collected into an ordered list of footnote
    URLs. Links with no netloc (relative/anchor links) and links to
    ``internal_netlocs`` are left untouched.

    Args:
        html: HTML fragment to scan for links
        internal_netlocs: Hostnames that should NOT be converted to footnotes
        start: The first footnote number to use (for continuing numbering
            across multiple pieces of content, e.g. abstract then body)

    Returns:
        Tuple of (rewritten HTML, list of footnote URLs in order). The URL
        at list index 0 corresponds to marker "[start]".

    Examples:
        >>> extract_footnotes('<p>See <a href="https://example.com/x">this</a>.</p>')
        ('<p>See this[1].</p>', ['https://example.com/x'])
    """
    if not html:
        return "", []

    container = parse_fragment(html)
    footnotes: list[str] = []
    counter = start

    for anchor in container.xpath(".//a[@href]"):
        href = anchor.get("href")
        netloc = urlparse(href).netloc
        if not netloc or netloc.lower() in internal_netlocs:
            continue

        footnotes.append(href)
        marker = f"[{counter}]"
        counter += 1

        # Insert the marker text right after the anchor, then unwrap the
        # anchor so its own text/child markup stays in place inline.
        anchor.tail = marker + (anchor.tail or "")
        anchor.drop_tag()

    if not footnotes:
        return html, []

    return serialize_fragment(container).strip(), footnotes


# Registry of all filters for easy registration with Jinja2
FILTERS = {
    "format_date": format_date,
    "format_authors": format_authors,
    "parse_tags": parse_tags,
    "parse_media_caption": parse_media_caption,
    "clean_content": clean_content,
}
