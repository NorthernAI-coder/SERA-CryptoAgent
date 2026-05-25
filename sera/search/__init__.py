"""Search backends for SERA. Currently EXA. Pluggable via search/base.py."""

from sera.search.base import SearchClient
from sera.search.exa import ExaSearchClient

__all__ = ["SearchClient", "ExaSearchClient", "get_search_client"]


def get_search_client() -> SearchClient:
    """Return a search client based on sera.config.SEARCH.provider."""
    from sera import config

    if config.SEARCH.provider == "exa":
        return ExaSearchClient()
    raise ValueError(f"Unknown search provider: {config.SEARCH.provider}")
