"""CEO API client for fetching Daily Princetonian content."""

import logging
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from schemas.ceo_item import CeoItem

from .client import Client
from .exceptions import ValidationError

logger = logging.getLogger(__name__)


class CeoClient(Client):
    """Client for the CEO headless CMS API.

    Fetches article content from the Daily Princetonian's CEO API,
    validating responses against the CeoItem schema. Uses the section
    endpoint with client-side date filtering.  Only English-language
    articles are returned; Spanish translations, newsletters and sponsored
    content are skipped (see ``EXCLUDED_TAGS``).

    Example:
        config = {"base_url": "https://www.dailyprincetonian.com"}
        with CeoClient(config) as client:
            items = client.fetch_by_date(date(2026, 1, 15))
    """

    API_PATH = "/search.json"
    DEFAULT_PER_PAGE = 100

    # What the archive does not harvest, keyed by the CEO tag that marks it.
    # Matched case-insensitively against tag name and slug; the value is the
    # reason, logged when an article is skipped.
    #
    # CEO has no language field.  Spanish translations are marked only by
    # editorial tags, applied inconsistently (of six translations in the
    # January 2026 sample, all carry "español", four "spanish", two
    # "spanish-translation"), so any one of them excludes.
    EXCLUDED_TAGS: dict[str, str] = {
        "spanish": "non-English translation",
        "español": "non-English translation",
        "spanish-translation": "non-English translation",
        # Stubs that point to Mailchimp; also covers The Prospector and
        # BREAKING alerts.  Issues must not carry links to promos.
        "newsletter": "newsletter promo",
        # Paid posts (crypto, gambling, follower-buying), not journalism.
        "sponsored": "sponsored content",
    }

    def fetch(
        self,
        date_start: date | None = None,
        date_end: date | None = None,
        limit: int | None = None,
        offset: int = 0,
        validate: bool = True,
    ) -> list[CeoItem] | list[dict[str, Any]]:
        """Fetch articles from the CEO API.

        Args:
            date_start: Filter articles published on or after this date
            date_end: Filter articles published on or before this date
            limit: Maximum number of articles to return. If None, fetches all.
            offset: Number of articles to skip (for manual pagination)
            validate: If True, validate responses against CeoItem schema

        Returns:
            List of CeoItem objects if validate=True, otherwise list of dicts

        Raises:
            ValidationError: If validate=True and response fails schema validation
            APIError: If the API returns a non-2xx response
            ConnectionError: If the network connection fails
        """
        all_items: list[dict[str, Any]] = []
        start_page = (offset // self.DEFAULT_PER_PAGE) + 1
        current_page = start_page
        items_remaining = limit

        while True:
            per_page = self.DEFAULT_PER_PAGE
            if limit is not None and items_remaining is not None:
                per_page = min(items_remaining, self.DEFAULT_PER_PAGE)

            params = self._build_params(per_page, current_page, date_start, date_end)
            response = self.get(self.API_PATH, params=params)
            data = response.json()

            articles = data.get("items", [])
            if not articles:
                break

            for article in articles:
                if not isinstance(article, dict):
                    continue
                if "headline" not in article:
                    continue

                exclusion = self._exclusion_reason(article)
                if exclusion is not None:
                    logger.info(
                        "Skipping article %s: %s", article.get("id", "<unknown>"), exclusion
                    )
                    continue

                pub_date = self._parse_published_date(article.get("published_at"))
                if pub_date == date.min:
                    logger.warning(
                        "Skipping article %s: unparseable published_at %r",
                        article.get("id", "<unknown>"),
                        article.get("published_at"),
                    )
                    continue

                if date_start is not None and pub_date < date_start:
                    continue
                if date_end is not None and pub_date > date_end:
                    continue

                all_items.append(article)

                if limit is not None:
                    items_remaining = limit - len(all_items)
                    if items_remaining <= 0:
                        all_items = all_items[:limit]
                        break
            else:
                current_page += 1
                pagination = data.get("pagination", {})
                if current_page > pagination.get("last", current_page):
                    break
                continue
            break

        if validate:
            return self._validate_items(all_items)

        return all_items

    def _exclusion_reason(self, article: dict[str, Any]) -> str | None:
        """Return why the article is excluded from harvest, or None to keep it."""
        tags = article.get("tags")
        if not isinstance(tags, list):
            return None
        for tag in tags:
            if not isinstance(tag, dict):
                continue
            for key in ("name", "slug"):
                value = tag.get(key)
                if isinstance(value, str):
                    reason = self.EXCLUDED_TAGS.get(value.strip().lower())
                    if reason is not None:
                        return reason
        return None

    def _parse_published_date(self, published_at: str | None) -> date:
        """Parse the published_at timestamp to a date."""
        if not published_at:
            return date.min
        try:
            dt = datetime.strptime(published_at, "%Y-%m-%d %H:%M:%S")
            return dt.date()
        except ValueError:
            return date.min

    def fetch_by_date(
        self, target_date: date, validate: bool = True
    ) -> list[CeoItem] | list[dict[str, Any]]:
        """Fetch articles published on a specific date.

        Args:
            target_date: The date to fetch articles for
            validate: If True, validate responses against CeoItem schema

        Returns:
            List of CeoItem objects if validate=True, otherwise list of dicts
        """
        return self.fetch(
            date_start=target_date,
            date_end=target_date,
            validate=validate,
        )

    def fetch_by_date_range(
        self,
        start: date,
        end: date,
        validate: bool = True,
    ) -> list[CeoItem] | list[dict[str, Any]]:
        """Fetch articles published within a date range.

        Args:
            start: Start date (inclusive)
            end: End date (inclusive)
            validate: If True, validate responses against CeoItem schema

        Returns:
            List of CeoItem objects if validate=True, otherwise list of dicts
        """
        return self.fetch(
            date_start=start,
            date_end=end,
            validate=validate,
        )

    def _build_params(
        self,
        per_page: int,
        page: int,
        date_start: date | None = None,
        date_end: date | None = None,
    ) -> dict[str, Any]:
        """Build query parameters for the CEO search API request.

        The search API uses:
        - a=1: Enable advanced search mode
        - page: Page number (1-indexed)
        - perPage: Items per page
        - ts_month/ts_day/ts_year: Start date filter
        - te_month/te_day/te_year: End date filter
        """
        params: dict[str, Any] = {
            "a": 1,
            "page": page,
            "perPage": per_page,
        }
        if date_start is not None:
            params["ts_month"] = f"{date_start.month:02d}"
            params["ts_day"] = f"{date_start.day:02d}"
            params["ts_year"] = date_start.year
        if date_end is not None:
            exclusive_end = date_end + timedelta(days=1)
            params["te_month"] = f"{exclusive_end.month:02d}"
            params["te_day"] = f"{exclusive_end.day:02d}"
            params["te_year"] = exclusive_end.year
        return params

    def _validate_items(self, items: list[dict[str, Any]]) -> list[CeoItem]:
        """Validate a list of items against the CeoItem schema.

        Args:
            items: List of raw item dictionaries

        Returns:
            List of validated CeoItem objects

        Raises:
            ValidationError: If any item fails validation
        """
        validated: list[CeoItem] = []

        for i, item in enumerate(items):
            try:
                validated.append(CeoItem.model_validate(item))
            except PydanticValidationError as e:
                item_id = item.get("id", f"index {i}")
                raise ValidationError(
                    f"Item {item_id} failed validation",
                    errors=[str(err) for err in e.errors()],
                ) from e

        return validated
