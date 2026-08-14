"""Tests for the MastheadClient class.

These use hand-built fixture HTML modeled on dailyprincetonian.com's known
structure (fetched via web research, not a captured live snapshot -- the
site's exact markup isn't documented). MastheadClient.get() is mocked
directly rather than the underlying httpx client, since these tests care
about parsing/resolution logic, not the base Client's retry/HTTP plumbing
(that's already covered by test_client.py).
"""

from datetime import date
from unittest.mock import MagicMock

import pytest

from periodical_distiller.clients.masthead_client import (
    DEFAULT_MASTHEAD_BASE_URL,
    MastheadClient,
    MastheadContent,
)

CURRENT_INDEX_HTML = """
<html><head><title>The Daily Princetonian Vol. 150</title></head>
<body>
<nav class="site-nav"><a href="/section/news">News</a></nav>
<header class="site-header">masthead</header>
<h1>150TH MANAGING BOARD</h1>
<strong>Editor-in-Chief</strong>
Jane Doe '27
<div class="previous-boards">
Previous Boards:
<a href="/page/149th-masthead">2025</a>
<a href="/page/148th-masthead">2024</a>
<a href="/page/masthead142">2018&#8211;19</a>
<a href="/2b3ebb45-13a6-45ec-8a5e-64ab3e0747a1">2020</a>
</div>
<footer class="site-footer">copyright</footer>
</body></html>
"""

BOARD_PAGE_HTML = """
<html><head><title>149th Masthead</title></head>
<body>
<nav class="site-nav"><a href="/">Home</a></nav>
<header class="site-header">chrome</header>
<main>
<h1>149th Masthead</h1>
<strong>Editor-in-Chief</strong>
Miriam Waldvogel '26
<strong>Business Manager</strong>
Jessica Funk '26
</main>
<div class="comments-widget">Comments (0)</div>
<footer class="site-footer">copyright</footer>
</body></html>
"""


def _mock_response(text: str):
    response = MagicMock()
    response.is_success = True
    response.text = text
    return response


@pytest.fixture
def masthead_config():
    return {"base_url": DEFAULT_MASTHEAD_BASE_URL}


class TestFetchBoardIndex:
    """Tests for MastheadClient.fetch_board_index()."""

    def test_parses_previous_board_links(self, masthead_config, monkeypatch):
        """Extracts (label, href) for every masthead-pattern link."""
        client = MastheadClient(masthead_config)
        monkeypatch.setattr(client, "get", lambda path, **kw: _mock_response(CURRENT_INDEX_HTML))

        boards = client.fetch_board_index()
        hrefs = {b.href for b in boards}

        assert "/page/149th-masthead" in hrefs
        assert "/page/148th-masthead" in hrefs
        assert "/page/masthead142" in hrefs

    def test_skips_link_with_no_parseable_year(self, masthead_config, monkeypatch):
        """The bare-UUID board link (no year in its text) is skipped."""
        client = MastheadClient(masthead_config)
        monkeypatch.setattr(client, "get", lambda path, **kw: _mock_response(CURRENT_INDEX_HTML))

        boards = client.fetch_board_index()
        hrefs = {b.href for b in boards}

        assert "/2b3ebb45-13a6-45ec-8a5e-64ab3e0747a1" not in hrefs

    def test_includes_current_board_with_volume_label(self, masthead_config, monkeypatch):
        """The current board is included, labeled from the page's 'Vol. N' marker."""
        client = MastheadClient(masthead_config)
        monkeypatch.setattr(client, "get", lambda path, **kw: _mock_response(CURRENT_INDEX_HTML))

        boards = client.fetch_board_index()

        assert boards[0].label == "Vol. 150"
        assert boards[0].href == MastheadClient.CURRENT_PATH

    def test_boards_sorted_newest_first(self, masthead_config, monkeypatch):
        """Boards are ordered by anchor_date, newest first, current on top."""
        client = MastheadClient(masthead_config)
        monkeypatch.setattr(client, "get", lambda path, **kw: _mock_response(CURRENT_INDEX_HTML))

        boards = client.fetch_board_index()
        anchor_dates = [b.anchor_date for b in boards]

        assert anchor_dates == sorted(anchor_dates, reverse=True)

    def test_caches_after_first_call(self, masthead_config, monkeypatch):
        """A second call doesn't re-fetch the index page."""
        client = MastheadClient(masthead_config)
        call_count = 0

        def _counting_get(path, **kw):
            nonlocal call_count
            call_count += 1
            return _mock_response(CURRENT_INDEX_HTML)

        monkeypatch.setattr(client, "get", _counting_get)

        client.fetch_board_index()
        client.fetch_board_index()

        assert call_count == 1


