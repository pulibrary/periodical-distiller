"""Client for fetching historical Daily Princetonian masthead pages.

The masthead (editorial staff listing) changes with roughly every new
managing board. Per the MOU governing this archive, an issue must show the
masthead as it appeared when its articles were published -- not today's.
The live page at ``/page/masthead`` links to every past board's own page
under "Previous Boards"; this client scrapes that index rather than
assuming a URL-naming formula, because the naming scheme has changed over
the site's history (e.g. "149th-masthead" vs "masthead142" vs a bare UUID
slug for one year).

Note: the site's page markup isn't documented anywhere, so board discovery
is done by pattern-matching link hrefs (not a specific container class),
and content extraction is a best-effort "strip known chrome" heuristic (see
``_extract_main_content``) rather than a fixed CSS selector. Both are
intentionally conservative/defensive; if they misbehave against the live
site, tighten/loosen the patterns rather than assuming the structure below.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from lxml import html as lxml_html

from .client import Client

logger = logging.getLogger(__name__)

DEFAULT_MASTHEAD_BASE_URL = "https://www.dailyprincetonian.com"

# Matches any /page/... href that mentions "masthead" anywhere in the slug,
# e.g. /page/masthead, /page/149th-masthead, /page/masthead142.
_MASTHEAD_HREF_RE = re.compile(r"/page/[^/\"'#?]*masthead[^/\"'#?]*", re.IGNORECASE)
_YEAR_RE = re.compile(r"(19|20)\d{2}")
_VOLUME_RE = re.compile(r"Vol\.?\s*(\d+)", re.IGNORECASE)

_NOISE_TAGS = ("script", "style", "nav", "header", "footer", "form", "noscript")
_NOISE_CLASS_KEYWORDS = (
    "nav",
    "menu",
    "sidebar",
    "widget",
    "comment",
    "social",
    "share",
    "related",
    "advertisement",
    "cookie",
    "site-header",
    "site-footer",
)


@dataclass
class MastheadBoard:
    """A single historical masthead board, as listed on /page/masthead."""

    label: str
    href: str
    anchor_date: date


@dataclass
class MastheadContent:
    """Resolved masthead content for a given publication date."""

    html: str
    board_label: str
    source_url: str


class MastheadClient(Client):
    """Fetches and resolves historical Daily Princetonian masthead pages."""

    CURRENT_PATH = "/page/masthead"

    def __init__(self, config: dict):
        super().__init__(config)
        self._board_index: list[MastheadBoard] | None = None
        self._content_cache: dict[str, str] = {}

    def fetch(self, *args: Any, **kwargs: Any) -> Any:
        """Not used directly; see masthead_for_date()."""
        raise NotImplementedError("MastheadClient uses masthead_for_date(), not fetch()")

    def fetch_board_index(self) -> list[MastheadBoard]:
        """Fetch and parse the list of historical masthead boards.

        Returns boards newest-first, including the current board. The
        result is cached after the first call for the lifetime of this
        client instance.
        """
        if self._board_index is not None:
            return self._board_index

        response = self.get(self.CURRENT_PATH)
        doc = lxml_html.fromstring(response.text)

        boards: list[MastheadBoard] = []
        seen_hrefs: set[str] = set()
        for anchor in doc.xpath("//a[@href]"):
            href = anchor.get("href")
            if not href or not _MASTHEAD_HREF_RE.search(href):
                continue
            if href in seen_hrefs:
                continue

            text = anchor.text_content().strip()
            year_match = _YEAR_RE.search(text)
            if not year_match:
                logger.warning(
                    "Skipping masthead link with no parseable year in link text %r (%s)",
                    text,
                    href,
                )
                continue

            seen_hrefs.add(href)
            boards.append(
                MastheadBoard(
                    label=text,
                    href=href,
                    anchor_date=date(int(year_match.group(0)), 1, 1),
                )
            )

        boards.sort(key=lambda b: b.anchor_date, reverse=True)

        # The current board's own page usually isn't in its "Previous
        # Boards" list (or if it is, its label is ambiguous). Anchor it one
        # year after the newest *previous* board so it resolves correctly
        # for dates published after that board took over, going forward.
        # Try to give it a more useful label than "current" by looking for
        # a "Vol. N" marker on the page itself.
        volume_match = _VOLUME_RE.search(response.text)
        current_label = f"Vol. {volume_match.group(1)}" if volume_match else "current"
        current_anchor = (
            date(boards[0].anchor_date.year + 1, 1, 1) if boards else date.today()
        )
        boards.insert(
            0,
            MastheadBoard(label=current_label, href=self.CURRENT_PATH, anchor_date=current_anchor),
        )

        self._board_index = boards
        return boards

    def _resolve_board(self, target_date: date) -> MastheadBoard:
        """Pick the newest board whose anchor date is on/before target_date."""
        boards = self.fetch_board_index()
        for board in boards:
            if board.anchor_date <= target_date:
                return board

        oldest = boards[-1]
        logger.warning(
            "No masthead board anchored before %s; falling back to the oldest known "
            "board (%s)",
            target_date,
            oldest.label,
        )
        return oldest

    def fetch_board_html(self, href: str) -> str:
        """Fetch a specific board's page and extract its main content."""
        if href in self._content_cache:
            return self._content_cache[href]

        response = self.get(href)
        content = self._extract_main_content(response.text)
        self._content_cache[href] = content
        return content

    def _extract_main_content(self, raw_html: str) -> str:
        """Best-effort extraction of the main content area of a page.

        Rather than depend on a specific (undocumented) container class,
        this strips known chrome -- nav/header/footer/script/style and any
        element whose id/class hints at navigation, sidebars, or widgets --
        and returns whatever's left of <main> (or the whole <body> if there
        is no <main>).
        """
        doc = lxml_html.fromstring(raw_html)

        body = doc.find(".//body")
        if body is None:
            body = doc

        for tag in _NOISE_TAGS:
            for element in body.xpath(f".//{tag}"):
                if element.getparent() is not None:
                    element.drop_tree()

        for element in list(body.iter()):
            if element.getparent() is None:
                continue
            classes = (element.get("class") or "").lower()
            element_id = (element.get("id") or "").lower()
            if any(kw in classes or kw in element_id for kw in _NOISE_CLASS_KEYWORDS):
                if element.getparent() is not None:
                    element.drop_tree()

        main = body.find(".//main")
        target = main if main is not None else body

        return str(lxml_html.tostring(target, encoding="unicode")).strip()

    def masthead_for_date(self, target_date: date) -> MastheadContent:
        """Resolve and fetch the masthead content for a given date."""
        board = self._resolve_board(target_date)
        html = self.fetch_board_html(board.href)
        source_url = self.base_url.rstrip("/") + board.href
        return MastheadContent(html=html, board_label=board.label, source_url=source_url)