class TestResolveBoardForDate:
    """Tests for date -> board resolution via masthead_for_date()."""

    def test_resolves_2025_dated_article_to_149th_board(self, masthead_config, monkeypatch):
        """A date in 2025 resolves to the 149th-masthead board."""
        client = MastheadClient(masthead_config)

        def _fake_get(path, **kw):
            if path == "/page/masthead":
                return _mock_response(CURRENT_INDEX_HTML)
            return _mock_response(BOARD_PAGE_HTML)

        monkeypatch.setattr(client, "get", _fake_get)

        result = client.masthead_for_date(date(2025, 6, 1))

        assert result.board_label == "2025"
        assert result.source_url == f"{DEFAULT_MASTHEAD_BASE_URL}/page/149th-masthead"

    def test_resolves_current_year_article_to_current_board(self, masthead_config, monkeypatch):
        """A date after the newest known previous board resolves to 'current'."""
        client = MastheadClient(masthead_config)
        monkeypatch.setattr(client, "get", lambda path, **kw: _mock_response(CURRENT_INDEX_HTML))

        result = client.masthead_for_date(date(2026, 3, 1))

        assert result.board_label == "Vol. 150"

    def test_date_before_earliest_board_falls_back_to_oldest(self, masthead_config, monkeypatch):
        """A date older than any known board falls back to the oldest board."""
        client = MastheadClient(masthead_config)
        monkeypatch.setattr(client, "get", lambda path, **kw: _mock_response(CURRENT_INDEX_HTML))

        result = client.masthead_for_date(date(1999, 1, 1))

        assert result.board_label == "2018–19"


class TestExtractMainContent:
    """Tests for MastheadClient._extract_main_content()."""

    def test_strips_nav_header_footer(self, masthead_config, monkeypatch):
        """Navigation, header, and footer chrome are removed."""
        client = MastheadClient(masthead_config)

        content = client._extract_main_content(BOARD_PAGE_HTML)

        assert "site-nav" not in content
        assert "chrome" not in content
        assert "copyright" not in content

    def test_strips_noise_class_elements(self, masthead_config):
        """Elements matching noise keywords (e.g. comments widgets) are removed."""
        client = MastheadClient(masthead_config)

        content = client._extract_main_content(BOARD_PAGE_HTML)

        assert "Comments (0)" not in content

    def test_preserves_staff_listing_content(self, masthead_config):
        """The actual staff listing text survives extraction."""
        client = MastheadClient(masthead_config)

        content = client._extract_main_content(BOARD_PAGE_HTML)

        assert "Miriam Waldvogel" in content
        assert "Editor-in-Chief" in content


class TestMastheadForDate:
    """End-to-end tests for masthead_for_date()."""

    def test_returns_masthead_content(self, masthead_config, monkeypatch):
        """masthead_for_date() returns a populated MastheadContent."""
        client = MastheadClient(masthead_config)

        def _fake_get(path, **kw):
            if path == "/page/masthead":
                return _mock_response(CURRENT_INDEX_HTML)
            return _mock_response(BOARD_PAGE_HTML)

        monkeypatch.setattr(client, "get", _fake_get)

        result = client.masthead_for_date(date(2025, 6, 1))

        assert isinstance(result, MastheadContent)
        assert "Miriam Waldvogel" in result.html

    def test_caches_board_content_across_calls(self, masthead_config, monkeypatch):
        """Fetching the same board twice doesn't re-fetch its page."""
        client = MastheadClient(masthead_config)
        board_page_calls = 0

        def _fake_get(path, **kw):
            nonlocal board_page_calls
            if path == "/page/masthead":
                return _mock_response(CURRENT_INDEX_HTML)
            board_page_calls += 1
            return _mock_response(BOARD_PAGE_HTML)

        monkeypatch.setattr(client, "get", _fake_get)

        client.masthead_for_date(date(2025, 6, 1))
        client.masthead_for_date(date(2025, 9, 1))

        assert board_page_calls == 1
